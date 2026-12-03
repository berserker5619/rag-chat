"""
Unified Multi-Persona RAG Service (:8000) — PostgreSQL + pgvector.

Serves all registered personas (`omniverse`, `otakuai`, `darkarchive`) from a
single FastAPI process with shared connection pool, shared CrossEncoder
reranker, shared LLM clients (Groq primary + Ollama fallback), and strict
per-persona data and memory isolation.
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import os
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, List, Optional

from dotenv import load_dotenv

load_dotenv()

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

_RAG_CORE_DIR = os.path.join(_THIS_DIR, "..", "rag-core")
if _RAG_CORE_DIR not in sys.path:
    sys.path.insert(0, _RAG_CORE_DIR)

from rag_core import (  # noqa: E402
    build_llm_clients,
    extract_and_reconcile,
    format_memories_block,
    recall_memories,
    rewrite_query,
    sse as sse_event,
)

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import StreamingResponse  # noqa: E402
from openai import OpenAI  # noqa: E402
from pydantic import BaseModel, Field, field_validator  # noqa: E402

from agent import run_agent  # noqa: E402
from config import (  # noqa: E402
    CHAT_MODEL as _CFG_CHAT_MODEL,
    CORS_ORIGINS,
    DATABASE_URL,
    EMBEDDING_MODEL,
    GROQ_API_KEY,
    HOST,
    INTERNAL_API_TOKEN as _CFG_INTERNAL_API_TOKEN,
    LLM_BACKEND,
    MEMORY_MODEL as _CFG_MEMORY_MODEL,
    OLLAMA_BASE_URL,
    OLLAMA_CHAT_MODEL,
    PORT,
    RERANK_POOL,
    TOP_K,
)
from personas import PERSONAS, PersonaSpec, get_persona  # noqa: E402
from personas.continuity import (  # noqa: E402
    continuity_label,
    detect_continuities,
    extract_entities,
)
from store import PGVectorStore  # noqa: E402

# ── Shared LLM clients ────────────────────────────────────────────────────────

llm_clients = build_llm_clients(
    backend=LLM_BACKEND,
    groq_api_key=GROQ_API_KEY,
    chat_model=_CFG_CHAT_MODEL,
    ollama_base_url=OLLAMA_BASE_URL,
    ollama_chat_model=OLLAMA_CHAT_MODEL,
)
CHAT_MODEL = llm_clients.chat_model
MEMORY_MODEL = _CFG_MEMORY_MODEL or CHAT_MODEL
INTERNAL_API_TOKEN = _CFG_INTERNAL_API_TOKEN.strip()
_embed_client: Optional[OpenAI] = (
    OpenAI(base_url=OLLAMA_BASE_URL, api_key="local") if OLLAMA_BASE_URL else None
)

# ── Constants ─────────────────────────────────────────────────────────────────

MAX_QUESTION_LENGTH = 500
MIN_QUESTION_LENGTH = 2
MAX_HISTORY_LENGTH = 10
REQUEST_TIMEOUT = 120
AGENT_TIMEOUT = 600
RATE_LIMIT_REQUESTS = 10
RATE_LIMIT_WINDOW = 60
DB_MAX_WORKERS = 4
STREAM_MAX_WORKERS = 8
REWRITE_TIMEOUT = 3.0
SSE_KEEPALIVE_SECONDS = 15.0

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("rag-service")

# ── Global singletons ─────────────────────────────────────────────────────────

store: Optional[PGVectorStore] = None
reranker: Any = None
db_executor: ThreadPoolExecutor = ThreadPoolExecutor(max_workers=DB_MAX_WORKERS)
stream_executor: ThreadPoolExecutor = ThreadPoolExecutor(max_workers=STREAM_MAX_WORKERS)
memory_executor: ThreadPoolExecutor = ThreadPoolExecutor(max_workers=1)
rate_limiter: dict[str, list[float]] = {}
_rate_limit_lock = threading.Lock()
_UNSET: Any = object()


def _load_reranker() -> Any:
    """Load the shared CrossEncoder reranker (isolated for easy mocking in tests)."""
    from sentence_transformers import CrossEncoder

    return CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")


# ── Auth & Rate Limiting ──────────────────────────────────────────────────────


def _verify_internal_token(
    x_internal_token: Optional[str] = Header(default=None, alias="X-Internal-Token"),
) -> None:
    if INTERNAL_API_TOKEN and not hmac.compare_digest(x_internal_token or "", INTERNAL_API_TOKEN):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing internal API token",
        )


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if xff:
        return xff
    return request.client.host if request.client else "unknown"


def _rate_limit_key(request: Request, user_id: Optional[str] = None) -> str:
    if user_id:
        return f"user:{user_id}"
    return _client_ip(request)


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
    if not check_rate_limit(f"ip:{_client_ip(request)}"):
        return False
    if user_id:
        return check_rate_limit(f"user:{user_id}")
    return True


async def _cleanup_rate_limiter() -> None:
    while True:
        await asyncio.sleep(RATE_LIMIT_WINDOW)
        now = time.time()
        with _rate_limit_lock:
            for key in list(rate_limiter.keys()):
                hits = [t for t in rate_limiter[key] if now - t < RATE_LIMIT_WINDOW]
                if hits:
                    rate_limiter[key] = hits
                else:
                    del rate_limiter[key]


# ── Persona resolution & validation ───────────────────────────────────────────


def _resolve_persona(persona: str) -> PersonaSpec:
    try:
        return get_persona(persona)
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown persona: {persona}",
        )


def _validate_universe(spec: PersonaSpec, universe: Optional[str]) -> str:
    target = (universe or spec.default_universe).strip().lower()
    valid = spec.valid_universes()
    if target == "all" and "all" not in valid:
        return spec.default_universe
    if target not in valid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid universe '{target}' for persona '{spec.id}'. Valid: {sorted(valid)}",
        )
    return target


# ── Lifespan ──────────────────────────────────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI):
    global store, reranker, db_executor, stream_executor, memory_executor

    log.info("=" * 60)
    log.info("Unified Multi-Persona RAG Service — PostgreSQL + pgvector")
    log.info("Personas    : %s", ", ".join(PERSONAS.keys()))
    log.info("Chat model  : %s", llm_clients.chat_model)
    log.info("Embed model : %s", EMBEDDING_MODEL)
    log.info("=" * 60)
    if not INTERNAL_API_TOKEN:
        log.warning(
            "INTERNAL_API_TOKEN is empty — internal API authentication is disabled."
        )

    if getattr(db_executor, "_shutdown", False):
        db_executor = ThreadPoolExecutor(max_workers=DB_MAX_WORKERS)
    if getattr(stream_executor, "_shutdown", False):
        stream_executor = ThreadPoolExecutor(max_workers=STREAM_MAX_WORKERS)
    if getattr(memory_executor, "_shutdown", False):
        memory_executor = ThreadPoolExecutor(max_workers=1)

    opened_here = False
    if store is None:
        s: Optional[PGVectorStore] = None
        try:
            s = PGVectorStore(DATABASE_URL)
            s.open()
            s.ensure_schema()
            store = s
            opened_here = True
            log.info("PostgreSQL connected")
        except Exception as e:
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass
            log.error("PostgreSQL unavailable: %s", e)
            store = None

    if reranker is None:
        try:
            reranker = _load_reranker()
            log.info("Cross-encoder reranker loaded")
        except Exception as e:
            log.warning("Reranker unavailable: %s", e)

    cleanup_task = asyncio.create_task(_cleanup_rate_limiter())
    log.info("Unified RAG service ready")

    try:
        yield
    finally:
        cleanup_task.cancel()
        if opened_here and store is not None:
            try:
                store.close()
            except Exception:
                pass
            store = None
        db_executor.shutdown(wait=False)
        stream_executor.shutdown(wait=False)
        memory_executor.shutdown(wait=False)
        log.info("Unified RAG service shutting down")


app = FastAPI(title="Unified Multi-Persona RAG Service", version="3.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials="*" not in CORS_ORIGINS,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Internal-Token", "Authorization"],
)


# ── Pydantic models (v2) ──────────────────────────────────────────────────────


class Message(BaseModel):
    role: str = Field(..., pattern="^(user|assistant|system)$")
    content: str = Field(..., min_length=1, max_length=10000)


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=MIN_QUESTION_LENGTH, max_length=MAX_QUESTION_LENGTH)
    history: List[Message] = Field(default_factory=list)
    universe: Optional[str] = Field(default=None, max_length=64)
    continuity: Optional[str] = Field(default=None, max_length=64)
    user_id: Optional[str] = Field(default=None, max_length=128)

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


# ── Hybrid Retrieval + CrossEncoder Reranking ─────────────────────────────────


def _embed_query(text: str) -> Optional[list[float]]:
    try:
        if _embed_client is not None:
            resp = _embed_client.embeddings.create(model=EMBEDDING_MODEL, input=text)
            return list(resp.data[0].embedding)
        import ollama

        return ollama.embeddings(model=EMBEDDING_MODEL, prompt=text)["embedding"]
    except Exception as e:
        log.warning("Query embedding failed (using full-text only): %s", e)
        return None


def _rerank(
    query: str,
    chunks: list[str],
    sources: list[str],
    top_k: int = TOP_K,
) -> tuple[list[str], list[str]]:
    if reranker is not None and chunks:
        pairs = [[query, c] for c in chunks]
        scores = reranker.predict(pairs)
        ranked = sorted(zip(scores, chunks, sources), key=lambda x: x[0], reverse=True)[:top_k]
        return [r[1] for r in ranked], [r[2] for r in ranked]
    return chunks[:top_k], sources[:top_k]


def _retrieve_for_persona(
    persona: str,
    query: str,
    continuity: Optional[str] = None,
    universe: str = "all",
    top_k: int = TOP_K,
    query_embedding: Any = _UNSET,
) -> tuple[list[str], list[str]]:
    if store is None:
        return [], []
    emb = _embed_query(query) if query_embedding is _UNSET else query_embedding
    rows = store.hybrid_search(
        persona=persona,
        query=query,
        query_embedding=emb,
        universe=universe,
        continuity=continuity,
        pool_size=RERANK_POOL,
    )
    chunks = [r.get("text", "") for r in rows]
    sources = [r.get("source") or r.get("title") or "" for r in rows]
    return _rerank(query, chunks, sources, top_k=top_k)


def _lookup_for_persona(
    persona: str,
    name: str,
    continuity: Optional[str] = None,
    universe: str = "all",
) -> tuple[list[str], list[str]]:
    if store is None:
        return [], []
    rows = store.lookup_entity(
        persona=persona,
        entity_name=name,
        continuity=continuity,
        universe=universe,
        limit=TOP_K,
    )
    if rows:
        chunks = [r.get("text", "") for r in rows]
        sources = [r.get("source") or r.get("title") or "" for r in rows]
        return chunks, sources
    enriched = f"{name} biography history powers fate timeline"
    return _retrieve_for_persona(
        persona=persona,
        query=enriched,
        continuity=continuity,
        universe=universe,
        top_k=TOP_K,
    )


def _compare_continuities_for_persona(
    persona: str,
    entity: str,
    universe: str = "all",
) -> tuple[list[str], list[str]]:
    if store is None:
        return [], []
    conts = store.entity_continuities(persona=persona, entity_name=entity, universe=universe)
    if len(conts) < 2:
        return _lookup_for_persona(persona=persona, name=entity, universe=universe)

    per_slice = max(2, TOP_K // len(conts))
    all_chunks: list[str] = []
    all_sources: list[str] = []
    for cont in conts[:3]:
        c, s = _retrieve_for_persona(
            persona=persona,
            query=entity,
            continuity=cont,
            universe=universe,
            top_k=per_slice,
        )
        for chunk, src in zip(c, s):
            all_chunks.append(f"### {continuity_label(cont)}\n{chunk}")
            all_sources.append(src)
    return all_chunks, all_sources


def _retrieve_planned(
    spec: PersonaSpec,
    question: str,
    search_query: str,
    universe: str,
    explicit_continuity: Optional[str] = None,
    query_embedding: Any = _UNSET,
) -> tuple[list[str], list[str], dict]:
    if store is None:
        return [], [], {"mode": "standard", "continuities": [], "entities": [], "reason": "no_store"}

    if not spec.has_continuity:
        c, s = _retrieve_for_persona(
            spec.id, search_query, universe=universe, query_embedding=query_embedding
        )
        return c, s, {"mode": "standard", "continuities": [], "entities": [], "reason": "default"}

    if explicit_continuity:
        plan = {
            "mode": "filtered",
            "continuities": [explicit_continuity],
            "entities": [],
            "reason": "request_param",
        }
        c, s = _retrieve_for_persona(
            spec.id,
            search_query,
            continuity=explicit_continuity,
            universe=universe,
            query_embedding=query_embedding,
        )
        return c, s, plan

    allowed: tuple[str, ...] | list[str] = spec.continuities
    if universe != "all" and universe in spec.universes:
        allowed = spec.universes[universe].get("continuities") or spec.continuities

    explicit = detect_continuities(search_query, allowed=allowed)
    if not explicit and search_query != question:
        explicit = detect_continuities(question, allowed=allowed)
    entities = extract_entities(search_query) or extract_entities(question)

    if len(explicit) >= 2:
        plan = {
            "mode": "dialectic",
            "continuities": explicit[:3],
            "entities": entities,
            "reason": "explicit_continuity",
        }
        return _run_dialectic_slices(
            spec.id, search_query, universe, plan, query_embedding=query_embedding
        )

    if len(explicit) == 1:
        plan = {
            "mode": "filtered",
            "continuities": explicit,
            "entities": entities,
            "reason": "explicit_continuity",
        }
        c, s = _retrieve_for_persona(
            spec.id,
            search_query,
            continuity=explicit[0],
            universe=universe,
            query_embedding=query_embedding,
        )
        return c, s, plan

    # Check entity collisions or comparison queries
    colliding: list[str] = []
    for ent in entities:
        conts = store.entity_continuities(spec.id, ent, universe=universe)
        if len(conts) >= 2:
            for cont in conts:
                if cont not in colliding:
                    colliding.append(cont)

    if len(colliding) >= 2:
        plan = {
            "mode": "dialectic",
            "continuities": colliding[:3],
            "entities": entities,
            "reason": "entity_collision" if not spec.is_comparison(question) else "comparison_collision",
        }
        return _run_dialectic_slices(
            spec.id, search_query, universe, plan, query_embedding=query_embedding
        )

    if spec.is_comparison(question) and len(allowed) >= 2 and universe != "all":
        plan = {
            "mode": "dialectic",
            "continuities": list(allowed)[:2],
            "entities": entities,
            "reason": "comparison_query",
        }
        return _run_dialectic_slices(
            spec.id, search_query, universe, plan, query_embedding=query_embedding
        )

    c, s = _retrieve_for_persona(
        spec.id, search_query, universe=universe, query_embedding=query_embedding
    )
    return c, s, {"mode": "standard", "continuities": [], "entities": entities, "reason": "default"}


def _run_dialectic_slices(
    persona: str,
    query: str,
    universe: str,
    plan: dict,
    query_embedding: Any = _UNSET,
) -> tuple[list[str], list[str], dict]:
    conts = plan["continuities"]
    per_slice = max(2, TOP_K // len(conts))
    all_chunks: list[str] = []
    all_sources: list[str] = []
    for cont in conts[:3]:
        c, s = _retrieve_for_persona(
            persona=persona,
            query=query,
            continuity=cont,
            universe=universe,
            top_k=per_slice,
            query_embedding=query_embedding,
        )
        for chunk, src in zip(c, s):
            all_chunks.append(f"### {continuity_label(cont)}\n{chunk}")
            all_sources.append(src)
    return all_chunks, all_sources, plan


# ── LLM Generation & Fallback ─────────────────────────────────────────────────


def _with_fallback(primary, fallback, retries: int = 1, wait: float = 5.0):
    if fallback is None:
        return primary()

    import groq as _groq

    for attempt in range(retries + 1):
        try:
            return primary()
        except _groq.RateLimitError:
            if attempt < retries:
                time.sleep(wait)
                continue
            if fallback is not None:
                log.warning(
                    "Groq rate-limited — falling back to local model (%s)",
                    llm_clients.fallback_model,
                )
                return fallback()
            raise
        except _groq.APIError as e:
            if fallback is not None:
                log.warning(
                    "Groq API error (%s) — falling back to local model (%s)",
                    e,
                    llm_clients.fallback_model,
                )
                return fallback()
            raise


def _generate_short(prompt: str, max_tokens: int = 200) -> str:
    """Fast low-temperature helper for query rewriting and memory extraction."""
    messages = [{"role": "user", "content": prompt}]

    def primary():
        r = llm_clients.client.chat.completions.create(
            model=MEMORY_MODEL,
            messages=messages,
            temperature=0.0,
            max_tokens=max_tokens,
        )
        return (r.choices[0].message.content or "").strip()

    def fallback():
        if llm_clients.fallback_client is None:
            raise RuntimeError("Fallback client not configured")
        r = llm_clients.fallback_client.chat.completions.create(
            model=str(llm_clients.fallback_model),
            messages=messages,
            temperature=0.0,
            max_tokens=max_tokens,
        )
        return (r.choices[0].message.content or "").strip()

    res = _with_fallback(primary, fallback if llm_clients.fallback_client is not None else None)
    return res if isinstance(res, str) else ""


def _generate(prompt: str, max_tokens: int = 2048) -> str:
    messages = [{"role": "user", "content": prompt}]

    def primary():
        r = llm_clients.client.chat.completions.create(
            model=llm_clients.chat_model,
            messages=messages,
            temperature=0.3,
            top_p=0.9,
            max_tokens=max_tokens,
        )
        return (r.choices[0].message.content or "").strip()

    def fallback():
        if llm_clients.fallback_client is None:
            raise RuntimeError("Fallback client not configured")
        r = llm_clients.fallback_client.chat.completions.create(
            model=str(llm_clients.fallback_model),
            messages=messages,
            temperature=0.3,
            top_p=0.9,
            max_tokens=max_tokens,
        )
        return (r.choices[0].message.content or "").strip()

    res = _with_fallback(primary, fallback if llm_clients.fallback_client is not None else None)
    return res if isinstance(res, str) else ""


def _generate_stream(prompt: str, max_tokens: int = 2048):
    messages = [{"role": "user", "content": prompt}]

    def primary():
        return llm_clients.client.chat.completions.create(
            model=llm_clients.chat_model,
            messages=messages,
            temperature=0.3,
            top_p=0.9,
            max_tokens=max_tokens,
            stream=True,
        )

    def fallback():
        if llm_clients.fallback_client is None:
            raise RuntimeError("Fallback client not configured")
        return llm_clients.fallback_client.chat.completions.create(
            model=str(llm_clients.fallback_model),
            messages=messages,
            temperature=0.3,
            top_p=0.9,
            max_tokens=max_tokens,
            stream=True,
        )

    return _with_fallback(primary, fallback if llm_clients.fallback_client is not None else None)


# ── Query Rewriting & Background Memory Reconciliation ────────────────────────


async def _rewrite_query_safe(
    loop: asyncio.AbstractEventLoop,
    question: str,
    history: list[dict],
) -> str:
    try:
        return await asyncio.wait_for(
            loop.run_in_executor(db_executor, rewrite_query, question, history, _generate_short),
            timeout=REWRITE_TIMEOUT,
        )
    except Exception as e:
        log.warning("Query rewrite timed out or failed, falling back to original question: %s", e)
        return question


def _schedule_memory_update(
    persona: str,
    user_id: Optional[str],
    universe: str,
    user_msg: str,
    assistant_msg: str,
) -> None:
    if not user_id or store is None or not assistant_msg:
        return
    mem_store = store.memory_store_for(persona)

    def _bg() -> None:
        try:
            ops = extract_and_reconcile(
                store=mem_store,
                user_id=user_id,
                universe=universe,
                user_msg=user_msg,
                assistant_msg=assistant_msg,
                llm_fn=_generate_short,
                embed_fn=_embed_query,
            )
            if ops:
                log.info("[Memory:%s] user=%s ops=%s", persona, user_id[:8], ops)
        except Exception as e:
            log.warning("[Memory:%s] background reconcile failed: %s", persona, e)

    memory_executor.submit(_bg)


# ── Global Routes ─────────────────────────────────────────────────────────────


@app.get("/health")
def global_health():
    db_ok = False
    if store is not None:
        try:
            db_ok = bool(store.ping())
        except Exception:
            db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "db": db_ok,
        "personas": list(PERSONAS.keys()),
    }


# ── Per-Persona Health, Stats & Continuities ──────────────────────────────────


@app.get("/{persona}/health")
def persona_health(persona: str):
    spec = _resolve_persona(persona)
    db_ok = False
    if store is not None:
        try:
            db_ok = bool(store.ping())
        except Exception:
            db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "persona": spec.id,
        "db": db_ok,
        "storage": "postgresql+pgvector",
        "chat_model": llm_clients.chat_model,
        "embed_model": EMBEDDING_MODEL,
    }


@app.get("/{persona}/health/deep", dependencies=[Depends(_verify_internal_token)])
async def persona_health_deep(persona: str, request: Request):
    spec = _resolve_persona(persona)
    if not _check_rate_limit(request):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded",
        )
    loop = asyncio.get_running_loop()
    rag_ok = False
    if store is not None:
        try:
            st = await loop.run_in_executor(db_executor, lambda: store.stats(persona=spec.id))
            rag_ok = st.get("total_chunks", 0) > 0
        except Exception:
            rag_ok = False
    llm_ok = False
    try:
        await asyncio.wait_for(
            loop.run_in_executor(
                None,
                lambda: llm_clients.client.chat.completions.create(
                    model=llm_clients.chat_model,
                    messages=[{"role": "user", "content": "ping"}],
                    max_tokens=5,
                ),
            ),
            timeout=10,
        )
        llm_ok = True
    except Exception:
        pass
    return {
        "status": "ok" if rag_ok and llm_ok else "degraded",
        "persona": spec.id,
        "rag": rag_ok,
        "llm": llm_ok,
        "reranker": reranker is not None,
    }


@app.get("/{persona}/stats")
def persona_stats(persona: str):
    spec = _resolve_persona(persona)
    if store is None:
        st = {
            "persona": spec.id,
            "universes": {},
            "total_chunks": 0,
            "embedded_chunks": 0,
            "continuity_graph": {"total_entities": 0, "colliding_entities": 0},
        }
    else:
        st = store.stats(persona=spec.id)
    return {**st, "storage": "postgresql+pgvector", "reranker": reranker is not None}


@app.get("/{persona}/continuities")
def persona_continuities(
    persona: str,
    universe: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500),
):
    spec = _resolve_persona(persona)
    if not spec.has_continuity:
        return {"collisions": []}
    if store is None:
        return {
            "persona": spec.id,
            "universe": universe or "all",
            "collisions": [],
            "stats": {"total_entities": 0, "colliding_entities": 0},
        }
    return {
        "persona": spec.id,
        "universe": universe or "all",
        "collisions": store.list_collisions(spec.id, limit=limit, universe=universe),
        "stats": store.stats(persona=spec.id).get("continuity_graph", {}),
    }


# ── Per-Persona Memory CRUD ───────────────────────────────────────────────────


@app.get("/{persona}/memories", dependencies=[Depends(_verify_internal_token)])
def get_memories(
    persona: str,
    request: Request,
    user_id: str = Query(..., min_length=1, max_length=128),
    universe: Optional[str] = None,
    include_inactive: bool = False,
):
    spec = _resolve_persona(persona)
    if not _check_rate_limit(request, user_id=user_id):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded",
        )
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PostgreSQL store not connected",
        )
    mem_store = store.memory_store_for(spec.id)
    return {
        "persona": spec.id,
        "user_id": user_id,
        "memories": mem_store.list_memories(
            user_id=user_id,
            universe=universe,
            include_inactive=include_inactive,
        ),
    }


@app.delete("/{persona}/memories/{memory_id}", dependencies=[Depends(_verify_internal_token)])
def delete_memory(
    persona: str,
    memory_id: uuid.UUID,
    request: Request,
    user_id: str = Query(..., min_length=1, max_length=128),
):
    spec = _resolve_persona(persona)
    if not _check_rate_limit(request, user_id=user_id):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded",
        )
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PostgreSQL store not connected",
        )
    mem_store = store.memory_store_for(spec.id)
    closed = mem_store.close_memory(str(memory_id), user_id)
    if not closed:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Memory not found",
        )
    return {"ok": True, "persona": spec.id, "id": str(memory_id)}


@app.delete("/{persona}/memories", dependencies=[Depends(_verify_internal_token)])
def clear_user_memories(
    persona: str,
    request: Request,
    user_id: str = Query(..., min_length=1, max_length=128),
    universe: Optional[str] = None,
):
    spec = _resolve_persona(persona)
    if not _check_rate_limit(request, user_id=user_id):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded",
        )
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PostgreSQL store not connected",
        )
    mem_store = store.memory_store_for(spec.id)
    count = mem_store.clear_memories(user_id=user_id, universe=universe)
    return {"ok": True, "persona": spec.id, "cleared": count}


# ── Per-Persona Chat & Streaming Chat ─────────────────────────────────────────


async def _prepare_chat_context(
    spec: PersonaSpec,
    req: ChatRequest,
    universe: str,
) -> tuple[str, str, list[str], dict, list[dict]]:
    history = [m.model_dump() for m in req.history]
    loop = asyncio.get_running_loop()

    search_q = await _rewrite_query_safe(loop, req.question, history)
    q_emb = await loop.run_in_executor(db_executor, _embed_query, search_q)

    chunks, sources, plan = await loop.run_in_executor(
        db_executor,
        lambda: _retrieve_planned(
            spec, req.question, search_q, universe, req.continuity, query_embedding=q_emb
        ),
    )

    memories: list[dict] = []
    if req.user_id and store is not None:
        mem_store = store.memory_store_for(spec.id)
        memories = await loop.run_in_executor(
            db_executor,
            lambda: recall_memories(mem_store, req.user_id, q_emb, universe=universe),
        )

    mem_block = format_memories_block(memories)
    chunk_pairs = list(zip(chunks, sources))
    active_continuity = (
        plan["continuities"][0]
        if plan.get("mode") == "filtered" and plan.get("continuities")
        else None
    )
    dialectic_blocks = plan if plan.get("mode") == "dialectic" else None

    prompt = spec.build_chat_prompt(
        question=req.question,
        chunks=chunk_pairs,
        history=history,
        memories_block=mem_block,
        universe=universe,
        continuity=active_continuity,
        dialectic_blocks=dialectic_blocks,
    )
    return prompt, search_q, sources, plan, memories


@app.post("/{persona}/chat", dependencies=[Depends(_verify_internal_token)])
async def chat(persona: str, req: ChatRequest, request: Request):
    spec = _resolve_persona(persona)
    if not _check_rate_limit(request, user_id=req.user_id):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded",
        )
    universe = _validate_universe(spec, req.universe)
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PostgreSQL store not connected",
        )

    prompt, search_q, sources, plan, memories = await _prepare_chat_context(spec, req, universe)
    loop = asyncio.get_running_loop()

    try:
        answer = await asyncio.wait_for(
            loop.run_in_executor(db_executor, lambda: _generate(prompt, max_tokens=spec.max_tokens)),
            timeout=REQUEST_TIMEOUT,
        )
    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Generation timed out",
        )

    _schedule_memory_update(spec.id, req.user_id, universe, req.question, answer)

    return {
        "request_id": str(uuid.uuid4())[:8],
        "persona": spec.id,
        "answer": answer,
        "sources": list(dict.fromkeys(sources))[:5],
        "retrieval_plan": plan,
        "rewritten_query": search_q if search_q != req.question else None,
        "memories_used": len(memories),
        "timestamp": datetime.now().isoformat(),
    }


@app.post("/{persona}/chat/stream", dependencies=[Depends(_verify_internal_token)])
async def chat_stream(persona: str, req: ChatRequest, request: Request):
    spec = _resolve_persona(persona)
    if not _check_rate_limit(request, user_id=req.user_id):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded",
        )
    universe = _validate_universe(spec, req.universe)
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PostgreSQL store not connected",
        )

    prompt, _search_q, sources, _plan, _memories = await _prepare_chat_context(spec, req, universe)
    unique_sources = list(dict.fromkeys(sources))[:5]
    loop = asyncio.get_running_loop()

    async def stream_gen():
        cancel_event = threading.Event()
        q: asyncio.Queue = asyncio.Queue()
        collected_tokens: list[str] = []

        def _run() -> None:
            stream = None
            try:
                stream = _generate_stream(prompt, max_tokens=spec.max_tokens)
                if stream is not None:
                    for chunk in stream:
                        if cancel_event.is_set():
                            break
                        if not chunk.choices:
                            continue
                        token = chunk.choices[0].delta.content
                        if token:
                            collected_tokens.append(token)
                            loop.call_soon_threadsafe(q.put_nowait, ("token", token))
            except Exception as e:
                log.error("Stream error (%s): %s", spec.id, e)
                if not cancel_event.is_set():
                    loop.call_soon_threadsafe(q.put_nowait, ("error", "Stream failed"))
            finally:
                if stream is not None:
                    close_fn = getattr(stream, "close", None)
                    if callable(close_fn):
                        try:
                            close_fn()
                        except Exception:
                            pass
                loop.call_soon_threadsafe(q.put_nowait, None)

        try:
            yield sse_event({"type": "sources", "sources": unique_sources})
            loop.run_in_executor(stream_executor, _run)
            deadline = loop.time() + REQUEST_TIMEOUT
            while True:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    yield sse_event(
                        {"type": "error", "message": "Stream timed out", "content": "Stream timed out"}
                    )
                    return
                try:
                    item = await asyncio.wait_for(
                        q.get(), timeout=min(remaining, SSE_KEEPALIVE_SECONDS)
                    )
                except asyncio.TimeoutError:
                    if deadline - loop.time() <= 0:
                        yield sse_event(
                            {"type": "error", "message": "Stream timed out", "content": "Stream timed out"}
                        )
                        return
                    yield ": ping\n\n"
                    continue
                if item is None:
                    break
                kind, payload = item
                if kind == "error":
                    yield sse_event({"type": "error", "message": payload, "content": payload})
                    return
                yield sse_event({"type": "token", "token": payload})
            if collected_tokens:
                _schedule_memory_update(
                    spec.id, req.user_id, universe, req.question, "".join(collected_tokens)
                )
            yield sse_event({"type": "done"})
        finally:
            cancel_event.set()

    return StreamingResponse(
        stream_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ── Per-Persona ReAct Agent & Streaming Agent ─────────────────────────────────


def _agent_callbacks(spec: PersonaSpec, universe: str):
    if spec.has_continuity:
        retrieve_fn = lambda q, c=None: _retrieve_for_persona(
            spec.id, q, continuity=c, universe=universe
        )
        lookup_fn = lambda n, c=None: _lookup_for_persona(
            spec.id, n, continuity=c, universe=universe
        )
        compare_fn = lambda e: _compare_continuities_for_persona(
            spec.id, e, universe=universe
        )
    else:
        retrieve_fn = lambda q: _retrieve_for_persona(spec.id, q, universe=universe)
        lookup_fn = lambda n: _lookup_for_persona(spec.id, n, universe=universe)
        compare_fn = None
    return retrieve_fn, lookup_fn, compare_fn


@app.post("/{persona}/agent", dependencies=[Depends(_verify_internal_token)])
async def agent_chat(persona: str, req: AgentRequest, request: Request):
    spec = _resolve_persona(persona)
    if not _check_rate_limit(request, user_id=req.user_id):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded",
        )
    universe = _validate_universe(spec, req.universe)
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PostgreSQL store not connected",
        )

    history = [m.model_dump() for m in req.history]
    retrieve_fn, lookup_fn, compare_fn = _agent_callbacks(spec, universe)
    cancel_event = threading.Event()
    timer = threading.Timer(AGENT_TIMEOUT, cancel_event.set)
    timer.daemon = True

    def _run_sync() -> tuple[list[dict], Optional[dict]]:
        steps: list[dict] = []
        final: Optional[dict] = None
        timer.start()
        try:
            for event in run_agent(
                spec,
                req.question,
                history=history,
                universe=universe,
                retrieve_fn=retrieve_fn,
                lookup_fn=lookup_fn,
                compare_fn=compare_fn,
                llm_clients=llm_clients,
                cancel_event=cancel_event,
            ):
                steps.append(event)
                if event.get("type") == "final_answer":
                    final = event
                if cancel_event.is_set():
                    break
        finally:
            timer.cancel()
        return steps, final

    loop = asyncio.get_running_loop()
    steps, final = await loop.run_in_executor(stream_executor, _run_sync)
    if cancel_event.is_set() and final is None:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Agent timed out",
        )

    return {
        "persona": spec.id,
        "answer": final["content"] if final else "No answer produced.",
        "sources": final.get("sources", []) if final else [],
        "steps": steps,
    }


@app.post("/{persona}/agent/stream", dependencies=[Depends(_verify_internal_token)])
async def agent_stream(persona: str, req: AgentRequest, request: Request):
    spec = _resolve_persona(persona)
    if not _check_rate_limit(request, user_id=req.user_id):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded",
        )
    universe = _validate_universe(spec, req.universe)
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PostgreSQL store not connected",
        )

    history = [m.model_dump() for m in req.history]
    retrieve_fn, lookup_fn, compare_fn = _agent_callbacks(spec, universe)

    async def stream_gen():
        loop = asyncio.get_running_loop()
        cancel_event = threading.Event()
        q: asyncio.Queue = asyncio.Queue()

        def _run() -> None:
            gen = None
            try:
                gen = run_agent(
                    spec,
                    req.question,
                    history=history,
                    universe=universe,
                    retrieve_fn=retrieve_fn,
                    lookup_fn=lookup_fn,
                    compare_fn=compare_fn,
                    llm_clients=llm_clients,
                    cancel_event=cancel_event,
                )
                for event in gen:
                    if cancel_event.is_set():
                        break
                    loop.call_soon_threadsafe(q.put_nowait, event)
            except Exception as e:
                log.error("Agent stream error (%s): %s", spec.id, e)
                if not cancel_event.is_set():
                    loop.call_soon_threadsafe(
                        q.put_nowait,
                        {
                            "type": "error",
                            "message": "Agent execution failed",
                            "content": "Agent execution failed",
                        },
                    )
            finally:
                if gen is not None:
                    close_fn = getattr(gen, "close", None)
                    if callable(close_fn):
                        try:
                            close_fn()
                        except Exception:
                            pass
                loop.call_soon_threadsafe(q.put_nowait, None)

        try:
            loop.run_in_executor(stream_executor, _run)
            deadline = loop.time() + AGENT_TIMEOUT
            while True:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    yield sse_event(
                        {"type": "error", "message": "Agent timed out", "content": "Agent timed out"}
                    )
                    return
                try:
                    event = await asyncio.wait_for(
                        q.get(), timeout=min(remaining, SSE_KEEPALIVE_SECONDS)
                    )
                except asyncio.TimeoutError:
                    if deadline - loop.time() <= 0:
                        yield sse_event(
                            {
                                "type": "error",
                                "message": "Agent timed out",
                                "content": "Agent timed out",
                            }
                        )
                        return
                    yield ": ping\n\n"
                    continue
                if event is None:
                    yield sse_event({"type": "done"})
                    return
                etype = event.get("type")
                if etype == "final_answer":
                    yield sse_event({"type": "final_answer", "content": event["content"]})
                    yield sse_event({"type": "sources", "sources": event.get("sources", [])})
                elif etype == "answer_token":
                    yield sse_event({"type": "token", "token": event["token"]})
                elif etype == "error":
                    msg = event.get("message") or event.get("content") or "Agent execution failed"
                    yield sse_event({"type": "error", "message": msg, "content": msg})
                    return
                else:
                    yield sse_event(event)
        finally:
            cancel_event.set()

    return StreamingResponse(
        stream_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=HOST, port=PORT)
