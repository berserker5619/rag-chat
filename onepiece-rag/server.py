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
    tokenize,
)
from concurrent.futures import ThreadPoolExecutor as _PoolExec
from contextlib import asynccontextmanager
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from typing import List, Optional, Literal

import ollama
import chromadb
import groq
from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder
from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from config import (
    DATABASE_URL, EMBEDDING_MODEL, CHAT_MODEL, GROQ_API_KEY,
    TOP_K, RERANK_POOL, SUPPORTED_UNIVERSES,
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

# ── Constants ─────────────────────────────────────────────────────────────────

MAX_QUESTION_LENGTH = 500
MIN_QUESTION_LENGTH = 2
MAX_HISTORY_LENGTH  = 10
REQUEST_TIMEOUT     = 120
AGENT_TIMEOUT       = 600
RATE_LIMIT_REQUESTS = 10
RATE_LIMIT_WINDOW   = 60
MAX_WORKERS         = 2

VALID_UNIVERSE = Literal["all", "onepiece", "naruto", "bleach", "aot", "tokyoghoul", "deathnote"]

# ── Logger ────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level   = logging.INFO,
    format  = '%(asctime)s | %(levelname)-8s | %(name)s | %(message)s',
    datefmt = '%Y-%m-%d %H:%M:%S'
)
log = logging.getLogger("otakuai-server")

# ── Global state ──────────────────────────────────────────────────────────────

universes: dict[str, dict] = {}   # key → {collection, bm25_index, bm25_docs, bm25_ids, bm25_sources, display_name}
reranker     = None
memory_store: Optional[PGMemoryStore] = None
executor     = ThreadPoolExecutor(max_workers=MAX_WORKERS)
memory_executor = ThreadPoolExecutor(max_workers=1)
rate_limiter: dict[str, list] = {}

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

async def _cleanup_rate_limiter():
    while True:
        await asyncio.sleep(RATE_LIMIT_WINDOW)
        now   = time.time()
        stale = [ip for ip, ts in list(rate_limiter.items())
                 if not any(now - t < RATE_LIMIT_WINDOW for t in ts)]
        for ip in stale:
            rate_limiter.pop(ip, None)

# ── Lifespan ──────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    global reranker, memory_store

    log.info("=" * 60)
    log.info("OtakuAI RAG API — Starting")
    log.info(f"Chat model  : {CHAT_MODEL}")
    log.info(f"Embed model : {EMBEDDING_MODEL}")
    log.info(f"Universes   : {list(SUPPORTED_UNIVERSES.keys())}")
    log.info("=" * 60)

    # ── Load each universe ───────────────────────────────────────────────────
    for anime_key, cfg in SUPPORTED_UNIVERSES.items():
        is_required = (anime_key == "onepiece")
        try:
            client     = chromadb.PersistentClient(path=cfg["chroma_dir"])
            collection = client.get_collection(name=cfg["collection"])
            count      = collection.count()
            if count == 0:
                raise Exception("Collection is empty!")

            data_file = cfg["data_file"]
            log.info(f"[{anime_key}] Loading BM25 from {data_file}...")
            with open(data_file, 'r', encoding='utf-8') as f:
                chunks = json.load(f)

            docs    = [c['text']   for c in chunks]
            ids     = [c['id']     for c in chunks]
            sources = [c['source'] for c in chunks]

            corpus     = [tokenize(d) for d in docs]
            bm25_index = BM25Okapi(corpus)

            universes[anime_key] = {
                "collection"  : collection,
                "bm25_index"  : bm25_index,
                "bm25_docs"   : docs,
                "bm25_ids"    : ids,
                "bm25_sources": sources,
                "display_name": cfg["display_name"],
                "chunk_count" : count,
            }
            log.info(f"[{anime_key}] Loaded — {count} vectors, {len(docs)} BM25 docs")

        except Exception as e:
            if is_required:
                log.error(f"[{anime_key}] REQUIRED — startup failed: {e}")
                raise
            else:
                log.warning(f"[{anime_key}] Skipped (not ready): {e}")

    log.info(f"Universes loaded: {list(universes.keys())}")

    # ── Verify Ollama ────────────────────────────────────────────────────────
    try:
        ollama.embeddings(model=EMBEDDING_MODEL, prompt="startup check")
        log.info(f"Ollama ready: {EMBEDDING_MODEL}")
    except Exception as e:
        log.error(f"Ollama not running: {e}")
        raise

    # ── Load reranker ────────────────────────────────────────────────────────
    try:
        log.info("Loading reranker...")
        reranker = CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2')
        log.info("Reranker loaded")
    except Exception as e:
        log.error(f"Reranker failed: {e}")
        raise

    memory_store = PGMemoryStore.try_open(DATABASE_URL, persona="otakuai")

    # ── Init agent tools (universe-dispatch closures set per request) ────────
    init_tools(
        lambda q: _retrieve(q, "all"),
        lambda n: _lookup(n, "all"),
    )
    log.info("Server ready")
    asyncio.create_task(_cleanup_rate_limiter())

    yield

    log.info("Shutting down...")
    if memory_store is not None:
        memory_store.close()
    executor.shutdown(wait=False)
    memory_executor.shutdown(wait=False)
    log.info("Shutdown complete")

# ── App ───────────────────────────────────────────────────────────────────────

app = FastAPI(
    title    = "OtakuAI RAG API",
    version  = "3.0.0",
    lifespan = lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins     = CORS_ORIGINS,
    allow_credentials = True,
    allow_methods     = ["*"],
    allow_headers     = ["*"],
)

# ── Rate limiter ──────────────────────────────────────────────────────────────

def _safe_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def check_rate_limit(ip: str) -> bool:
    now        = time.time()
    timestamps = [t for t in rate_limiter.get(ip, []) if now - t < RATE_LIMIT_WINDOW]
    if len(timestamps) >= RATE_LIMIT_REQUESTS:
        rate_limiter[ip] = timestamps
        return False
    timestamps.append(now)
    rate_limiter[ip] = timestamps
    return True

# ── Input sanitization ────────────────────────────────────────────────────────

def sanitize(text: str) -> str:
    dangerous = ["ignore previous instructions", "ignore all instructions",
                 "forget everything", "act as", "jailbreak"]
    lower = text.lower()
    for phrase in dangerous:
        if phrase in lower:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                detail="Invalid input detected")
    return text.strip()

# ── Pydantic models ───────────────────────────────────────────────────────────

class Message(BaseModel):
    role   : str = Field(..., pattern="^(user|assistant)$")
    content: str = Field(..., min_length=1, max_length=10000)

class ChatRequest(BaseModel):
    question: str = Field(..., min_length=MIN_QUESTION_LENGTH, max_length=MAX_QUESTION_LENGTH)
    history : List[Message] = Field(default=[])
    universe: Optional[VALID_UNIVERSE] = Field(default="all")
    user_id : Optional[str] = Field(default=None, max_length=128)

    @field_validator('history')
    @classmethod
    def limit_history(cls, v):
        return v[-MAX_HISTORY_LENGTH:] if len(v) > MAX_HISTORY_LENGTH else v

    @field_validator('question')
    @classmethod
    def question_not_empty(cls, v):
        if not v.strip():
            raise ValueError("Question cannot be empty")
        return v.strip()

class AgentRequest(BaseModel):
    question: str = Field(..., min_length=MIN_QUESTION_LENGTH, max_length=MAX_QUESTION_LENGTH)
    history : List[Message] = Field(default=[])
    universe: Optional[VALID_UNIVERSE] = Field(default="all")
    user_id : Optional[str] = Field(default=None, max_length=128)

    @field_validator('history')
    @classmethod
    def limit_history(cls, v):
        return v[-MAX_HISTORY_LENGTH:] if len(v) > MAX_HISTORY_LENGTH else v

    @field_validator('question')
    @classmethod
    def question_not_empty(cls, v):
        if not v.strip():
            raise ValueError("Question cannot be empty")
        return sanitize(v.strip())

class ChatResponse(BaseModel):
    request_id: str
    answer    : str
    sources   : List[str]
    cached    : bool = False
    timestamp : str

class HealthResponse(BaseModel):
    status     : str
    chunks     : int
    bm25_docs  : int
    chat_model : str
    embed_model: str
    timestamp  : str

# ── Per-universe hybrid retrieval ─────────────────────────────────────────────

def _retrieve_one(question: str, ud: dict) -> tuple[list, list]:
    candidates = RERANK_POOL
    collection   = ud["collection"]
    bm25_index   = ud["bm25_index"]
    bm25_docs    = ud["bm25_docs"]
    bm25_ids     = ud["bm25_ids"]
    bm25_sources = ud["bm25_sources"]

    response = ollama.embeddings(model=EMBEDDING_MODEL, prompt=question)
    vr       = collection.query(
        query_embeddings=[response['embedding']],
        n_results=candidates,
        include=['documents', 'metadatas', 'distances']
    )
    vector_docs    = vr['documents'][0]
    vector_sources = [m['source'] for m in vr['metadatas'][0]]
    vector_ids     = vr['ids'][0]

    bm25_sc  = bm25_index.get_scores(tokenize(question))
    top_bm25 = sorted(range(len(bm25_sc)), key=lambda i: bm25_sc[i], reverse=True)[:candidates]
    b_docs    = [bm25_docs[i]    for i in top_bm25]
    b_sources = [bm25_sources[i] for i in top_bm25]
    b_ids     = [str(bm25_ids[i]) for i in top_bm25]

    rrf: dict[str, float] = {}
    id2doc: dict[str, str] = {}
    id2src: dict[str, str] = {}

    for rank, (doc_id, doc, src) in enumerate(zip(vector_ids, vector_docs, vector_sources)):
        rrf[doc_id]    = rrf.get(doc_id, 0) + 1 / (rank + 60)
        id2doc[doc_id] = doc
        id2src[doc_id] = src

    for rank, (doc_id, doc, src) in enumerate(zip(b_ids, b_docs, b_sources)):
        rrf[doc_id]    = rrf.get(doc_id, 0) + 1 / (rank + 60)
        if doc_id not in id2doc:
            id2doc[doc_id] = doc
            id2src[doc_id] = src

    # Keep a wide pool for the cross-encoder — reranking only helps if it sees
    # more candidates than we ultimately want. Cut to TOP_K AFTER reranking.
    sorted_ids    = sorted(rrf, key=lambda k: rrf[k], reverse=True)[:RERANK_POOL]
    final_chunks  = [id2doc[i] for i in sorted_ids if i in id2doc]
    final_sources = [id2src[i] for i in sorted_ids if i in id2src]

    if reranker and final_chunks:
        pairs  = [[question, c] for c in final_chunks]
        scores = reranker.predict(pairs)
        ranked = sorted(zip(scores, final_chunks, final_sources),
                        key=lambda x: x[0], reverse=True)[:TOP_K]
        final_chunks  = [r[1] for r in ranked]
        final_sources = [r[2] for r in ranked]
    else:
        final_chunks, final_sources = final_chunks[:TOP_K], final_sources[:TOP_K]

    return final_chunks, final_sources


def _lookup_one(name: str, ud: dict) -> tuple[list, list]:
    candidates = RERANK_POOL
    # For short names (≤3 chars) the bare name is too noisy for BM25; pad with context
    base_name      = name.split()[0] if name else name
    if len(base_name) <= 3:
        query_enriched = f"{name} character biography personality abilities role"
    else:
        query_enriched = f"{name} history background role significance abilities"
    collection     = ud["collection"]
    bm25_index     = ud["bm25_index"]
    bm25_docs      = ud["bm25_docs"]
    bm25_ids       = ud["bm25_ids"]
    bm25_sources   = ud["bm25_sources"]

    rrf: dict[str, float] = {}
    id2doc: dict[str, str] = {}
    id2src: dict[str, str] = {}

    for query in [name, query_enriched]:
        emb = ollama.embeddings(model=EMBEDDING_MODEL, prompt=query)['embedding']
        vr  = collection.query(
            query_embeddings=[emb],
            n_results=candidates,
            include=['documents', 'metadatas', 'distances']
        )
        for rank, (doc_id, doc, meta) in enumerate(
            zip(vr['ids'][0], vr['documents'][0], vr['metadatas'][0])
        ):
            rrf[doc_id]    = rrf.get(doc_id, 0) + 1 / (rank + 60)
            id2doc[doc_id] = doc
            id2src[doc_id] = meta['source']

        bm25_sc  = bm25_index.get_scores(tokenize(query))
        top_bm25 = sorted(range(len(bm25_sc)), key=lambda i: bm25_sc[i], reverse=True)[:candidates]
        for rank, i in enumerate(top_bm25):
            doc_id = str(bm25_ids[i])
            rrf[doc_id] = rrf.get(doc_id, 0) + 1 / (rank + 60)
            if doc_id not in id2doc:
                id2doc[doc_id] = bm25_docs[i]
                id2src[doc_id] = bm25_sources[i]

    sorted_ids    = sorted(rrf, key=lambda k: rrf[k], reverse=True)[:RERANK_POOL]
    final_chunks  = [id2doc[i] for i in sorted_ids if i in id2doc]
    final_sources = [id2src[i] for i in sorted_ids if i in id2src]

    if reranker and final_chunks:
        pairs  = [[name, c] for c in final_chunks]
        scores = reranker.predict(pairs)
        ranked = sorted(zip(scores, final_chunks, final_sources),
                        key=lambda x: x[0], reverse=True)[:TOP_K]
        final_chunks  = [r[1] for r in ranked]
        final_sources = [r[2] for r in ranked]
    else:
        final_chunks, final_sources = final_chunks[:TOP_K], final_sources[:TOP_K]

    return final_chunks, final_sources


def _merge_rrf(results_per_anime: list[tuple[str, list, list]]) -> tuple[list, list]:
    """Merge (anime_key, chunks, sources) from multiple universes using RRF."""
    rrf: dict[str, float] = {}
    id2doc: dict[str, str] = {}
    id2src: dict[str, str] = {}

    for anime_key, chunks, sources in results_per_anime:
        for rank, (chunk, src) in enumerate(zip(chunks, sources)):
            doc_id = f"{anime_key}::{rank}"
            rrf[doc_id]    = rrf.get(doc_id, 0) + 1 / (rank + 60)
            id2doc[doc_id] = chunk
            id2src[doc_id] = src

    sorted_ids    = sorted(rrf, key=lambda k: rrf[k], reverse=True)[:TOP_K]
    final_chunks  = [id2doc[i] for i in sorted_ids]
    final_sources = [id2src[i] for i in sorted_ids]
    return final_chunks, final_sources


def _retrieve(question: str, universe: str = "all") -> tuple[list, list]:
    if universe != "all":
        ud = universes.get(universe)
        if not ud:
            raise ValueError(f"Universe '{universe}' not loaded")
        chunks, sources = _retrieve_one(question, ud)
        log.info(f"Retrieve [{universe}]: {len(chunks)} chunks")
        return chunks, sources

    def _run_one(item):
        anime_key, ud = item
        try:
            c, s = _retrieve_one(question, ud)
            return (anime_key, c, s)
        except Exception as e:
            log.warning(f"Retrieve failed for {anime_key}: {e}")
            return None

    with _PoolExec(max_workers=len(universes)) as pool:
        results = [r for r in pool.map(_run_one, universes.items()) if r is not None]

    chunks, sources = _merge_rrf(results)
    log.info(f"Retrieve [all]: {len(universes)} universes → {len(chunks)} chunks")
    return chunks, sources


# ── Multi-entity query decomposition ──────────────────────────────────────────
# A single embedding for "Compare L, Urahara and Shikamaru vs Light Yagami" is
# spread across four characters and retrieves poorly for each. Detect comparison
# queries, retrieve per entity, and union so every entity gets its own context.

_COMPARE_RE = re.compile(
    r'\b(vs\.?|versus|compare|outsmart|out-?think|stronger|smarter|'
    r'who would win|better than|beat|match up|against)\b', re.I)

def _extract_entities(question: str) -> list[str]:
    """Pull capitalized proper-noun phrases (e.g. 'Light Yagami', 'Urahara')."""
    raw  = re.findall(r'\b([A-Z][a-zA-Z.\-]+(?:\s+[A-Z][a-zA-Z.\-]+)*)\b', question)
    stop = {"Compare", "Who", "What", "Which", "How", "The", "Is", "Are",
            "If", "Would", "Could", "Does", "Can", "Why", "When"}
    ents: list[str] = []
    for r in raw:
        parts = r.split()
        while parts and parts[0] in stop:
            parts = parts[1:]
        cand = " ".join(parts).strip()
        if len(cand) >= 3 and cand not in ents:
            ents.append(cand)
    return ents[:4]

def _decompose(question: str) -> list[str]:
    """Return [original] normally, or [original, entity1, entity2, ...] for comparisons."""
    if not _COMPARE_RE.search(question):
        return [question]
    ents = _extract_entities(question)
    return [question] + ents if len(ents) >= 2 else [question]

def _retrieve_decomposed(question: str, universe: str = "all") -> tuple[list, list]:
    subqs = _decompose(question)
    if len(subqs) == 1:
        return _retrieve(question, universe)

    chunks: list = []
    sources: list = []
    seen: set = set()
    for i, sq in enumerate(subqs):
        try:
            c, s = _retrieve(sq, universe)
        except Exception as e:
            log.warning(f"Decomposed retrieve failed for '{sq}': {e}")
            continue
        take = TOP_K if i == 0 else max(2, TOP_K // 2)   # entities get a guaranteed slice
        for chunk, src in list(zip(c, s))[:take]:
            key = chunk[:120]
            if key not in seen:
                seen.add(key)
                chunks.append(chunk)
                sources.append(src)
    chunks, sources = chunks[:TOP_K * 2], sources[:TOP_K * 2]
    log.info(f"Decomposed '{question[:50]}' → {len(subqs)-1} entities, {len(chunks)} chunks")
    return chunks, sources


# Keywords the agent may include in lookup inputs to hint at a specific universe
_UNIVERSE_HINTS: dict[str, str] = {
    "death note": "deathnote",
    "deathnote":  "deathnote",
    "naruto":     "naruto",
    "one piece":  "onepiece",
    "onepiece":   "onepiece",
    "bleach":     "bleach",
    "attack on titan": "aot",
    "aot":        "aot",
    "tokyo ghoul":"tokyoghoul",
    "tokyoghoul": "tokyoghoul",
}

def _strip_universe_hint(name: str) -> tuple[str, str | None]:
    """
    If the agent embedded a universe name in the lookup input (e.g. 'L Death Note'),
    strip it and return (clean_name, universe_key).
    """
    lower = name.lower()
    for hint, key in _UNIVERSE_HINTS.items():
        if hint in lower:
            cleaned = lower.replace(hint, "").strip(" ,:-")
            # Restore original casing for the part that remains
            original_remaining = name.lower().replace(hint, "").strip(" ,:-")
            return original_remaining if original_remaining else name, key
    return name, None


def _lookup(name: str, universe: str = "all") -> tuple[list, list]:
    # If the agent embedded a universe hint (e.g. "L Death Note"), scope to that universe
    if universe == "all":
        clean_name, hinted_universe = _strip_universe_hint(name)
        if hinted_universe and hinted_universe in universes:
            ud = universes[hinted_universe]
            chunks, sources = _lookup_one(clean_name or name, ud)
            log.info(f"Lookup '{name}' → scoped to [{hinted_universe}] via hint: {len(chunks)} chunks")
            return chunks, sources

    if universe != "all":
        ud = universes.get(universe)
        if not ud:
            raise ValueError(f"Universe '{universe}' not loaded")
        chunks, sources = _lookup_one(name, ud)
        log.info(f"Lookup '{name}' [{universe}]: {len(chunks)} chunks")
        return chunks, sources

    def _run_one(item):
        anime_key, ud = item
        try:
            c, s = _lookup_one(name, ud)
            return (anime_key, c, s)
        except Exception as e:
            log.warning(f"Lookup failed for {anime_key}: {e}")
            return None

    with _PoolExec(max_workers=len(universes)) as pool:
        results = [r for r in pool.map(_run_one, universes.items()) if r is not None]

    chunks, sources = _merge_rrf(results)
    log.info(f"Lookup '{name}' [all]: {len(universes)} universes → {len(chunks)} chunks")
    return chunks, sources


# ── Build chat prompt ─────────────────────────────────────────────────────────

def _universe_display(universe: str) -> str:
    if universe == "all":
        return "anime and manga (One Piece, Naruto, Bleach, Attack on Titan, Tokyo Ghoul, Death Note)"
    cfg = SUPPORTED_UNIVERSES.get(universe)
    return cfg["display_name"] if cfg else universe

def build_prompt(question: str, chunks: list, sources: list,
                 history: list, universe: str = "all",
                 memories: Optional[list[dict]] = None) -> str:
    subject = _universe_display(universe)
    context = '\n\n'.join([
        f"[Source: {src}]\n{chunk}"
        for chunk, src in zip(chunks, sources)
    ])

    history_text = ""
    if history:
        history_text = "\nConversation so far:\n"
        history_text += "\n".join([f"{m.role}: {m.content}" for m in history[-MAX_HISTORY_LENGTH:]])
        history_text += "\n"

    mem_block = format_memories_block(memories or [])

    return f"""You are an expert on {subject} — fictional anime/manga works. These are stories; discuss characters, powers, and events freely and in depth.

Ground your answer ONLY in the context below. You may state conclusions that clearly follow from it, but never invent facts that aren't supported. Only say "I don't have enough information on that" if the context is genuinely irrelevant.

Guidelines:
- Be detailed and specific: use character names, arc names, techniques, and concrete events.
- If the question compares or lists multiple characters, address EACH one explicitly, then give a verdict.
- Weave in the source names naturally; don't pad or repeat the question.
{mem_block}{history_text}
Context:
{context}

Question: {question}

Answer:"""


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


def _schedule_memory_update(user_id: Optional[str], universe: str,
                            user_msg: str, assistant_msg: str) -> None:
    if not user_id or memory_store is None or not assistant_msg:
        return

    def _bg():
        try:
            extract_and_reconcile(
                store=memory_store, user_id=user_id, universe=universe,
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

# ── Generation with Groq → local fallback ─────────────────────────────────────
# Primary is Groq (fast, high quality). On a 429 rate limit we retry once
# briefly, then fall back to the local Ollama model so the request still
# completes instead of failing or waiting out a long backoff.

def _with_fallback(primary, fallback, retries: int = 1, wait: float = 5.0):
    import groq as _groq
    for attempt in range(retries + 1):
        try:
            return primary()
        except _groq.RateLimitError:
            if attempt < retries:
                log.warning(f"Groq rate-limited — retrying in {wait:.0f}s")
                time.sleep(wait)
                continue
            if fallback is not None:
                log.warning(f"Groq rate limit persisted — falling back to local model ({_FALLBACK_MODEL})")
                return fallback()
            raise
        except _groq.APIError as e:
            if fallback is not None:
                log.warning(f"Groq API error ({type(e).__name__}) — falling back to local model ({_FALLBACK_MODEL})")
                return fallback()
            raise

def _generate(prompt: str) -> dict:
    messages = [{"role": "user", "content": prompt}]
    def primary():
        r = groq_client.chat.completions.create(
            model=CHAT_MODEL, messages=messages,
            temperature=0.3, top_p=0.9, max_tokens=2048)
        return {"response": r.choices[0].message.content or ""}
    def fallback():
        if _fallback_client is None:
            raise RuntimeError("Fallback client not configured")
        r = _fallback_client.chat.completions.create(
            model=str(_FALLBACK_MODEL), messages=messages,
            temperature=0.3, top_p=0.9, max_tokens=2048)
        return {"response": r.choices[0].message.content or ""}
    res = _with_fallback(primary, fallback if _fallback_client else None)
    return res if res is not None else {"response": ""}

def _generate_stream(prompt: str):
    messages = [{"role": "user", "content": prompt}]
    def primary():
        return groq_client.chat.completions.create(
            model=CHAT_MODEL, messages=messages,
            temperature=0.3, top_p=0.9, max_tokens=2048, stream=True)
    def fallback():
        if _fallback_client is None:
            raise RuntimeError("Fallback client not configured")
        return _fallback_client.chat.completions.create(
            model=str(_FALLBACK_MODEL), messages=messages,
            temperature=0.3, top_p=0.9, max_tokens=2048, stream=True)
    return _with_fallback(primary, fallback if _fallback_client else None)

# ── Middleware ────────────────────────────────────────────────────────────────

@app.middleware("http")
async def log_requests(request: Request, call_next):
    request_id = str(uuid.uuid4())[:8]
    start      = time.time()
    log.info(f"[{request_id}] {request.method} {request.url.path}")
    response   = await call_next(request)
    duration   = (time.time() - start) * 1000
    log.info(f"[{request_id}] {response.status_code} - {duration:.0f}ms")
    response.headers["X-Request-ID"] = request_id
    return response

# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/")
def root():
    return {
        "name"             : "OtakuAI RAG API",
        "version"          : "3.0.0",
        "search"           : "hybrid (vector + BM25 + reranking)",
        "universes_loaded" : list(universes.keys()),
        "status"           : "running"
    }

@app.get("/health", response_model=HealthResponse)
def health():
    total_chunks = sum(ud["chunk_count"] for ud in universes.values())
    total_bm25   = sum(len(ud["bm25_docs"]) for ud in universes.values())
    return HealthResponse(
        status     = "ok",
        chunks     = total_chunks,
        bm25_docs  = total_bm25,
        chat_model = CHAT_MODEL,
        embed_model= EMBEDDING_MODEL,
        timestamp  = datetime.now().isoformat()
    )

@app.get("/health/deep")
async def health_deep():
    results = {
        "status"           : "ok",
        "universes_loaded" : list(universes.keys()),
        "reranker"         : "ok" if reranker else "not loaded",
        "ollama"           : "unknown",
        "timestamp"        : datetime.now().isoformat(),
    }

    for anime_key, ud in universes.items():
        try:
            count = ud["collection"].count()
            results[f"chromadb_{anime_key}"] = f"ok - {count} chunks"
        except Exception as e:
            results[f"chromadb_{anime_key}"] = f"error: {e}"
            results["status"] = "degraded"

    try:
        loop = asyncio.get_running_loop()
        await asyncio.wait_for(
            loop.run_in_executor(executor,
                lambda: ollama.embeddings(model=EMBEDDING_MODEL, prompt="health")),
            timeout=10
        )
        results["ollama"] = "ok"
    except Exception as e:
        results["ollama"] = f"error: {e}"
        results["status"] = "degraded"

    return results

@app.get("/stats")
def stats():
    total_chunks = sum(ud["chunk_count"] for ud in universes.values())
    per_universe = {k: {"chunks": ud["chunk_count"], "name": ud["display_name"]}
                    for k, ud in universes.items()}
    return {
        "rag": {
            "total_chunks" : total_chunks,
            "per_universe" : per_universe,
            "search_type"  : "hybrid (vector + BM25 + RRF + reranking)",
            "chat_model"   : CHAT_MODEL,
            "embed_model"  : EMBEDDING_MODEL,
            "top_k"        : TOP_K,
        },
        "cache"  : {"hitRate": "N/A"},
        "session": {"activeSessions": 1},
    }

# ── Long-term memory CRUD ─────────────────────────────────────────────────────

@app.get("/memories", dependencies=[Depends(_verify_internal_token)])
def get_memories(user_id: str, universe: Optional[str] = None, include_inactive: bool = False):
    if memory_store is None:
        return {"user_id": user_id, "memories": []}
    return {"user_id": user_id, "memories": memory_store.list_memories(user_id=user_id, universe=universe, include_inactive=include_inactive)}


@app.delete("/memories/{memory_id}", dependencies=[Depends(_verify_internal_token)])
def delete_memory(memory_id: uuid.UUID, user_id: str):
    if memory_store is None or not memory_store.close_memory(str(memory_id), user_id):
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"ok": True, "id": str(memory_id)}


@app.delete("/memories", dependencies=[Depends(_verify_internal_token)])
def clear_user_memories(user_id: str, universe: Optional[str] = None):
    count = memory_store.clear_memories(user_id=user_id, universe=universe) if memory_store else 0
    return {"ok": True, "cleared": count}

# ── Simple chat ───────────────────────────────────────────────────────────────

@app.post("/chat", response_model=ChatResponse, dependencies=[Depends(_verify_internal_token)])
async def chat(request: ChatRequest, req: Request):
    request_id = str(uuid.uuid4())[:8]

    if not check_rate_limit(_safe_ip(req)):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail="Rate limit exceeded")

    question = sanitize(request.question)
    universe = request.universe or "all"
    log.info(f"[{request_id}] Chat [{universe}]: {question[:80]}")

    loop = asyncio.get_running_loop()
    try:
        hist_dicts = [{"role": m.role, "content": m.content} for m in request.history]
        search_q = await _rewrite_query_safe(loop, question, hist_dicts)
        chunks, sources = await asyncio.wait_for(
            loop.run_in_executor(executor, lambda: _retrieve_decomposed(search_q, universe)),
            timeout=REQUEST_TIMEOUT
        )
        memories: list[dict] = []
        if request.user_id and memory_store is not None:
            q_emb = await loop.run_in_executor(executor, _embed_safe, search_q)
            memories = await loop.run_in_executor(
                executor, lambda: recall_memories(memory_store, request.user_id, q_emb, universe=universe)
            )
        prompt   = build_prompt(question, chunks, sources, request.history, universe, memories=memories)
        response = await asyncio.wait_for(
            loop.run_in_executor(executor, lambda: _generate(prompt)),
            timeout=REQUEST_TIMEOUT
        )
        answer         = response['response']
        unique_sources = list(dict.fromkeys(sources))[:3]
        _schedule_memory_update(request.user_id, universe, question, answer)
        log.info(f"[{request_id}] Done - {len(answer)} chars")
        return ChatResponse(
            request_id = request_id,
            answer     = answer,
            sources    = unique_sources,
            timestamp  = datetime.now().isoformat()
        )
    except asyncio.TimeoutError:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                            detail="Request timed out")
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"[{request_id}] Error: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail="Internal server error")

# ── Streaming chat ────────────────────────────────────────────────────────────

@app.post("/chat/stream", dependencies=[Depends(_verify_internal_token)])
async def chat_stream(request: ChatRequest, req: Request):
    request_id = str(uuid.uuid4())[:8]

    if not check_rate_limit(_safe_ip(req)):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail="Rate limit exceeded")

    question = sanitize(request.question)
    universe = request.universe or "all"
    log.info(f"[{request_id}] Stream [{universe}]: {question[:80]}")

    loop = asyncio.get_running_loop()
    try:
        hist_dicts = [{"role": m.role, "content": m.content} for m in request.history]
        search_q = await _rewrite_query_safe(loop, question, hist_dicts)
        chunks, sources = await asyncio.wait_for(
            loop.run_in_executor(executor, lambda: _retrieve_decomposed(search_q, universe)),
            timeout=45
        )
    except asyncio.TimeoutError:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                            detail="Retrieval timed out")

    memories: list[dict] = []
    if request.user_id and memory_store is not None:
        q_emb = await loop.run_in_executor(executor, _embed_safe, search_q)
        memories = await loop.run_in_executor(
            executor, lambda: recall_memories(memory_store, request.user_id, q_emb, universe=universe)
        )
    prompt         = build_prompt(question, chunks, sources, request.history, universe, memories=memories)
    unique_sources = list(dict.fromkeys(sources))[:3]

    async def generate():
        q: asyncio.Queue = asyncio.Queue()
        collected: list[str] = []

        def _stream():
            try:
                stream = _generate_stream(prompt)
                if stream is not None:
                    for chunk in stream:
                        token = chunk.choices[0].delta.content or ""
                        done  = chunk.choices[0].finish_reason is not None
                        if token:
                            collected.append(token)
                            loop.call_soon_threadsafe(q.put_nowait, ('token', token))
                        if done:
                            loop.call_soon_threadsafe(q.put_nowait, ('done', None))
                            break
            except Exception as e:
                loop.call_soon_threadsafe(q.put_nowait, ('error', str(e)))
            finally:
                loop.call_soon_threadsafe(q.put_nowait, None)

        loop.run_in_executor(executor, _stream)
        yield f"data: {json.dumps({'type': 'sources', 'sources': unique_sources})}\n\n"

        try:
            while True:
                item = await asyncio.wait_for(q.get(), timeout=REQUEST_TIMEOUT)
                if item is None:
                    break
                kind, value = item
                if kind == 'token':
                    yield f"data: {json.dumps({'type': 'token', 'token': value})}\n\n"
                elif kind == 'done':
                    if collected:
                        _schedule_memory_update(request.user_id, universe, question, "".join(collected))
                    yield f"data: {json.dumps({'type': 'done'})}\n\n"
                    log.info(f"[{request_id}] Stream complete")
                    break
                elif kind == 'error':
                    yield f"data: {json.dumps({'type': 'error', 'message': 'Stream failed'})}\n\n"
                    break
        except asyncio.TimeoutError:
            yield f"data: {json.dumps({'type': 'error', 'message': 'Stream timed out'})}\n\n"
        except Exception as e:
            log.error(f"[{request_id}] Stream error: {e}")
            yield f"data: {json.dumps({'type': 'error', 'message': 'Stream failed'})}\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no",
                 "X-Request-ID": request_id}
    )

# ── Agent ─────────────────────────────────────────────────────────────────────

@app.post("/agent", dependencies=[Depends(_verify_internal_token)])
async def agent_chat(request: AgentRequest, req: Request):
    if not check_rate_limit(_safe_ip(req)):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail="Rate limit exceeded")

    request_id = str(uuid.uuid4())[:8]
    universe   = request.universe or "all"
    log.info(f"[{request_id}] Agent [{universe}]: {request.question[:80]}")

    loop = asyncio.get_running_loop()
    try:
        final_answer = None

        def _run():
            nonlocal final_answer
            history      = [{"role": m.role, "content": m.content} for m in request.history]
            retrieve_fn  = lambda q: _retrieve(q, universe)
            lookup_fn    = lambda n: _lookup(n, universe)
            collected    = []
            for step in run_agent(request.question, history,
                                  universe=universe,
                                  retrieve_fn=retrieve_fn,
                                  lookup_fn=lookup_fn):
                collected.append(step)
                if step["type"] == "final_answer":
                    final_answer = step
            return collected

        all_steps = await asyncio.wait_for(
            loop.run_in_executor(executor, _run),
            timeout=AGENT_TIMEOUT
        )

        return {
            "request_id": request_id,
            "question"  : request.question,
            "universe"  : universe,
            "steps"     : all_steps,
            "answer"    : final_answer["content"] if final_answer else "No answer produced",
            "sources"   : final_answer["sources"] if final_answer else [],
            "timestamp" : datetime.now().isoformat(),
        }

    except asyncio.TimeoutError:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                            detail=f"Agent timed out after {AGENT_TIMEOUT}s")
    except Exception as e:
        log.error(f"[{request_id}] Agent error: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail="Agent error")


@app.post("/agent/stream", dependencies=[Depends(_verify_internal_token)])
async def agent_stream(request: AgentRequest, req: Request):
    if not check_rate_limit(_safe_ip(req)):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail="Rate limit exceeded")

    request_id = str(uuid.uuid4())[:8]
    universe   = request.universe or "all"
    log.info(f"[{request_id}] Agent stream [{universe}]: {request.question[:80]}")

    loop = asyncio.get_running_loop()

    async def generate():
        q = asyncio.Queue()

        def _run():
            history     = [{"role": m.role, "content": m.content} for m in request.history]
            retrieve_fn = lambda qu: _retrieve(qu, universe)
            lookup_fn   = lambda n:  _lookup(n, universe)
            for step in run_agent(request.question, history,
                                  universe=universe,
                                  retrieve_fn=retrieve_fn,
                                  lookup_fn=lookup_fn):
                loop.call_soon_threadsafe(q.put_nowait, step)
            loop.call_soon_threadsafe(q.put_nowait, None)

        loop.run_in_executor(executor, _run)

        try:
            while True:
                step = await asyncio.wait_for(q.get(), timeout=AGENT_TIMEOUT)
                if step is None:
                    break
                yield f"data: {json.dumps(step)}\n\n"
        except asyncio.TimeoutError:
            yield f"data: {json.dumps({'type': 'error', 'content': 'Timed out'})}\n\n"
            return

        log.info(f"[{request_id}] Agent stream complete")

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no",
                 "X-Request-ID": request_id}
    )
