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
from rag_core import build_llm_clients, sse as _sse  # noqa: E402

import ollama
from sentence_transformers import CrossEncoder
from fastapi import FastAPI, HTTPException, Request, status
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

store: Optional[PGStore] = None
reranker                 = None
executor                 = ThreadPoolExecutor(max_workers=MAX_WORKERS)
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
    global store, reranker

    log.info("=" * 60)
    log.info("Omniverse RAG API — PostgreSQL + pgvector")
    log.info(f"Chat model  : {CHAT_MODEL}")
    log.info(f"Embed model : {EMBEDDING_MODEL}")
    log.info("=" * 60)

    try:
        s = PGStore(DATABASE_URL)
        s.open()
        s.ensure_schema()
        store = s
        log.info(f"PostgreSQL connected — {store.stats()}")
    except Exception as e:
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
    log.info("Omniverse server shutting down")


app = FastAPI(title="Omniverse RAG API", version="2.0.0", lifespan=lifespan)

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
            model=CHAT_MODEL, messages=messages, temperature=0.0, max_tokens=max_tokens,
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

    executor.submit(_bg)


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
async def health():
    if store is None:
        return {
            "status"          : "degraded",
            "storage"         : "postgresql+pgvector",
            "universes"       : [],
            "chunks"          : 0,
            "embedded_chunks" : 0,
            "chat_model"      : CHAT_MODEL,
            "embed_model"     : EMBEDDING_MODEL,
            "continuity_graph": {"total_entities": 0, "colliding_entities": 0},
        }
    st = store.stats()
    return {
        "status"          : "ok" if st["total_chunks"] > 0 else "degraded",
        "storage"         : "postgresql+pgvector",
        "universes"       : list(st["universes"].keys()),
        "chunks"          : st["total_chunks"],
        "embedded_chunks" : st["embedded_chunks"],
        "chat_model"      : CHAT_MODEL,
        "embed_model"     : EMBEDDING_MODEL,
        "continuity_graph": st["continuity_graph"],
    }


@app.get("/health/deep")
async def health_deep():
    rag_ok = store is not None and store.stats()["total_chunks"] > 0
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
    st = store.stats() if store else {"universes": {}, "total_chunks": 0, "embedded_chunks": 0, "continuity_graph": {}}
    return {**st, "storage": "postgresql+pgvector", "reranker": reranker is not None}


@app.get("/continuities")
async def continuities(universe: Optional[str] = None, limit: int = 100):
    if store is None:
        return {"universe": universe or "all", "colliding_entities": [], "stats": {"total_entities": 0, "colliding_entities": 0}}
    return {
        "universe"          : universe or "all",
        "colliding_entities": store.colliding_entities(universe=universe, limit=limit),
        "stats"             : store.stats()["continuity_graph"],
    }


@app.get("/memories")
async def get_memories(user_id: str, universe: Optional[str] = None, include_inactive: bool = False):
    if store is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="PostgreSQL store not connected")
    return {
        "user_id" : user_id,
        "memories": store.list_memories(user_id=user_id, universe=universe, include_inactive=include_inactive),
    }


@app.delete("/memories/{memory_id}")
async def delete_memory(memory_id: str, user_id: str):
    if store is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="PostgreSQL store not connected")
    closed = store.close_memory(memory_id, user_id)
    if not closed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")
    return {"ok": True, "id": memory_id}


@app.delete("/memories")
async def clear_user_memories(user_id: str, universe: Optional[str] = None):
    if store is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="PostgreSQL store not connected")
    count = store.clear_memories(user_id=user_id, universe=universe)
    return {"ok": True, "cleared": count}


@app.post("/chat")
async def chat(req: ChatRequest, request: Request):
    if not check_rate_limit(_safe_ip(request)):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded")
    if store is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="PostgreSQL store not connected")

    universe = req.universe or "all"
    history  = [m.model_dump() for m in req.history]
    loop     = asyncio.get_running_loop()

    # Layer 1: Contextual query rewriting for follow-up turns
    search_q = await loop.run_in_executor(executor, rewrite_query, req.question, history, _generate_short)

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


@app.post("/chat/stream")
async def chat_stream(req: ChatRequest, request: Request):
    if not check_rate_limit(_safe_ip(request)):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded")
    if store is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="PostgreSQL store not connected")

    universe = req.universe or "all"
    history  = [m.model_dump() for m in req.history]
    loop     = asyncio.get_running_loop()

    search_q = await loop.run_in_executor(executor, rewrite_query, req.question, history, _generate_short)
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
        yield _sse({"type": "sources", "sources": unique_sources})
        q: asyncio.Queue = asyncio.Queue()
        collected_tokens: list[str] = []

        def _run():
            try:
                stream = _generate_stream(prompt)
                if stream is not None:
                    for chunk in stream:
                        token = chunk.choices[0].delta.content
                        if token:
                            collected_tokens.append(token)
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
        if collected_tokens:
            _schedule_memory_update(req.user_id, universe, req.question, "".join(collected_tokens))
        yield _sse({"type": "done"})

    return StreamingResponse(
        stream_gen(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/agent")
async def agent_chat(req: AgentRequest, request: Request):
    if not check_rate_limit(_safe_ip(request)):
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


@app.post("/agent/stream")
async def agent_stream(req: AgentRequest, request: Request):
    if not check_rate_limit(_safe_ip(request)):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded")
    if store is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="PostgreSQL store not connected")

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
