"""
Omniverse RAG API (:8002) — Multiverse Canon & Continuity Navigator.

Architecture additions over onepiece-rag / foundation-rag:
  1. ContinuityGraph — maps normalized entities to every continuity they appear in.
  2. Continuity-filtered Hybrid Retrieval — ChromaDB `where={"continuity": ...}` +
     continuity-masked BM25 -> RRF -> CrossEncoder reranker.
  3. Dialectic Side-by-Side Synthesis — when a query compares realities OR hits a
     colliding entity across timelines, parallel filtered slices are retrieved and
     labelled explicitly so timelines are never blended.
"""

import os
import sys
import json
import time
import uuid
import asyncio
import logging
from contextlib import asynccontextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import List, Literal, Optional
from dotenv import load_dotenv
load_dotenv()

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "rag-core"))
from rag_core import build_llm_clients, sse as _sse, tokenize  # noqa: E402

import ollama
import chromadb
from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from config import (
    EMBEDDING_MODEL, CHAT_MODEL, GROQ_API_KEY,
    TOP_K, RERANK_POOL, SUPPORTED_UNIVERSES,
    LLM_BACKEND, OLLAMA_BASE_URL, OLLAMA_CHAT_MODEL,
)
from continuity import (
    ContinuityGraph, continuity_label, infer_continuity_from_title,
)
from tools import init_tools
from agent import run_agent

_llm = build_llm_clients(
    backend=LLM_BACKEND, groq_api_key=GROQ_API_KEY, chat_model=CHAT_MODEL,
    ollama_base_url=OLLAMA_BASE_URL, ollama_chat_model=OLLAMA_CHAT_MODEL,
)
groq_client      = _llm.client
CHAT_MODEL       = _llm.chat_model
_fallback_client = _llm.fallback_client
_FALLBACK_MODEL  = _llm.fallback_model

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

universes: dict[str, dict] = {}
continuity_graph = ContinuityGraph()
reranker         = None
executor         = ThreadPoolExecutor(max_workers=MAX_WORKERS)
rate_limiter: dict[str, list[float]] = {}


def _safe_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def check_rate_limit(ip: str) -> bool:
    now = time.time()
    hits = [t for t in rate_limiter.get(ip, []) if now - t < RATE_LIMIT_WINDOW]
    if len(hits) >= RATE_LIMIT_REQUESTS:
        rate_limiter[ip] = hits
        return False
    hits.append(now)
    rate_limiter[ip] = hits
    return True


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


# ── Lifespan ──────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    global reranker

    log.info("=" * 60)
    log.info("Omniverse RAG API — Multiverse Canon & Continuity Navigator")
    log.info(f"Chat model  : {CHAT_MODEL}")
    log.info(f"Embed model : {EMBEDDING_MODEL}")
    log.info("=" * 60)

    for uni_key, cfg in SUPPORTED_UNIVERSES.items():
        chroma_dir = cfg["chroma_dir"]
        if not os.path.exists(chroma_dir):
            log.info(f"[{uni_key}] ChromaDB not found at {chroma_dir} — skipping")
            continue
        try:
            client = chromadb.PersistentClient(path=chroma_dir)
            col    = client.get_collection(name=cfg["collection"])
            count  = col.count()
            if count == 0:
                log.warning(f"[{uni_key}] Collection is empty — skipping")
                continue

            bm25_index        = None
            bm25_docs: list[str]         = []
            bm25_ids: list[str]          = []
            bm25_sources: list[str]      = []
            bm25_continuities: list[str] = []

            data_file = cfg["data_file"]
            if os.path.exists(data_file):
                with open(data_file, "r", encoding="utf-8") as f:
                    chunks = json.load(f)
                for c in chunks:
                    src  = c.get("source", "Unknown")
                    cont = c.get("continuity") or infer_continuity_from_title(src, uni_key)
                    bm25_docs.append(c["text"])
                    bm25_ids.append(str(c["id"]))
                    bm25_sources.append(src)
                    bm25_continuities.append(cont)
                    continuity_graph.add(src, uni_key, cont)
                bm25_index = BM25Okapi([tokenize(d) for d in bm25_docs])

            universes[uni_key] = {
                "collection"       : col,
                "bm25_index"       : bm25_index,
                "bm25_docs"        : bm25_docs,
                "bm25_ids"         : bm25_ids,
                "bm25_sources"     : bm25_sources,
                "bm25_continuities": bm25_continuities,
                "chunk_count"      : count,
                "display_name"     : cfg["display_name"],
                "continuities"     : cfg["continuities"],
            }
            log.info(f"[{uni_key}] Loaded {count} chunks, {len(bm25_docs)} BM25 docs")
        except Exception as e:
            log.error(f"[{uni_key}] Load failed: {e}")

    try:
        reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
        log.info("Cross-encoder reranker loaded")
    except Exception as e:
        log.warning(f"Reranker unavailable: {e}")

    init_tools(_retrieve, _lookup, _compare_continuities)
    asyncio.create_task(_cleanup_rate_limiter())
    log.info(f"Omniverse ready — universes: {list(universes.keys())}, graph: {continuity_graph.stats()}")

    yield

    executor.shutdown(wait=False)
    log.info("Omniverse server shutting down")


app = FastAPI(title="Omniverse RAG API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins     = ["*"],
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
    continuity: Optional[str]            = Field(default=None)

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


# ── Continuity-filtered Hybrid Retrieval ──────────────────────────────────────

def _retrieve_one(query: str, ud: dict, continuity: str | None = None,
                  top_k: int = TOP_K) -> tuple[list[str], list[str]]:
    collection        = ud["collection"]
    bm25_index        = ud["bm25_index"]
    bm25_docs         = ud["bm25_docs"]
    bm25_ids          = ud["bm25_ids"]
    bm25_sources      = ud["bm25_sources"]
    bm25_continuities = ud.get("bm25_continuities", [])

    rrf: dict[str, float] = {}
    id2doc: dict[str, str] = {}
    id2src: dict[str, str] = {}

    # 1. Vector search (with optional ChromaDB metadata filter on `continuity`)
    try:
        emb = ollama.embeddings(model=EMBEDDING_MODEL, prompt=query)["embedding"]
        q_kwargs: dict = {
            "query_embeddings": [emb],
            "n_results"       : RERANK_POOL,
            "include"         : ["documents", "metadatas", "distances"],
        }
        if continuity:
            q_kwargs["where"] = {"continuity": continuity}
        vr = collection.query(**q_kwargs)
        for rank, (doc_id, doc, meta) in enumerate(
            zip(vr["ids"][0], vr["documents"][0], vr["metadatas"][0])
        ):
            src  = meta.get("source", "Unknown")
            cont = meta.get("continuity", continuity or "")
            label = f"[{continuity_label(cont)}] {src}" if cont else src
            rrf[doc_id]    = rrf.get(doc_id, 0.0) + 1.0 / (rank + 60)
            id2doc[doc_id] = doc
            id2src[doc_id] = label
    except Exception as e:
        log.warning(f"Vector search failed (falling back to BM25): {e}")

    # 2. BM25 search (masked to `continuity` when specified)
    if bm25_index is not None:
        scores = bm25_index.get_scores(tokenize(query))
        indices = range(len(scores))
        if continuity and bm25_continuities:
            indices = [i for i in indices if bm25_continuities[i] == continuity]
        top_bm25 = sorted(indices, key=lambda i: scores[i], reverse=True)[:RERANK_POOL]
        for rank, i in enumerate(top_bm25):
            if scores[i] <= 0:
                continue
            doc_id = bm25_ids[i]
            cont   = bm25_continuities[i] if i < len(bm25_continuities) else (continuity or "")
            label  = f"[{continuity_label(cont)}] {bm25_sources[i]}" if cont else bm25_sources[i]
            rrf[doc_id] = rrf.get(doc_id, 0.0) + 1.0 / (rank + 60)
            if doc_id not in id2doc:
                id2doc[doc_id] = bm25_docs[i]
                id2src[doc_id] = label

    sorted_ids    = sorted(rrf, key=lambda k: rrf[k], reverse=True)[:RERANK_POOL]
    final_chunks  = [id2doc[i] for i in sorted_ids if i in id2doc]
    final_sources = [id2src[i] for i in sorted_ids if i in id2src]

    if reranker and final_chunks:
        pairs  = [[query, c] for c in final_chunks]
        scores = reranker.predict(pairs)
        ranked = sorted(zip(scores, final_chunks, final_sources),
                        key=lambda x: x[0], reverse=True)[:top_k]
        final_chunks  = [r[1] for r in ranked]
        final_sources = [r[2] for r in ranked]
    else:
        final_chunks  = final_chunks[:top_k]
        final_sources = final_sources[:top_k]

    return final_chunks, final_sources


def _retrieve(query: str, continuity: str | None = None,
              universe: str = "all", top_k: int = TOP_K) -> tuple[list[str], list[str]]:
    if not universes:
        return [], []

    if universe != "all":
        ud = universes.get(universe)
        if not ud:
            raise ValueError(f"Universe '{universe}' not loaded")
        return _retrieve_one(query, ud, continuity=continuity, top_k=top_k)

    # Merge across loaded universes (skip universes that don't have the requested continuity)
    rrf: dict[str, float] = {}
    id2doc: dict[str, str] = {}
    id2src: dict[str, str] = {}
    for uni_key, ud in universes.items():
        if continuity and continuity not in ud.get("continuities", []):
            continue
        c, s = _retrieve_one(query, ud, continuity=continuity, top_k=top_k)
        for rank, (chunk, src) in enumerate(zip(c, s)):
            doc_id = f"{uni_key}::{rank}"
            rrf[doc_id]    = rrf.get(doc_id, 0.0) + 1.0 / (rank + 60)
            id2doc[doc_id] = chunk
            id2src[doc_id] = src

    sorted_ids = sorted(rrf, key=lambda k: rrf[k], reverse=True)[:top_k]
    return [id2doc[i] for i in sorted_ids], [id2src[i] for i in sorted_ids]


def _lookup(name: str, continuity: str | None = None,
            universe: str = "all") -> tuple[list[str], list[str]]:
    enriched = f"{name} biography history powers fate timeline"
    return _retrieve(enriched, continuity=continuity, universe=universe, top_k=TOP_K)


def _compare_continuities(entity: str, universe: str = "all") -> tuple[list[str], list[str]]:
    """Retrieve parallel slices for every continuity where `entity` exists."""
    conts = continuity_graph.continuities_for(entity, universe=universe)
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
                      explicit_continuity: str | None = None) -> tuple[list[str], list[str], dict]:
    """Use ContinuityGraph to route single-reality vs dialectic multi-reality retrieval."""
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

    plan = continuity_graph.plan_retrieval(question, universe=universe, allowed_continuities=allowed)
    mode = plan["mode"]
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
                 history: list[dict], plan: dict) -> str:
    context = "\n\n".join(
        f"[Source: {src}]\n{chunk}" for chunk, src in zip(chunks, sources)
    )
    hist_block = ""
    if history:
        hist_block = "\nRecent conversation:\n" + "\n".join(
            f"{m['role']}: {m['content']}" for m in history[-3:]
        ) + "\n"

    dialectic_note = ""
    if plan.get("mode") == "dialectic":
        labels = ", ".join(continuity_label(c) for c in plan.get("continuities", []))
        dialectic_note = (
            f"\nIMPORTANT: Multiple continuities apply ({labels}). "
            "Structure your answer with a clear section for EACH continuity, then summarize the key divergence.\n"
        )

    return f"""You are Omniverse, a multiverse canon & continuity research AI.
Answer using ONLY the retrieved wiki excerpts below. NEVER blend separate continuities or realities together.
Always attribute facts to their continuity (e.g. Star Wars Canon vs Legends, Earth-616 vs MCU).
{dialectic_note}{hist_block}
Question: {question}

Retrieved context:
{context}

Answer:"""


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
async def health():
    total_chunks = sum(u["chunk_count"] for u in universes.values())
    return {
        "status"          : "ok" if universes else "degraded",
        "universes"       : list(universes.keys()),
        "chunks"          : total_chunks,
        "chat_model"      : CHAT_MODEL,
        "embed_model"     : EMBEDDING_MODEL,
        "continuity_graph": continuity_graph.stats(),
    }


@app.get("/health/deep")
async def health_deep():
    rag_ok = bool(universes)
    llm_ok = False
    try:
        await asyncio.wait_for(
            asyncio.get_running_loop().run_in_executor(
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
async def stats():
    return {
        "universes": {
            k: {
                "display_name": u["display_name"],
                "chunks"      : u["chunk_count"],
                "bm25_docs"   : len(u["bm25_docs"]),
                "continuities": u["continuities"],
            }
            for k, u in universes.items()
        },
        "continuity_graph": continuity_graph.stats(),
        "reranker"        : reranker is not None,
    }


@app.get("/continuities")
async def continuities(universe: Optional[str] = None):
    """Inspect entities that collide across multiple realities in the ContinuityGraph."""
    return {
        "universe"          : universe or "all",
        "colliding_entities": continuity_graph.colliding_entities(universe=universe),
        "stats"             : continuity_graph.stats(),
    }


@app.post("/chat")
async def chat(req: ChatRequest, request: Request):
    if not check_rate_limit(_safe_ip(request)):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded")
    if not universes:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="No universes loaded")

    universe = req.universe or "all"
    loop = asyncio.get_running_loop()
    chunks, sources, plan = await loop.run_in_executor(
        executor, lambda: _retrieve_planned(req.question, universe, req.continuity),
    )
    history = [m.model_dump() for m in req.history]
    prompt  = build_prompt(req.question, chunks, sources, history, plan)

    try:
        answer = await asyncio.wait_for(
            loop.run_in_executor(executor, _generate, prompt),
            timeout=REQUEST_TIMEOUT,
        )
    except asyncio.TimeoutError:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail="Generation timed out")

    return {
        "request_id"     : str(uuid.uuid4())[:8],
        "answer"         : answer,
        "sources"        : list(dict.fromkeys(sources))[:5],
        "retrieval_plan" : plan,
        "timestamp"      : datetime.now().isoformat(),
    }


@app.post("/chat/stream")
async def chat_stream(req: ChatRequest, request: Request):
    if not check_rate_limit(_safe_ip(request)):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded")
    if not universes:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="No universes loaded")

    universe = req.universe or "all"
    loop = asyncio.get_running_loop()
    chunks, sources, plan = await loop.run_in_executor(
        executor, lambda: _retrieve_planned(req.question, universe, req.continuity),
    )
    history        = [m.model_dump() for m in req.history]
    prompt         = build_prompt(req.question, chunks, sources, history, plan)
    unique_sources = list(dict.fromkeys(sources))[:5]

    async def stream_gen():
        yield _sse({"type": "sources", "sources": unique_sources})
        q: asyncio.Queue = asyncio.Queue()

        def _run():
            try:
                stream = _generate_stream(prompt)
                if stream is not None:
                    for chunk in stream:
                        token = chunk.choices[0].delta.content
                        if token:
                            loop.call_soon_threadsafe(q.put_nowait, ("token", token))
            except Exception as e:
                log.error(f"Stream error: {e}")
                loop.call_soon_threadsafe(q.put_nowait, ("error", "Stream failed"))
            finally:
                loop.call_soon_threadsafe(q.put_nowait, None)

        loop.run_in_executor(executor, _run)
        deadline = loop.time() + REQUEST_TIMEOUT
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                yield _sse({"type": "error", "message": "Stream timed out"})
                return
            try:
                item = await asyncio.wait_for(q.get(), timeout=remaining)
            except asyncio.TimeoutError:
                yield _sse({"type": "error", "message": "Stream timed out"})
                return
            if item is None:
                break
            kind, payload = item
            if kind == "error":
                yield _sse({"type": "error", "message": payload})
                return
            yield _sse({"type": "token", "token": payload})
        yield _sse({"type": "done"})

    return StreamingResponse(
        stream_gen(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/agent")
async def agent_chat(req: AgentRequest, request: Request):
    if not check_rate_limit(_safe_ip(request)):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded")
    if not universes:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="No universes loaded")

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


@app.post("/agent/stream")
async def agent_stream(req: AgentRequest, request: Request):
    if not check_rate_limit(_safe_ip(request)):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded")
    if not universes:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="No universes loaded")

    universe = req.universe or "all"
    history  = [m.model_dump() for m in req.history]

    async def stream_gen():
        loop = asyncio.get_running_loop()
        q: asyncio.Queue = asyncio.Queue()

        def _run():
            try:
                retrieve_fn = lambda qu, c=None: _retrieve(qu, continuity=c, universe=universe)
                lookup_fn   = lambda n, c=None: _lookup(n, continuity=c, universe=universe)
                compare_fn  = lambda e: _compare_continuities(e, universe=universe)
                for event in run_agent(
                    req.question, history=history, universe=universe,
                    retrieve_fn=retrieve_fn, lookup_fn=lookup_fn, compare_fn=compare_fn,
                ):
                    loop.call_soon_threadsafe(q.put_nowait, event)
            except Exception as e:
                log.error(f"Agent stream error: {e}")
                loop.call_soon_threadsafe(q.put_nowait, {"type": "error", "content": "Agent execution failed"})
            finally:
                loop.call_soon_threadsafe(q.put_nowait, None)

        loop.run_in_executor(executor, _run)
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
                yield _sse({"type": "sources", "sources": event.get("sources", [])})
            elif event["type"] == "answer_token":
                yield _sse({"type": "token", "token": event["token"]})
            else:
                yield _sse(event)

    return StreamingResponse(
        stream_gen(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=8002, reload=False)
