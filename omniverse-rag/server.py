"""
Omniverse RAG API (:8002) — Multiverse Canon & Continuity Navigator (PostgreSQL + pgvector).

Architecture:
  1. Single PostgreSQL + pgvector store (`PGStore`) holding chunks, 768-dim HNSW
     embeddings, full-text `tsvector` (GIN), and the relational ContinuityGraph.
  2. Continuity-filtered SQL Hybrid Retrieval — vector cosine similarity +
     full-text ranking combined via RRF, then CrossEncoder reranked.
  3. Dialectic Side-by-Side Synthesis — colliding entities across timelines
     automatically trigger parallel continuity-filtered retrieval slices.
"""

import os
import sys
import hmac
import time
import uuid
import asyncio
import logging
import threading
from contextlib import asynccontextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import List, Literal, Optional
from dotenv import load_dotenv
load_dotenv()

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "rag-core"))
from rag_core import build_llm_clients, sse as _sse  # noqa: E402

import ollama
from sentence_transformers import CrossEncoder
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from config import (
    DATABASE_URL, EMBEDDING_MODEL, CHAT_MODEL, GROQ_API_KEY,
    TOP_K, RERANK_POOL, SUPPORTED_UNIVERSES,
    LLM_BACKEND, OLLAMA_BASE_URL, OLLAMA_CHAT_MODEL,
)
from continuity import continuity_label
from memory import (
    extract_and_reconcile,
    format_memories_block,
    recall_memories,
    rewrite_query,
)
from pg_store import PGStore
from tools import init_tools
from agent import run_agent

_llm = build_llm_clients(
    backend=LLM_BACKEND, groq_api_key=GROQ_API_KEY, chat_model=CHAT_MODEL,
    ollama_base_url=OLLAMA_BASE_URL, ollama_chat_model=OLLAMA_CHAT_MODEL,
)
groq_client      = _llm.client
CHAT_MODEL       = _llm.chat_model
MEMORY_MODEL     = os.getenv("MEMORY_MODEL", CHAT_MODEL)
_fallback_client = _llm.fallback_client
_FALLBACK_MODEL  = _llm.fallback_model

INTERNAL_API_TOKEN = os.getenv("INTERNAL_API_TOKEN", "").strip()
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "http://localhost:3001,http://localhost:8102").split(",")
    if o.strip()
]

# ── Constants ─────────────────────────────────────────────────────────────────

MAX_QUESTION_LENGTH = 500
MIN_QUESTION_LENGTH = 2
MAX_HISTORY_LENGTH  = 10
REQUEST_TIMEOUT     = 120
AGENT_TIMEOUT       = 600
RATE_LIMIT_REQUESTS = 10
RATE_LIMIT_WINDOW   = 60
MAX_WORKERS         = 3

VALID_UNIVERSE = Literal["all", "starwars", "marvel", "dc"]

logging.basicConfig(
    level   = logging.INFO,
    format  = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt = "%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("omniverse-server")

# ── Global state ──────────────────────────────────────────────────────────────

store: Optional[PGStore] = None
reranker                 = None
executor                 = ThreadPoolExecutor(max_workers=MAX_WORKERS)
memory_executor          = ThreadPoolExecutor(max_workers=1)
rate_limiter: dict[str, list[float]] = {}
_rate_limit_lock         = threading.Lock()


def _verify_internal_token(
    x_internal_token: Optional[str] = Header(default=None, alias="X-Internal-Token"),
) -> None:
    if INTERNAL_API_TOKEN and not hmac.compare_digest(x_internal_token or "", INTERNAL_API_TOKEN):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing internal API token",
        )


def _rate_limit_key(request: Request, user_id: Optional[str] = None) -> str:
    if user_id:
        return f"user:{user_id}"
    xff = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if xff:
        return xff
    return request.client.host if request.client else "unknown"


def check_rate_limit(key: str) -> bool:
    now = time.time()
    with _rate_limit_lock:
        hits = [t for t in rate_limiter.get(key, []) if now - t < RATE_LIMIT_WINDOW]
        if len(hits) >= RATE_LIMIT_REQUESTS:
            rate_limiter[key] = hits
            return False
        hits.append(now)
        rate_limiter[key] = hits
        return True


def _check_rate_limit(request: Request, user_id: Optional[str] = None) -> bool:
    return check_rate_limit(_rate_limit_key(request, user_id=user_id))


async def _cleanup_rate_limiter():
    while True:
        await asyncio.sleep(RATE_LIMIT_WINDOW)
        now = time.time()
        with _rate_limit_lock:
            for ip in list(rate_limiter.keys()):
                hits = [t for t in rate_limiter[ip] if now - t < RATE_LIMIT_WINDOW]
                if hits:
                    rate_limiter[ip] = hits
                else:
                    del rate_limiter[ip]


# ── Lifespan ──────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    global store, reranker

    log.info("=" * 60)
    log.info("Omniverse RAG API — PostgreSQL + pgvector")
    log.info(f"Chat model  : {CHAT_MODEL}")
    log.info(f"Embed model : {EMBEDDING_MODEL}")
    log.info("=" * 60)

    s: Optional[PGStore] = None
    try:
        s = PGStore(DATABASE_URL)
        s.open()
        s.ensure_schema()
        store = s
        log.info(f"PostgreSQL connected — {store.stats()}")
    except Exception as e:
        if s is not None:
            try:
                s.close()
            except Exception:
                pass
        log.error(f"PostgreSQL unavailable: {e}")
        store = None

    try:
        reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
        log.info("Cross-encoder reranker loaded")
    except Exception as e:
        log.warning(f"Reranker unavailable: {e}")

    init_tools(_retrieve, _lookup, _compare_continuities)
    asyncio.create_task(_cleanup_rate_limiter())
    log.info("Omniverse server ready")

    yield

    if store is not None:
        store.close()
    executor.shutdown(wait=False)
    memory_executor.shutdown(wait=False)
    log.info("Omniverse server shutting down")


app = FastAPI(title="Omniverse RAG API", version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins     = CORS_ORIGINS,
    allow_credentials = True,
    allow_methods     = ["*"],
    allow_headers     = ["*"],
)


# ── Pydantic models (v2) ──────────────────────────────────────────────────────

class Message(BaseModel):
    role   : str = Field(..., pattern="^(user|assistant|system)$")
    content: str = Field(..., min_length=1, max_length=10000)


class ChatRequest(BaseModel):
    question  : str                      = Field(..., min_length=MIN_QUESTION_LENGTH, max_length=MAX_QUESTION_LENGTH)
    history   : List[Message]            = Field(default_factory=list)
    universe  : Optional[VALID_UNIVERSE] = Field(default="all")
    continuity: Optional[str]            = Field(default=None, max_length=64)
    user_id   : Optional[str]            = Field(default=None, max_length=128)

    @field_validator("history")
    @classmethod
    def limit_history(cls, v: List[Message]) -> List[Message]:
        return v[-MAX_HISTORY_LENGTH:] if len(v) > MAX_HISTORY_LENGTH else v

    @field_validator("question")
    @classmethod
    def question_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Question cannot be empty")
        return v.strip()


class AgentRequest(ChatRequest):
    pass


# ── Hybrid Retrieval (PostgreSQL + pgvector + CrossEncoder) ───────────────────

def _embed_query(text: str) -> Optional[list[float]]:
    try:
        return ollama.embeddings(model=EMBEDDING_MODEL, prompt=text)["embedding"]
    except Exception as e:
        log.warning(f"Query embedding failed (using full-text only): {e}")
        return None


def _rerank(query: str, chunks: list[str], sources: list[str],
            top_k: int = TOP_K) -> tuple[list[str], list[str]]:
    if reranker and chunks:
        pairs  = [[query, c] for c in chunks]
        scores = reranker.predict(pairs)
        ranked = sorted(zip(scores, chunks, sources), key=lambda x: x[0], reverse=True)[:top_k]
        return [r[1] for r in ranked], [r[2] for r in ranked]
    return chunks[:top_k], sources[:top_k]


def _retrieve(query: str, continuity: Optional[str] = None,
              universe: str = "all", top_k: int = TOP_K) -> tuple[list[str], list[str]]:
    if store is None:
        return [], []
    emb = _embed_query(query)
    chunks, sources = store.hybrid_search(
        query=query,
        query_embedding=emb,
        universe=universe,
        continuity=continuity,
        pool_size=RERANK_POOL,
    )
    return _rerank(query, chunks, sources, top_k=top_k)


def _lookup(name: str, continuity: Optional[str] = None,
            universe: str = "all") -> tuple[list[str], list[str]]:
    enriched = f"{name} biography history powers fate timeline"
    return _retrieve(enriched, continuity=continuity, universe=universe, top_k=TOP_K)


def _compare_continuities(entity: str, universe: str = "all") -> tuple[list[str], list[str]]:
    if store is None:
        return [], []
    conts = store.continuities_for(entity, universe=universe)
    if len(conts) < 2:
        return _lookup(entity, universe=universe)

    per_slice = max(2, TOP_K // len(conts))
    all_chunks: list[str]  = []
    all_sources: list[str] = []
    for cont in conts[:3]:
        c, s = _retrieve(entity, continuity=cont, universe=universe, top_k=per_slice)
        for chunk, src in zip(c, s):
            all_chunks.append(f"### {continuity_label(cont)}\n{chunk}")
            all_sources.append(src)
    return all_chunks, all_sources


def _retrieve_planned(question: str, universe: str = "all",
                      explicit_continuity: Optional[str] = None) -> tuple[list[str], list[str], dict]:
    if store is None:
        return [], [], {"mode": "standard", "continuities": [], "entities": [], "reason": "no_store"}

    if explicit_continuity:
        plan = {
            "mode"        : "filtered",
            "continuities": [explicit_continuity],
            "entities"    : [],
            "reason"      : "request_param",
        }
        c, s = _retrieve(question, continuity=explicit_continuity, universe=universe)
        return c, s, plan

    allowed = None
    if universe != "all" and universe in SUPPORTED_UNIVERSES:
        allowed = SUPPORTED_UNIVERSES[universe]["continuities"]

    plan  = store.plan_retrieval(question, universe=universe, allowed_continuities=allowed)
    mode  = plan["mode"]
    conts = plan["continuities"]

    if mode == "filtered" and conts:
        c, s = _retrieve(question, continuity=conts[0], universe=universe)
        return c, s, plan

    if mode == "dialectic" and len(conts) >= 2:
        per_slice = max(2, TOP_K // len(conts))
        all_chunks: list[str]  = []
        all_sources: list[str] = []
        for cont in conts[:3]:
            c, s = _retrieve(question, continuity=cont, universe=universe, top_k=per_slice)
            for chunk, src in zip(c, s):
                all_chunks.append(f"### {continuity_label(cont)}\n{chunk}")
                all_sources.append(src)
        return all_chunks, all_sources, plan

    c, s = _retrieve(question, universe=universe)
    return c, s, plan


# ── Prompt & LLM generation ───────────────────────────────────────────────────

def build_prompt(question: str, chunks: list[str], sources: list[str],
                 history: list[dict], plan: dict,
                 memories: Optional[list[dict]] = None) -> str:
    context = "\n\n".join(
        f"[Source: {src}]\n{chunk}" for chunk, src in zip(chunks, sources)
    )
    hist_block = ""
    if history:
        hist_block = "\nRecent conversation:\n" + "\n".join(
            f"{m['role']}: {m['content']}" for m in history[-4:]
        ) + "\n"

    mem_block = format_memories_block(memories or [])

    dialectic_note = ""
    if plan.get("mode") == "dialectic":
        labels = ", ".join(continuity_label(c) for c in plan.get("continuities", []))
        dialectic_note = (
            f"\nIMPORTANT: Multiple continuities apply ({labels}). "
            "Structure your answer with a clear section for EACH continuity, then summarize the key divergence.\n"
        )

    return f"""You are Omniverse, a comprehensive encyclopedia AI for Star Wars, Marvel, and DC — covering characters, storylines, comics, movies, planets, teams, powers, technology, and lore.
Answer thoroughly using ONLY the retrieved wiki excerpts below.
When facts come from different continuities (e.g. Star Wars Canon vs Legends, Marvel Earth-616 vs MCU, DC Prime Earth vs Elseworlds), keep them clearly attributed and never blend timelines.
{dialectic_note}{mem_block}{hist_block}
Question: {question}

Retrieved context:
{context}

Answer:"""


def _generate_short(prompt: str, max_tokens: int = 200) -> str:
    """Fast low-temperature helper for query rewriting and memory extraction."""
    messages = [{"role": "user", "content": prompt}]

    def primary():
        r = groq_client.chat.completions.create(
            model=MEMORY_MODEL, messages=messages, temperature=0.0, max_tokens=max_tokens,
        )
        return (r.choices[0].message.content or "").strip()

    def fallback():
        if _fallback_client is None:
            raise RuntimeError("Fallback client not configured")
        r = _fallback_client.chat.completions.create(
            model=str(_FALLBACK_MODEL), messages=messages, temperature=0.0, max_tokens=max_tokens,
        )
        return (r.choices[0].message.content or "").strip()

    res = _with_fallback(primary, fallback if _fallback_client else None)
    return res if isinstance(res, str) else ""


async def _rewrite_query_safe(
    loop: asyncio.AbstractEventLoop, question: str, history: list[dict],
) -> str:
    try:
        return await asyncio.wait_for(
            loop.run_in_executor(executor, rewrite_query, question, history, _generate_short),
            timeout=3.0,
        )
    except Exception as e:
        log.warning(f"Query rewrite timed out or failed, falling back to original question: {e}")
        return question


def _schedule_memory_update(user_id: Optional[str], universe: str,
                            user_msg: str, assistant_msg: str) -> None:
    if not user_id or store is None or not assistant_msg:
        return

    def _bg():
        try:
            ops = extract_and_reconcile(
                store=store,
                user_id=user_id,
                universe=universe,
                user_msg=user_msg,
                assistant_msg=assistant_msg,
                llm_fn=_generate_short,
                embed_fn=_embed_query,
            )
            if ops:
                log.info(f"[Memory] user={user_id[:8]} ops={ops}")
        except Exception as e:
            log.warning(f"[Memory] background reconcile failed: {e}")

    memory_executor.submit(_bg)


def _with_fallback(primary, fallback, retries: int = 1, wait: float = 5.0):
    import groq as _groq
    for attempt in range(retries + 1):
        try:
            return primary()
        except _groq.RateLimitError:
            if attempt < retries:
                time.sleep(wait)
                continue
            if fallback is not None:
                log.warning(f"Groq rate-limited — falling back to local model ({_FALLBACK_MODEL})")
                return fallback()
            raise
        except _groq.APIError as e:
            if fallback is not None:
                log.warning(f"Groq API error ({e}) — falling back to local model ({_FALLBACK_MODEL})")
                return fallback()
            raise


def _generate(prompt: str) -> str:
    messages = [{"role": "user", "content": prompt}]

    def primary():
        r = groq_client.chat.completions.create(
            model=CHAT_MODEL, messages=messages, temperature=0.3, top_p=0.9, max_tokens=2048,
        )
        return (r.choices[0].message.content or "").strip()

    def fallback():
        if _fallback_client is None:
            raise RuntimeError("Fallback client not configured")
        r = _fallback_client.chat.completions.create(
            model=str(_FALLBACK_MODEL), messages=messages, temperature=0.3, top_p=0.9, max_tokens=2048,
        )
        return (r.choices[0].message.content or "").strip()

    res = _with_fallback(primary, fallback if _fallback_client else None)
    return res if isinstance(res, str) else ""


def _generate_stream(prompt: str):
    messages = [{"role": "user", "content": prompt}]

    def primary():
        return groq_client.chat.completions.create(
            model=CHAT_MODEL, messages=messages, temperature=0.3, top_p=0.9, max_tokens=2048, stream=True,
        )

    def fallback():
        if _fallback_client is None:
            raise RuntimeError("Fallback client not configured")
        return _fallback_client.chat.completions.create(
            model=str(_FALLBACK_MODEL), messages=messages, temperature=0.3, top_p=0.9, max_tokens=2048, stream=True,
        )

    return _with_fallback(primary, fallback if _fallback_client else None)


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    if store is None:
        return {
            "status"     : "degraded",
            "storage"    : "postgresql+pgvector",
            "chat_model" : CHAT_MODEL,
            "embed_model": EMBEDDING_MODEL,
        }
    ping_fn = getattr(store, "ping", None)
    try:
        ok = bool(ping_fn()) if callable(ping_fn) else True
    except Exception:
        ok = False
    return {
        "status"     : "ok" if ok else "degraded",
        "storage"    : "postgresql+pgvector",
        "chat_model" : CHAT_MODEL,
        "embed_model": EMBEDDING_MODEL,
    }


@app.get("/health/deep")
async def health_deep(request: Request):
    if not _check_rate_limit(request):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded")
    loop = asyncio.get_running_loop()
    rag_ok = False
    if store is not None:
        try:
            st = await loop.run_in_executor(executor, store.stats)
            rag_ok = st["total_chunks"] > 0
        except Exception:
            rag_ok = False
    llm_ok = False
    try:
        await asyncio.wait_for(
            loop.run_in_executor(
                None,
                lambda: groq_client.chat.completions.create(
                    model=CHAT_MODEL, messages=[{"role": "user", "content": "ping"}], max_tokens=5,
                ),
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
        "reranker": reranker is not None,
    }


@app.get("/stats")
def stats():
    st = store.stats() if store else {"universes": {}, "total_chunks": 0, "embedded_chunks": 0, "continuity_graph": {}}
    return {**st, "storage": "postgresql+pgvector", "reranker": reranker is not None}


@app.get("/continuities")
def continuities(universe: Optional[str] = None, limit: int = Query(100, ge=1, le=500)):
    if store is None:
        return {"universe": universe or "all", "colliding_entities": [], "stats": {"total_entities": 0, "colliding_entities": 0}}
    return {
        "universe"          : universe or "all",
        "colliding_entities": store.colliding_entities(universe=universe, limit=limit),
        "stats"             : store.stats()["continuity_graph"],
    }


@app.get("/memories", dependencies=[Depends(_verify_internal_token)])
def get_memories(
    request: Request,
    user_id: str = Query(..., min_length=1, max_length=64),
    universe: Optional[str] = None,
    include_inactive: bool = False,
):
    if not _check_rate_limit(request, user_id=user_id):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded")
    if store is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="PostgreSQL store not connected")
    return {
        "user_id" : user_id,
        "memories": store.list_memories(user_id=user_id, universe=universe, include_inactive=include_inactive),
    }


@app.delete("/memories/{memory_id}", dependencies=[Depends(_verify_internal_token)])
def delete_memory(
    memory_id: uuid.UUID,
    request: Request,
    user_id: str = Query(..., min_length=1, max_length=64),
):
    if not _check_rate_limit(request, user_id=user_id):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded")
    if store is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="PostgreSQL store not connected")
    closed = store.close_memory(str(memory_id), user_id)
    if not closed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")
    return {"ok": True, "id": str(memory_id)}


@app.delete("/memories", dependencies=[Depends(_verify_internal_token)])
def clear_user_memories(
    request: Request,
    user_id: str = Query(..., min_length=1, max_length=64),
    universe: Optional[str] = None,
):
    if not _check_rate_limit(request, user_id=user_id):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded")
    if store is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="PostgreSQL store not connected")
    count = store.clear_memories(user_id=user_id, universe=universe)
    return {"ok": True, "cleared": count}


@app.post("/chat", dependencies=[Depends(_verify_internal_token)])
async def chat(req: ChatRequest, request: Request):
    if not _check_rate_limit(request, user_id=req.user_id):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded")
    if store is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="PostgreSQL store not connected")

    universe = req.universe or "all"
    history  = [m.model_dump() for m in req.history]
    loop     = asyncio.get_running_loop()

    # Layer 1: Contextual query rewriting for follow-up turns
    search_q = await _rewrite_query_safe(loop, req.question, history)

    # Wiki retrieval + Layer 3 long-term pgvector memory recall
    chunks, sources, plan = await loop.run_in_executor(
        executor, lambda: _retrieve_planned(search_q, universe, req.continuity),
    )
    memories: list[dict] = []
    if req.user_id:
        q_emb = await loop.run_in_executor(executor, _embed_query, search_q)
        memories = await loop.run_in_executor(
            executor, lambda: recall_memories(store, req.user_id, q_emb, universe=universe),
        )

    prompt = build_prompt(req.question, chunks, sources, history, plan, memories=memories)

    try:
        answer = await asyncio.wait_for(
            loop.run_in_executor(executor, _generate, prompt),
            timeout=REQUEST_TIMEOUT,
        )
    except asyncio.TimeoutError:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail="Generation timed out")

    # Background Mem0-style extraction & reconciliation (zero added latency)
    _schedule_memory_update(req.user_id, universe, req.question, answer)

    return {
        "request_id"     : str(uuid.uuid4())[:8],
        "answer"         : answer,
        "sources"        : list(dict.fromkeys(sources))[:5],
        "retrieval_plan" : plan,
        "rewritten_query": search_q if search_q != req.question else None,
        "memories_used"  : len(memories),
        "timestamp"      : datetime.now().isoformat(),
    }


@app.post("/chat/stream", dependencies=[Depends(_verify_internal_token)])
async def chat_stream(req: ChatRequest, request: Request):
    if not _check_rate_limit(request, user_id=req.user_id):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded")
    if store is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="PostgreSQL store not connected")

    universe = req.universe or "all"
    history  = [m.model_dump() for m in req.history]
    loop     = asyncio.get_running_loop()

    search_q = await _rewrite_query_safe(loop, req.question, history)
    chunks, sources, plan = await loop.run_in_executor(
        executor, lambda: _retrieve_planned(search_q, universe, req.continuity),
    )
    memories: list[dict] = []
    if req.user_id:
        q_emb = await loop.run_in_executor(executor, _embed_query, search_q)
        memories = await loop.run_in_executor(
            executor, lambda: recall_memories(store, req.user_id, q_emb, universe=universe),
        )

    prompt         = build_prompt(req.question, chunks, sources, history, plan, memories=memories)
    unique_sources = list(dict.fromkeys(sources))[:5]

    async def stream_gen():
        cancel_event = threading.Event()
        q: asyncio.Queue = asyncio.Queue()
        collected_tokens: list[str] = []

        def _run():
            stream = None
            try:
                stream = _generate_stream(prompt)
                if stream is not None:
                    for chunk in stream:
                        if cancel_event.is_set():
                            break
                        token = chunk.choices[0].delta.content
                        if token:
                            collected_tokens.append(token)
                            loop.call_soon_threadsafe(q.put_nowait, ("token", token))
            except Exception as e:
                log.error(f"Stream error: {e}")
                if not cancel_event.is_set():
                    loop.call_soon_threadsafe(q.put_nowait, ("error", "Stream failed"))
            finally:
                if cancel_event.is_set() and stream is not None:
                    close_fn = getattr(stream, "close", None)
                    if callable(close_fn):
                        try:
                            close_fn()
                        except Exception:
                            pass
                loop.call_soon_threadsafe(q.put_nowait, None)

        try:
            yield _sse({"type": "sources", "sources": unique_sources})
            loop.run_in_executor(executor, _run)
            deadline = loop.time() + REQUEST_TIMEOUT
            while True:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    yield _sse({"type": "error", "message": "Stream timed out", "content": "Stream timed out"})
                    return
                try:
                    item = await asyncio.wait_for(q.get(), timeout=remaining)
                except asyncio.TimeoutError:
                    yield _sse({"type": "error", "message": "Stream timed out", "content": "Stream timed out"})
                    return
                if item is None:
                    break
                kind, payload = item
                if kind == "error":
                    yield _sse({"type": "error", "message": payload, "content": payload})
                    return
                yield _sse({"type": "token", "token": payload})
            if collected_tokens:
                _schedule_memory_update(req.user_id, universe, req.question, "".join(collected_tokens))
            yield _sse({"type": "done"})
        finally:
            cancel_event.set()

    return StreamingResponse(
        stream_gen(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/agent", dependencies=[Depends(_verify_internal_token)])
def agent_chat(req: AgentRequest, request: Request):
    if not _check_rate_limit(request, user_id=req.user_id):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded")
    if store is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="PostgreSQL store not connected")

    universe = req.universe or "all"
    history  = [m.model_dump() for m in req.history]
    steps: list[dict] = []
    final: dict | None = None

    retrieve_fn = lambda q, c=None: _retrieve(q, continuity=c, universe=universe)
    lookup_fn   = lambda n, c=None: _lookup(n, continuity=c, universe=universe)
    compare_fn  = lambda e: _compare_continuities(e, universe=universe)

    for event in run_agent(
        req.question, history=history, universe=universe,
        retrieve_fn=retrieve_fn, lookup_fn=lookup_fn, compare_fn=compare_fn,
    ):
        steps.append(event)
        if event["type"] == "final_answer":
            final = event

    return {
        "answer" : final["content"] if final else "No answer produced.",
        "sources": final.get("sources", []) if final else [],
        "steps"  : steps,
    }


@app.post("/agent/stream", dependencies=[Depends(_verify_internal_token)])
async def agent_stream(req: AgentRequest, request: Request):
    if not _check_rate_limit(request, user_id=req.user_id):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded")
    if store is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="PostgreSQL store not connected")

    universe = req.universe or "all"
    history  = [m.model_dump() for m in req.history]

    async def stream_gen():
        loop = asyncio.get_running_loop()
        cancel_event = threading.Event()
        q: asyncio.Queue = asyncio.Queue()

        def _run():
            gen = None
            try:
                retrieve_fn = lambda qu, c=None: _retrieve(qu, continuity=c, universe=universe)
                lookup_fn   = lambda n, c=None: _lookup(n, continuity=c, universe=universe)
                compare_fn  = lambda e: _compare_continuities(e, universe=universe)
                gen = run_agent(
                    req.question, history=history, universe=universe,
                    retrieve_fn=retrieve_fn, lookup_fn=lookup_fn, compare_fn=compare_fn,
                )
                for event in gen:
                    if cancel_event.is_set():
                        break
                    loop.call_soon_threadsafe(q.put_nowait, event)
            except Exception as e:
                log.error(f"Agent stream error: {e}")
                if not cancel_event.is_set():
                    loop.call_soon_threadsafe(
                        q.put_nowait,
                        {"type": "error", "message": "Agent execution failed", "content": "Agent execution failed"},
                    )
            finally:
                if cancel_event.is_set() and gen is not None:
                    close_fn = getattr(gen, "close", None)
                    if callable(close_fn):
                        try:
                            close_fn()
                        except Exception:
                            pass
                loop.call_soon_threadsafe(q.put_nowait, None)

        try:
            loop.run_in_executor(executor, _run)
            deadline = loop.time() + AGENT_TIMEOUT
            while True:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    yield _sse({"type": "error", "message": "Agent timed out", "content": "Agent timed out"})
                    return
                try:
                    event = await asyncio.wait_for(q.get(), timeout=min(remaining, 15.0))
                except asyncio.TimeoutError:
                    if deadline - loop.time() <= 0:
                        yield _sse({"type": "error", "message": "Agent timed out", "content": "Agent timed out"})
                        return
                    yield ": ping\n\n"
                    continue
                if event is None:
                    yield _sse({"type": "done"})
                    return
                if event["type"] == "final_answer":
                    yield _sse({"type": "final_answer", "content": event["content"]})
                    yield _sse({"type": "sources", "sources": event.get("sources", [])})
                elif event["type"] == "answer_token":
                    yield _sse({"type": "token", "token": event["token"]})
                elif event["type"] == "error":
                    msg = event.get("message") or event.get("content") or "Agent execution failed"
                    yield _sse({"type": "error", "message": msg, "content": msg})
                else:
                    yield _sse(event)
        finally:
            cancel_event.set()

    return StreamingResponse(
        stream_gen(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host=os.getenv("HOST", "127.0.0.1"), port=8002, reload=False)
