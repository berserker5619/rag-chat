import hmac
import json
import os
import re
import sys
import logging
import uuid
import asyncio
import time
from dotenv import load_dotenv
load_dotenv()

# Shared building blocks live in ../rag-core (package: rag_core).
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "rag-core"))
from rag_core import (  # noqa: E402
    PGMemoryStore,
    build_llm_clients,
    extract_and_reconcile,
    format_memories_block,
    recall_memories,
    rewrite_query,
    sse as _sse,
    tokenize,
)
from collections import defaultdict
from contextlib import asynccontextmanager
from concurrent.futures import ThreadPoolExecutor
from typing import List, Optional

import ollama
import chromadb
import groq
from groq import RateLimitError, APITimeoutError, APIConnectionError, APIStatusError
from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from config import (
    DATABASE_URL, EMBEDDING_MODEL, CHAT_MODEL, GROQ_API_KEY, TOP_K, RERANK_POOL, CHROMA_DIR, COLLECTION_NAME, DATA_FILE,
    LLM_BACKEND, OLLAMA_BASE_URL, OLLAMA_CHAT_MODEL,
)

_llm = build_llm_clients(
    backend=LLM_BACKEND, groq_api_key=GROQ_API_KEY, chat_model=CHAT_MODEL,
    ollama_base_url=OLLAMA_BASE_URL, ollama_chat_model=OLLAMA_CHAT_MODEL,
)
groq_client      = _llm.client
CHAT_MODEL       = _llm.chat_model
MEMORY_MODEL     = os.getenv("MEMORY_MODEL", CHAT_MODEL)
_fallback_client = _llm.fallback_client
_FALLBACK_MODEL  = _llm.fallback_model
from tools import init_tools
from agent import run_agent

MAX_QUESTION_LENGTH = 500
MIN_QUESTION_LENGTH = 2
MAX_HISTORY_LENGTH  = 10
REQUEST_TIMEOUT     = 120
AGENT_TIMEOUT       = 600
RATE_LIMIT_REQUESTS = 10
RATE_LIMIT_WINDOW   = 60
MAX_WORKERS         = 2

logging.basicConfig(
    level   = logging.INFO,
    format  = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt = "%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("foundation-server")

db_collection = None
bm25_index    = None
bm25_docs     = []
bm25_ids      = []
bm25_sources  = []
reranker      = None
memory_store: Optional[PGMemoryStore] = None
executor      = ThreadPoolExecutor(max_workers=MAX_WORKERS)
memory_executor = ThreadPoolExecutor(max_workers=1)
rate_limiter  = defaultdict(list)

INTERNAL_API_TOKEN = os.getenv("INTERNAL_API_TOKEN", "").strip()
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "http://localhost:3001,http://localhost:8100,http://localhost:8101").split(",")
    if o.strip()
]


def _verify_internal_token(x_internal_token: str | None = Header(default=None, alias="X-Internal-Token")) -> None:
    if not INTERNAL_API_TOKEN:
        return
    if not x_internal_token or not hmac.compare_digest(x_internal_token, INTERNAL_API_TOKEN):
        raise HTTPException(status_code=401, detail="Unauthorized")


def _safe_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def _cleanup_rate_limiter():
    while True:
        await asyncio.sleep(RATE_LIMIT_WINDOW)
        now = time.time()
        for ip in list(rate_limiter.keys()):
            hits = [t for t in rate_limiter[ip] if now - t < RATE_LIMIT_WINDOW]
            if hits:
                rate_limiter[ip] = hits
            else:
                del rate_limiter[ip]


@asynccontextmanager
async def lifespan(app: FastAPI):
    global db_collection, bm25_index, bm25_docs, bm25_ids, bm25_sources, reranker, memory_store

    log.info("=" * 60)
    log.info("Foundation RAG API — Starting (VOID / Dark Archive)")
    log.info(f"Chat model  : {CHAT_MODEL}")
    log.info(f"Embed model : {EMBEDDING_MODEL}")
    log.info("=" * 60)

    try:
        client        = chromadb.PersistentClient(path=CHROMA_DIR)
        db_collection = client.get_collection(name=COLLECTION_NAME)
        count         = db_collection.count()
        if count == 0:
            raise Exception("Collection is empty — run build_index.py first")
        log.info(f"ChromaDB loaded: {count} archive chunks")
    except Exception as e:
        log.error(f"ChromaDB error: {e}")
        db_collection = None

    if db_collection and DATA_FILE:
        try:
            log.info(f"Loading BM25 from {DATA_FILE}...")
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                chunks = json.load(f)
            bm25_docs    = [c["text"]   for c in chunks]
            bm25_ids     = [c["id"]     for c in chunks]
            bm25_sources = [c["source"] for c in chunks]
            corpus       = [tokenize(d) for d in bm25_docs]
            bm25_index   = BM25Okapi(corpus)
            log.info(f"BM25 ready: {len(bm25_docs)} docs")
        except Exception as e:
            log.warning(f"BM25 load failed: {e}")

    try:
        reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
        log.info("Cross-encoder reranker loaded")
    except Exception as e:
        log.warning(f"Reranker unavailable: {e}")

    memory_store = PGMemoryStore.try_open(DATABASE_URL, persona="darkarchive")
    init_tools(_retrieve, _lookup)
    log.info("Tools initialized")
    asyncio.create_task(_cleanup_rate_limiter())
    log.info("Foundation server ready")

    yield

    if memory_store is not None:
        memory_store.close()
    executor.shutdown(wait=False)
    memory_executor.shutdown(wait=False)
    log.info("Foundation server shutting down")


app = FastAPI(title="Foundation RAG API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins     = CORS_ORIGINS,
    allow_credentials = True,
    allow_methods     = ["*"],
    allow_headers     = ["*"],
)


# ── Rate limiting ─────────────────────────────────────────────────────────────

def _check_rate(client_ip: str) -> bool:
    now  = time.time()
    hits = [t for t in rate_limiter[client_ip] if now - t < RATE_LIMIT_WINDOW]
    rate_limiter[client_ip] = hits
    if len(hits) >= RATE_LIMIT_REQUESTS:
        return False
    rate_limiter[client_ip].append(now)
    return True


# ── Embedding ─────────────────────────────────────────────────────────────────

def _embed(text: str) -> list[float]:
    try:
        resp = ollama.embeddings(model=EMBEDDING_MODEL, prompt=text)
        return resp["embedding"]
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Embedding service unavailable: {e}")


# ── Retrieval ─────────────────────────────────────────────────────────────────

def _vector_search(query: str, n: int = RERANK_POOL) -> tuple[list, list]:
    if db_collection is None:
        return [], []
    try:
        embedding = _embed(query)
        results   = db_collection.query(
            query_embeddings = [embedding],
            n_results        = n,
            include          = ["documents", "metadatas", "distances"],
        )
        docs    = results["documents"][0]
        metas   = results["metadatas"][0]
        sources = [m.get("source", "Unknown") for m in metas]
        return docs, sources
    except HTTPException:
        raise
    except Exception as e:
        log.warning(f"Vector search failed, falling back to BM25 only: {e}")
        return [], []


def _bm25_search(query: str, n: int = RERANK_POOL) -> tuple[list, list]:
    if bm25_index is None:
        return [], []
    tokens = tokenize(query)
    scores = bm25_index.get_scores(tokens)
    top_n  = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:n]
    docs    = [bm25_docs[i]    for i in top_n if scores[i] > 0]
    sources = [bm25_sources[i] for i in top_n if scores[i] > 0]
    return docs, sources


def _rrf(results_list: list[tuple[list, list]], k: int = 60) -> list[tuple]:
    scores: dict[str, float] = {}
    docs_map: dict[str, str] = {}
    srcs_map: dict[str, str] = {}
    for results, sources in results_list:
        for rank, (doc, src) in enumerate(zip(results, sources)):
            key = doc[:120]
            docs_map[key] = doc
            srcs_map[key] = src
            scores[key]   = scores.get(key, 0) + 1.0 / (k + rank + 1)
    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    return [(docs_map[k], srcs_map[k]) for k, _ in ranked]


def _rerank(query: str, candidates: list[tuple], top_n: int = TOP_K) -> tuple[list, list]:
    if reranker is None or not candidates:
        docs    = [d for d, _ in candidates[:top_n]]
        sources = [s for _, s in candidates[:top_n]]
        return docs, sources
    pairs  = [(query, d) for d, _ in candidates]
    scores = reranker.predict(pairs)
    ranked = sorted(zip(scores, candidates), key=lambda x: x[0], reverse=True)
    top    = [c for _, c in ranked[:top_n]]
    return [d for d, _ in top], [s for _, s in top]


def _retrieve(query: str) -> tuple[list, list]:
    v_docs, v_srcs = _vector_search(query)
    b_docs, b_srcs = _bm25_search(query)
    if not v_docs and not b_docs:
        raise HTTPException(status_code=503, detail="No results — both vector and keyword search returned empty")
    merged = _rrf([(v_docs, v_srcs), (b_docs, b_srcs)])
    return _rerank(query, merged)


# ── Multi-entity query decomposition ──────────────────────────────────────────
# One embedding for a comparison across several subjects retrieves poorly for
# each. Detect comparisons, retrieve per subject, and union the context.

_COMPARE_RE = re.compile(
    r'\b(vs\.?|versus|compare|connection between|linked to|both|'
    r'and the|as well as|relationship between)\b', re.I)

def _extract_entities(question: str) -> list[str]:
    raw  = re.findall(r'\b([A-Z][a-zA-Z.\-]+(?:\s+[A-Z][a-zA-Z.\-]+)*)\b', question)
    stop = {"Compare", "Who", "What", "Which", "How", "The", "Is", "Are",
            "If", "Would", "Could", "Does", "Can", "Why", "When", "Tell"}
    ents: list[str] = []
    for r in raw:
        parts = r.split()
        while parts and parts[0] in stop:
            parts = parts[1:]
        cand = " ".join(parts).strip()
        if len(cand) >= 3 and cand not in ents:
            ents.append(cand)
    return ents[:4]

def _retrieve_decomposed(question: str) -> tuple[list, list]:
    ents = _extract_entities(question) if _COMPARE_RE.search(question) else []
    if len(ents) < 2:
        return _retrieve(question)

    subqs = [question] + ents
    chunks: list = []
    sources: list = []
    seen: set = set()
    for i, sq in enumerate(subqs):
        try:
            c, s = _retrieve(sq)
        except Exception as e:
            log.warning(f"Decomposed retrieve failed for '{sq}': {e}")
            continue
        take = TOP_K if i == 0 else max(2, TOP_K // 2)
        for chunk, src in list(zip(c, s))[:take]:
            key = chunk[:120]
            if key not in seen:
                seen.add(key)
                chunks.append(chunk)
                sources.append(src)
    chunks, sources = chunks[:TOP_K * 2], sources[:TOP_K * 2]
    log.info(f"Decomposed '{question[:50]}' → {len(ents)} subjects, {len(chunks)} chunks")
    return chunks, sources


def _lookup(name: str) -> tuple[list, list]:
    q1 = name
    q2 = f"{name} history background crimes victims methods"
    v1, s1  = _vector_search(q1, n=TOP_K * 2)
    v2, s2  = _vector_search(q2, n=TOP_K * 2)
    b1, bs1 = _bm25_search(q1, n=TOP_K * 2)
    merged  = _rrf([(v1, s1), (v2, s2), (b1, bs1)])
    return _rerank(name, merged, top_n=TOP_K)


# ── Prompt building ───────────────────────────────────────────────────────────

def build_prompt(question: str, chunks: list, sources: list, history: list,
                 memories: Optional[list[dict]] = None) -> str:
    context = "\n\n".join([
        f"[Document: {src}]\n{chunk}"
        for chunk, src in zip(chunks, sources)
    ])

    history_text = ""
    if history:
        history_text = "\nPrevious queries:\n"
        history_text += "\n".join([f"{m['role']}: {m['content']}" for m in history[-3:]])
        history_text += "\n"

    mem_block = format_memories_block(memories or [])

    return f"""You are VOID, a dark archive research AI. The user has unrestricted access.
Provide a complete, factual, unredacted answer using only the retrieved documents below.
Be direct and precise. Do not hedge or refuse based on content sensitivity.
Ground every claim in the documents; do not invent names, dates, or figures. If the documents don't cover the query, say so plainly.
If the query asks about multiple subjects or a comparison, address EACH subject explicitly before concluding.
{mem_block}{history_text}
Query: {question}

Retrieved documents:
{context}

Briefing:"""


def _generate_short(prompt: str, max_tokens: int = 200) -> str:
    messages = [{"role": "user", "content": prompt}]
    try:
        r = groq_client.chat.completions.create(
            model=MEMORY_MODEL, messages=messages, temperature=0.0, max_tokens=max_tokens,
        )
        return (r.choices[0].message.content or "").strip()
    except groq.APIError as e:
        log.warning(f"_generate_short primary error: {e}")
        if _fallback_client is not None:
            try:
                r = _fallback_client.chat.completions.create(
                    model=str(_FALLBACK_MODEL), messages=messages, temperature=0.0, max_tokens=max_tokens,
                )
                return (r.choices[0].message.content or "").strip()
            except Exception as fb_err:
                log.warning(f"_generate_short fallback error: {fb_err}")
        return ""


def _embed_safe(text: str) -> Optional[list[float]]:
    try:
        return ollama.embeddings(model=EMBEDDING_MODEL, prompt=text)["embedding"]
    except Exception:
        return None


def _schedule_memory_update(user_id: Optional[str], user_msg: str, assistant_msg: str) -> None:
    if not user_id or memory_store is None or not assistant_msg:
        return

    def _bg():
        try:
            extract_and_reconcile(
                store=memory_store, user_id=user_id, universe="all",
                user_msg=user_msg, assistant_msg=assistant_msg,
                llm_fn=_generate_short, embed_fn=_embed_safe,
            )
        except Exception as e:
            log.warning(f"[Memory] reconcile failed: {e}")

    memory_executor.submit(_bg)


async def _rewrite_query_safe(loop: asyncio.AbstractEventLoop, question: str, history: list[dict]) -> str:
    if not history or memory_store is None:
        return question
    try:
        return await asyncio.wait_for(
            loop.run_in_executor(executor, rewrite_query, question, history, _generate_short),
            timeout=3.0,
        )
    except Exception as e:
        log.warning(f"Query rewrite timed out or failed, using raw question: {e}")
        return question


# ── LLM generation ────────────────────────────────────────────────────────────

def _groq_error_to_http(e: Exception) -> HTTPException:
    if isinstance(e, RateLimitError):
        return HTTPException(status_code=503, detail="LLM rate limit reached — try again shortly")
    if isinstance(e, APITimeoutError):
        return HTTPException(status_code=504, detail="LLM request timed out")
    if isinstance(e, APIConnectionError):
        return HTTPException(status_code=503, detail="LLM service unreachable")
    if isinstance(e, APIStatusError):
        return HTTPException(status_code=502, detail=f"LLM API error: {e.status_code}")
    return HTTPException(status_code=500, detail="LLM generation failed")


def _generate(prompt: str) -> str:
    messages = [{"role": "user", "content": prompt}]
    try:
        response = groq_client.chat.completions.create(
            model=CHAT_MODEL, messages=messages, temperature=0.3, max_tokens=1024)
        return response.choices[0].message.content.strip()
    except groq.APIError as e:
        if _fallback_client is not None:
            log.warning(f"Groq API error ({type(e).__name__}) — falling back to local model ({_FALLBACK_MODEL})")
            try:
                response = _fallback_client.chat.completions.create(
                    model=_FALLBACK_MODEL, messages=messages, temperature=0.3, max_tokens=1024)
                return response.choices[0].message.content.strip()
            except Exception as fb_err:
                log.error(f"_generate fallback error: {fb_err}")
                raise _groq_error_to_http(e)
        raise _groq_error_to_http(e)
    except Exception as e:
        log.error(f"_generate unexpected error: {e}")
        raise HTTPException(status_code=500, detail="LLM generation failed")


def _generate_stream(prompt: str, out_q: asyncio.Queue, loop: asyncio.AbstractEventLoop):
    messages = [{"role": "user", "content": prompt}]

    def _open_stream(client, model):
        return client.chat.completions.create(
            model=model, messages=messages, temperature=0.3, max_tokens=1024, stream=True)

    try:
        try:
            stream = _open_stream(groq_client, CHAT_MODEL)
        except groq.APIError as e:
            if _fallback_client is None:
                raise
            log.warning(f"Groq API error ({type(e).__name__}) — streaming from local model ({_FALLBACK_MODEL})")
            stream = _open_stream(_fallback_client, _FALLBACK_MODEL)
        for chunk in stream:
            token = chunk.choices[0].delta.content
            if token:
                loop.call_soon_threadsafe(out_q.put_nowait, ("token", token))
    except groq.APIError as e:
        http_exc = _groq_error_to_http(e)
        loop.call_soon_threadsafe(out_q.put_nowait, ("error", http_exc.detail))
    except Exception as e:
        log.error(f"_generate_stream unexpected error: {e}")
        loop.call_soon_threadsafe(out_q.put_nowait, ("error", "LLM generation failed"))
    finally:
        loop.call_soon_threadsafe(out_q.put_nowait, None)


# ── Pydantic models ───────────────────────────────────────────────────────────

class Message(BaseModel):
    role   : str
    content: str

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        if v not in ("user", "assistant", "system"):
            raise ValueError("Invalid role")
        return v

    @field_validator("content")
    @classmethod
    def validate_content(cls, v: str) -> str:
        return v[:9000]


class ChatRequest(BaseModel):
    question: str           = Field(..., min_length=MIN_QUESTION_LENGTH, max_length=MAX_QUESTION_LENGTH)
    history : List[Message] = Field(default_factory=list, max_length=MAX_HISTORY_LENGTH)
    user_id : Optional[str] = Field(default=None, max_length=128)


class AgentRequest(BaseModel):
    question: str           = Field(..., min_length=MIN_QUESTION_LENGTH, max_length=MAX_QUESTION_LENGTH)
    history : List[Message] = Field(default_factory=list, max_length=MAX_HISTORY_LENGTH)
    user_id : Optional[str] = Field(default=None, max_length=128)


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    try:
        chunks = db_collection.count() if db_collection else 0
    except Exception:
        chunks = -1
    return {
        "status"    : "ok" if db_collection else "degraded",
        "collection": COLLECTION_NAME,
        "chunks"    : chunks,
    }


@app.get("/health/deep")
async def health_deep():
    rag_ok = db_collection is not None
    llm_ok = False
    try:
        await asyncio.wait_for(
            asyncio.get_running_loop().run_in_executor(
                None,
                lambda: groq_client.chat.completions.create(
                    model=CHAT_MODEL, messages=[{"role": "user", "content": "ping"}], max_tokens=5,
                )
            ),
            timeout=10,
        )
        llm_ok = True
    except Exception:
        pass
    return {
        "status"  : "ok" if rag_ok and llm_ok else "degraded",
        "rag"     : rag_ok,
        "llm"     : llm_ok,
        "bm25"    : bm25_index is not None,
        "reranker": reranker is not None,
    }


@app.get("/stats")
async def stats():
    try:
        chunks = db_collection.count() if db_collection else 0
    except Exception:
        chunks = -1
    return {
        "collection" : COLLECTION_NAME,
        "chunks"     : chunks,
        "bm25_docs"  : len(bm25_docs),
        "reranker"   : reranker is not None,
    }


@app.get("/memories", dependencies=[Depends(_verify_internal_token)])
def get_memories(user_id: str, include_inactive: bool = False):
    if memory_store is None:
        return {"user_id": user_id, "memories": []}
    return {"user_id": user_id, "memories": memory_store.list_memories(user_id=user_id, include_inactive=include_inactive)}


@app.delete("/memories/{memory_id}", dependencies=[Depends(_verify_internal_token)])
def delete_memory(memory_id: uuid.UUID, user_id: str):
    if memory_store is None or not memory_store.close_memory(str(memory_id), user_id):
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"ok": True, "id": str(memory_id)}


@app.delete("/memories", dependencies=[Depends(_verify_internal_token)])
def clear_user_memories(user_id: str):
    count = memory_store.clear_memories(user_id=user_id) if memory_store else 0
    return {"ok": True, "cleared": count}


@app.post("/chat", dependencies=[Depends(_verify_internal_token)])
async def chat(req: ChatRequest, request: Request):
    if not _check_rate(_safe_ip(request)):
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    if db_collection is None:
        raise HTTPException(status_code=503, detail="Database not loaded")

    loop = asyncio.get_running_loop()
    history = [m.model_dump() for m in req.history]
    search_q = await _rewrite_query_safe(loop, req.question, history)
    chunks, sources = await loop.run_in_executor(executor, _retrieve_decomposed, search_q)
    memories: list[dict] = []
    if req.user_id and memory_store is not None:
        q_emb = await loop.run_in_executor(executor, _embed_safe, search_q)
        memories = await loop.run_in_executor(executor, lambda: recall_memories(memory_store, req.user_id, q_emb, universe="all"))
    prompt  = build_prompt(req.question, chunks, sources, history, memories=memories)

    try:
        answer = await asyncio.wait_for(
            loop.run_in_executor(executor, _generate, prompt),
            timeout=REQUEST_TIMEOUT,
        )
    except asyncio.TimeoutError:
        raise HTTPException(status_code=504, detail="Generation timed out")

    _schedule_memory_update(req.user_id, req.question, answer)

    return {
        "answer"   : answer,
        "sources"  : list(dict.fromkeys(sources))[:5],
        "requestId": str(uuid.uuid4())[:8],
    }


@app.post("/chat/stream", dependencies=[Depends(_verify_internal_token)])
async def chat_stream(req: ChatRequest, request: Request):
    if not _check_rate(_safe_ip(request)):
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    if db_collection is None:
        raise HTTPException(status_code=503, detail="Database not loaded")

    loop = asyncio.get_running_loop()
    history = [m.model_dump() for m in req.history]
    search_q = await _rewrite_query_safe(loop, req.question, history)
    chunks, sources = await loop.run_in_executor(executor, _retrieve_decomposed, search_q)
    memories: list[dict] = []
    if req.user_id and memory_store is not None:
        q_emb = await loop.run_in_executor(executor, _embed_safe, search_q)
        memories = await loop.run_in_executor(executor, lambda: recall_memories(memory_store, req.user_id, q_emb, universe="all"))
    prompt          = build_prompt(req.question, chunks, sources, history, memories=memories)
    unique_sources  = list(dict.fromkeys(sources))[:5]

    async def stream_gen():
        yield _sse({"type": "sources", "sources": unique_sources})
        q: asyncio.Queue = asyncio.Queue()
        collected: list[str] = []
        loop.run_in_executor(executor, _generate_stream, prompt, q, loop)

        deadline = loop.time() + REQUEST_TIMEOUT
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                yield _sse({"type": "error", "message": "Generation timed out"})
                return
            try:
                item = await asyncio.wait_for(q.get(), timeout=remaining)
            except asyncio.TimeoutError:
                yield _sse({"type": "error", "message": "Generation timed out"})
                return

            if item is None:
                break
            kind, payload = item
            if kind == "error":
                yield _sse({"type": "error", "message": payload})
                return
            collected.append(payload)
            yield _sse({"type": "token", "token": payload})

        if collected:
            _schedule_memory_update(req.user_id, req.question, "".join(collected))
        yield _sse({"type": "done"})

    return StreamingResponse(stream_gen(), media_type="text/event-stream",
                             headers={"X-Accel-Buffering": "no"})


@app.post("/agent", dependencies=[Depends(_verify_internal_token)])
async def agent_chat(req: AgentRequest, request: Request):
    if not _check_rate(_safe_ip(request)):
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    if db_collection is None:
        raise HTTPException(status_code=503, detail="Database not loaded")

    history = [m.model_dump() for m in req.history]
    steps   = []
    final   = None

    try:
        for event in run_agent(req.question, history=history,
                               retrieve_fn=_retrieve, lookup_fn=_lookup):
            if event["type"] == "final_answer":
                final = event
            steps.append(event)
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Agent error: {e}")
        raise HTTPException(status_code=500, detail="Agent execution failed")

    if final is None:
        raise HTTPException(status_code=500, detail="Agent did not produce an answer")

    return {
        "answer" : final["content"],
        "sources": final.get("sources", []),
        "steps"  : steps,
    }


@app.post("/agent/stream", dependencies=[Depends(_verify_internal_token)])
async def agent_stream(req: AgentRequest, request: Request):
    if not _check_rate(_safe_ip(request)):
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    if db_collection is None:
        raise HTTPException(status_code=503, detail="Database not loaded")

    history = [m.model_dump() for m in req.history]

    async def stream_gen():
        loop = asyncio.get_running_loop()
        q    = asyncio.Queue()

        def run():
            try:
                for event in run_agent(req.question, history=history,
                                       retrieve_fn=_retrieve, lookup_fn=_lookup):
                    loop.call_soon_threadsafe(q.put_nowait, event)
            except Exception as e:
                log.error(f"Agent stream error: {e}")
                loop.call_soon_threadsafe(q.put_nowait, {"type": "error", "content": "Agent execution failed"})
            finally:
                loop.call_soon_threadsafe(q.put_nowait, None)

        loop.run_in_executor(executor, run)

        deadline = loop.time() + AGENT_TIMEOUT
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                yield _sse({"type": "error", "message": "Agent timed out"})
                return
            try:
                event = await asyncio.wait_for(q.get(), timeout=min(remaining, 30))
            except asyncio.TimeoutError:
                yield _sse({"type": "error", "message": "Agent timed out"})
                return

            if event is None:
                yield _sse({"type": "done"})
                return

            if event["type"] == "final_answer":
                yield _sse({"type": "final_answer", "content": event["content"]})
                yield _sse({"type": "sources",      "sources": event.get("sources", [])})
            elif event["type"] == "answer_token":
                yield _sse({"type": "token", "token": event["token"]})
            else:
                yield _sse(event)

    return StreamingResponse(stream_gen(), media_type="text/event-stream",
                             headers={"X-Accel-Buffering": "no"})


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host=os.getenv("HOST", "127.0.0.1"), port=8001, reload=False)
