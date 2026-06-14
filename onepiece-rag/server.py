import json
import re
import logging
import uuid
import asyncio
import time
from dotenv import load_dotenv
load_dotenv()
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from typing import List

import ollama
import chromadb
from groq import Groq
from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, validator

from config import (
    EMBEDDING_MODEL, CHAT_MODEL, GROQ_API_KEY,
    CHROMA_DIR, COLLECTION_NAME, TOP_K
)

groq_client = Groq(api_key=GROQ_API_KEY)
from tools import init_tools
from agent import run_agent

# ─── Constants ─────────────────────────────────────────────────────────────

DATA_FILE           = "onepiece_data.json"
MAX_QUESTION_LENGTH = 500
MIN_QUESTION_LENGTH = 2
MAX_HISTORY_LENGTH  = 10
REQUEST_TIMEOUT     = 120
AGENT_TIMEOUT       = 600  # agent makes multiple LLM + retrieval calls
RATE_LIMIT_REQUESTS = 10
RATE_LIMIT_WINDOW   = 60
MAX_WORKERS         = 2

# ─── Logger ────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)-8s | %(name)s | %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
log = logging.getLogger("rag-server")

# ─── Global state ──────────────────────────────────────────────────────────

collection   = None
bm25_index   = None
bm25_docs    = []
bm25_ids     = []
bm25_sources = []
reranker     = None
executor     = ThreadPoolExecutor(max_workers=MAX_WORKERS)
rate_limiter = defaultdict(list)

# ─── BM25 tokenizer ────────────────────────────────────────────────────────

def tokenize(text: str):
    return re.findall(r'\w+', text.lower())

# ─── Lifespan ──────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    global collection, bm25_index, bm25_docs, bm25_ids, bm25_sources, reranker

    log.info("=" * 55)
    log.info("One Piece RAG API - Starting")
    log.info(f"Chat model  : {CHAT_MODEL}")
    log.info(f"Embed model : {EMBEDDING_MODEL}")
    log.info(f"Data file   : {DATA_FILE}")
    log.info(f"ChromaDB    : {CHROMA_DIR}")
    log.info(f"Top K       : {TOP_K}")
    log.info("=" * 55)

    # ── Load ChromaDB ───────────────────────────────────────────────────────
    try:
        client     = chromadb.PersistentClient(path=CHROMA_DIR)
        collection = client.get_collection(name=COLLECTION_NAME)
        count      = collection.count()
        if count == 0:
            raise Exception("Collection is empty!")
        log.info(f"ChromaDB loaded: {count} chunks")
    except Exception as e:
        log.error(f"ChromaDB startup failed: {e}")
        raise

    # ── Load BM25 from single source of truth ───────────────────────────────
    try:
        log.info(f"Loading BM25 from {DATA_FILE}...")
        with open(DATA_FILE, 'r', encoding='utf-8') as f:
            all_chunks = json.load(f)

        bm25_docs    = [c['text']   for c in all_chunks]
        bm25_ids     = [c['id']     for c in all_chunks]
        bm25_sources = [c['source'] for c in all_chunks]

        log.info(f"Tokenizing {len(bm25_docs)} documents...")
        corpus     = [tokenize(doc) for doc in bm25_docs]
        bm25_index = BM25Okapi(corpus)
        log.info(f"BM25 index built: {len(bm25_docs)} documents")
    except Exception as e:
        log.error(f"BM25 startup failed: {e}")
        raise

    # ── Verify Ollama ───────────────────────────────────────────────────────
    try:
        ollama.embeddings(model=EMBEDDING_MODEL, prompt="startup check")
        log.info(f"Ollama ready: {EMBEDDING_MODEL}")
    except Exception as e:
        log.error(f"Ollama not running: {e}")
        raise

    # ── Load reranker ───────────────────────────────────────────────────────
    try:
        log.info("Loading reranker model...")
        reranker = CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2')
        log.info("Reranker loaded")
    except Exception as e:
        log.error(f"Reranker failed to load: {e}")
        raise

    # ── Init agent tools ────────────────────────────────────────────────────
    init_tools(_retrieve, _lookup)
    log.info("Agent tools initialized")

    log.info("Server ready")

    yield

    log.info("Shutting down...")
    executor.shutdown(wait=False)
    log.info("Shutdown complete")

# ─── App ───────────────────────────────────────────────────────────────────

app = FastAPI(
    title    = "One Piece RAG API",
    version  = "2.0.0",
    lifespan = lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins     = ["*"],
    allow_credentials = True,
    allow_methods     = ["*"],
    allow_headers     = ["*"],
)

# ─── Rate limiter ──────────────────────────────────────────────────────────

def check_rate_limit(ip: str) -> bool:
    now              = time.time()
    rate_limiter[ip] = [t for t in rate_limiter[ip]
                        if now - t < RATE_LIMIT_WINDOW]
    if len(rate_limiter[ip]) >= RATE_LIMIT_REQUESTS:
        return False
    rate_limiter[ip].append(now)
    return True

# ─── Input sanitization ────────────────────────────────────────────────────

def sanitize(text: str) -> str:
    dangerous = [
        "ignore previous instructions",
        "ignore all instructions",
        "forget everything",
        "act as",
        "jailbreak",
    ]
    lower = text.lower()
    for phrase in dangerous:
        if phrase in lower:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid input detected"
            )
    return text.strip()

# ─── Models ────────────────────────────────────────────────────────────────

class Message(BaseModel):
    role   : str = Field(..., pattern="^(user|assistant)$")
    content: str = Field(..., min_length=1, max_length=2000)

class ChatRequest(BaseModel):
    question: str = Field(
        ...,
        min_length=MIN_QUESTION_LENGTH,
        max_length=MAX_QUESTION_LENGTH
    )
    history: List[Message] = Field(default=[])

    @validator('history')
    def limit_history(cls, v):
        return v[-MAX_HISTORY_LENGTH:] if len(v) > MAX_HISTORY_LENGTH else v

    @validator('question')
    def question_not_empty(cls, v):
        if not v.strip():
            raise ValueError("Question cannot be empty")
        return v.strip()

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

# ─── Hybrid retrieval + Reranking ──────────────────────────────────────────

def _retrieve(question: str):
    candidates = TOP_K * 3

    # ── Vector search ───────────────────────────────────────────────────────
    response = ollama.embeddings(
        model=EMBEDDING_MODEL,
        prompt=question
    )
    vector_results = collection.query(
        query_embeddings=[response['embedding']],
        n_results=candidates,
        include=['documents', 'metadatas', 'distances']
    )
    vector_docs    = vector_results['documents'][0]
    vector_sources = [m['source'] for m in vector_results['metadatas'][0]]
    vector_ids     = vector_results['ids'][0]

    # ── BM25 search ─────────────────────────────────────────────────────────
    tokenized   = tokenize(question)
    bm25_scores = bm25_index.get_scores(tokenized)

    top_bm25 = sorted(
        range(len(bm25_scores)),
        key=lambda i: bm25_scores[i],
        reverse=True
    )[:candidates]

    bm25_top_docs    = [bm25_docs[i]        for i in top_bm25]
    bm25_top_sources = [bm25_sources[i]     for i in top_bm25]
    bm25_top_ids     = [str(bm25_ids[i])    for i in top_bm25]

    # ── Reciprocal Rank Fusion ──────────────────────────────────────────────
    rrf_scores = {}

    for rank, doc_id in enumerate(vector_ids):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0) + 1 / (rank + 60)

    for rank, doc_id in enumerate(bm25_top_ids):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0) + 1 / (rank + 60)

    sorted_ids = sorted(
        rrf_scores, key=rrf_scores.get, reverse=True
    )[:TOP_K]

    # ── Build lookup ────────────────────────────────────────────────────────
    id_to_doc    = {}
    id_to_source = {}

    for i, doc_id in enumerate(vector_ids):
        id_to_doc[doc_id]    = vector_docs[i]
        id_to_source[doc_id] = vector_sources[i]

    for i, doc_id in enumerate(bm25_top_ids):
        if doc_id not in id_to_doc:
            id_to_doc[doc_id]    = bm25_top_docs[i]
            id_to_source[doc_id] = bm25_top_sources[i]

    final_chunks  = [id_to_doc[i]    for i in sorted_ids if i in id_to_doc]
    final_sources = [id_to_source[i] for i in sorted_ids if i in id_to_source]

    # ── Rerank ──────────────────────────────────────────────────────────────
    if reranker and final_chunks:
        pairs  = [[question, chunk] for chunk in final_chunks]
        scores = reranker.predict(pairs)

        ranked = sorted(
            zip(scores, final_chunks, final_sources),
            key=lambda x: x[0],
            reverse=True
        )[:TOP_K]

        final_chunks  = [r[1] for r in ranked]
        final_sources = [r[2] for r in ranked]

        log.info(
            f"Hybrid: {len(vector_docs)} vector + "
            f"{len(bm25_top_docs)} BM25 → reranked → {len(final_chunks)} final"
        )
    else:
        log.info(
            f"Hybrid: {len(vector_docs)} vector + "
            f"{len(bm25_top_docs)} BM25 → {len(final_chunks)} final"
        )

    return final_chunks, final_sources


def _lookup(name: str):
    """
    Two-query retrieval for named entities.
    Runs a bare-name search and an enriched search, merges all candidates,
    then reranks once — better coverage at minimal extra latency.
    """
    candidates = TOP_K * 3
    query_enriched = f"{name} history background role significance abilities"

    id_to_doc    = {}
    id_to_source = {}
    rrf_scores   = {}

    for q_rank_offset, query in enumerate([name, query_enriched]):
        # ── Vector search ───────────────────────────────────────────────────
        emb = ollama.embeddings(model=EMBEDDING_MODEL, prompt=query)['embedding']
        vr  = collection.query(
            query_embeddings=[emb],
            n_results=candidates,
            include=['documents', 'metadatas', 'distances']
        )
        for rank, (doc_id, doc, meta) in enumerate(
            zip(vr['ids'][0], vr['documents'][0], vr['metadatas'][0])
        ):
            id_to_doc[doc_id]    = doc
            id_to_source[doc_id] = meta['source']
            rrf_scores[doc_id]   = rrf_scores.get(doc_id, 0) + 1 / (rank + 60)

        # ── BM25 search ─────────────────────────────────────────────────────
        bm25_sc  = bm25_index.get_scores(tokenize(query))
        top_bm25 = sorted(range(len(bm25_sc)), key=lambda i: bm25_sc[i], reverse=True)[:candidates]
        for rank, i in enumerate(top_bm25):
            doc_id = str(bm25_ids[i])
            if doc_id not in id_to_doc:
                id_to_doc[doc_id]    = bm25_docs[i]
                id_to_source[doc_id] = bm25_sources[i]
            rrf_scores[doc_id] = rrf_scores.get(doc_id, 0) + 1 / (rank + 60)

    # ── Single rerank pass over merged candidates ───────────────────────────
    sorted_ids    = sorted(rrf_scores, key=rrf_scores.get, reverse=True)[:TOP_K * 2]
    final_chunks  = [id_to_doc[i]    for i in sorted_ids if i in id_to_doc]
    final_sources = [id_to_source[i] for i in sorted_ids if i in id_to_source]

    if reranker and final_chunks:
        pairs  = [[name, chunk] for chunk in final_chunks]
        scores = reranker.predict(pairs)
        ranked = sorted(
            zip(scores, final_chunks, final_sources),
            key=lambda x: x[0], reverse=True
        )[:TOP_K]
        final_chunks  = [r[1] for r in ranked]
        final_sources = [r[2] for r in ranked]

    log.info(f"Lookup '{name}': 2 queries → {len(final_chunks)} reranked chunks")
    return final_chunks, final_sources


# ─── Build prompt ──────────────────────────────────────────────────────────

def build_prompt(question, chunks, sources, history):
    context = '\n\n'.join([
        f"[Source: {source}]\n{chunk}"
        for chunk, source in zip(chunks, sources)
    ])

    history_text = ""
    if history:
        history_text = "\nConversation so far:\n"
        history_text += "\n".join([
            f"{m.role}: {m.content}"
            for m in history[-3:]
        ])
        history_text += "\n"

    return f"""You are an expert on the One Piece manga and anime series.
Answer questions based ONLY on the context provided below.
If the answer is not explicitly stated but can be clearly inferred from the context, provide the inferred answer and explain your reasoning.
Only say "I don't have enough information" if the context contains absolutely no relevant information.
Be detailed and accurate. Use character names, arc names, and specific details.
{history_text}
Context:
{context}

Question: {question}

Answer:"""

# ─── Blocking generators ───────────────────────────────────────────────────

def _generate(prompt: str):
    response = groq_client.chat.completions.create(
        model=CHAT_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
        top_p=0.9,
        max_tokens=2048,
    )
    return {"response": response.choices[0].message.content}

def _generate_stream(prompt: str):
    return groq_client.chat.completions.create(
        model=CHAT_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
        top_p=0.9,
        max_tokens=2048,
        stream=True,
    )

# ─── Middleware ────────────────────────────────────────────────────────────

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

# ─── Routes ────────────────────────────────────────────────────────────────

@app.get("/")
def root():
    return {
        "name"   : "One Piece RAG API",
        "version": "2.0.0",
        "search" : "hybrid (vector + BM25 + reranking)",
        "status" : "running"
    }

@app.get("/health", response_model=HealthResponse)
def health():
    return HealthResponse(
        status     = "ok",
        chunks     = collection.count(),
        bm25_docs  = len(bm25_docs),
        chat_model = CHAT_MODEL,
        embed_model= EMBEDDING_MODEL,
        timestamp  = datetime.now().isoformat()
    )

@app.get("/health/deep")
async def health_deep():
    results = {
        "status"    : "ok",
        "chromadb"  : "unknown",
        "bm25"      : "unknown",
        "reranker"  : "unknown",
        "ollama"    : "unknown",
        "timestamp" : datetime.now().isoformat()
    }

    try:
        count               = collection.count()
        results["chromadb"] = f"ok - {count} chunks"
    except Exception as e:
        results["chromadb"] = f"error: {e}"
        results["status"]   = "degraded"

    results["bm25"]     = f"ok - {len(bm25_docs)} documents"
    results["reranker"] = "ok" if reranker else "not loaded"

    try:
        loop = asyncio.get_event_loop()
        await asyncio.wait_for(
            loop.run_in_executor(
                executor,
                lambda: ollama.embeddings(
                    model=EMBEDDING_MODEL, prompt="health"
                )
            ),
            timeout=10
        )
        results["ollama"] = "ok"
    except Exception as e:
        results["ollama"] = f"error: {e}"
        results["status"] = "degraded"

    return results

@app.get("/stats")
def stats():
    return {
        "total_chunks": collection.count(),
        "bm25_docs"   : len(bm25_docs),
        "search_type" : "hybrid (vector + BM25 + RRF + reranking)",
        "reranker"    : "cross-encoder/ms-marco-MiniLM-L-6-v2",
        "chat_model"  : CHAT_MODEL,
        "embed_model" : EMBEDDING_MODEL,
        "top_k"       : TOP_K,
        "collection"  : COLLECTION_NAME,
        "timestamp"   : datetime.now().isoformat()
    }

# ─── Simple chat ───────────────────────────────────────────────────────────

@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest, req: Request):
    request_id = str(uuid.uuid4())[:8]

    if not check_rate_limit(req.client.host):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded"
        )

    question = sanitize(request.question)
    log.info(f"[{request_id}] Chat: {question[:80]}")

    loop = asyncio.get_event_loop()

    try:
        chunks, sources = await asyncio.wait_for(
            loop.run_in_executor(executor, lambda: _retrieve(question)),
            timeout=REQUEST_TIMEOUT
        )

        prompt   = build_prompt(question, chunks, sources, request.history)
        response = await asyncio.wait_for(
            loop.run_in_executor(executor, lambda: _generate(prompt)),
            timeout=REQUEST_TIMEOUT
        )

        answer         = response['response']
        unique_sources = list(dict.fromkeys(sources))[:3]

        log.info(f"[{request_id}] Done - {len(answer)} chars")

        return ChatResponse(
            request_id = request_id,
            answer     = answer,
            sources    = unique_sources,
            timestamp  = datetime.now().isoformat()
        )

    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Request timed out"
        )
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"[{request_id}] Error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error"
        )

# ─── Streaming chat ────────────────────────────────────────────────────────

@app.post("/chat/stream")
async def chat_stream(request: ChatRequest, req: Request):
    request_id = str(uuid.uuid4())[:8]

    if not check_rate_limit(req.client.host):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded"
        )

    question = sanitize(request.question)
    log.info(f"[{request_id}] Stream: {question[:80]}")

    loop = asyncio.get_event_loop()

    try:
        chunks, sources = await asyncio.wait_for(
            loop.run_in_executor(executor, lambda: _retrieve(question)),
            timeout=30
        )
    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Retrieval timed out"
        )

    prompt         = build_prompt(question, chunks, sources, request.history)
    unique_sources = list(dict.fromkeys(sources))[:3]

    async def generate():
        try:
            yield f"data: {json.dumps({'type': 'sources', 'sources': unique_sources})}\n\n"

            stream = await loop.run_in_executor(
                executor,
                lambda: _generate_stream(prompt)
            )

            for chunk in stream:
                token = chunk.choices[0].delta.content or ""
                done  = chunk.choices[0].finish_reason is not None

                if token:
                    yield f"data: {json.dumps({'type': 'token', 'token': token})}\n\n"

                if done:
                    yield f"data: {json.dumps({'type': 'done'})}\n\n"
                    log.info(f"[{request_id}] Stream complete")
                    break

        except Exception as e:
            log.error(f"[{request_id}] Stream error: {e}")
            yield f"data: {json.dumps({'type': 'error', 'message': 'Stream failed'})}\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control"    : "no-cache",
            "X-Accel-Buffering": "no",
            "X-Request-ID"     : request_id
        }
    )

# ─── Agent ─────────────────────────────────────────────────────────────────

class AgentRequest(BaseModel):
    question: str = Field(..., min_length=MIN_QUESTION_LENGTH, max_length=MAX_QUESTION_LENGTH)
    history: List[Message] = Field(default=[])

    @validator('history')
    def limit_history(cls, v):
        return v[-MAX_HISTORY_LENGTH:] if len(v) > MAX_HISTORY_LENGTH else v

    @validator('question')
    def question_not_empty(cls, v):
        if not v.strip():
            raise ValueError("Question cannot be empty")
        return sanitize(v.strip())


@app.post("/agent")
async def agent_chat(request: AgentRequest, req: Request):
    """Run the ReAct agent and return all steps + final answer."""
    if not check_rate_limit(req.client.host):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded")

    request_id = str(uuid.uuid4())[:8]
    log.info(f"[{request_id}] Agent: {request.question[:80]}")

    loop = asyncio.get_event_loop()

    try:
        steps        = []
        final_answer = None

        def _run():
            nonlocal final_answer
            collected = []
            history = [{"role": m.role, "content": m.content} for m in request.history]
            for step in run_agent(request.question, history):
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
            "steps"     : all_steps,
            "answer"    : final_answer["content"] if final_answer else "No answer produced",
            "sources"   : final_answer["sources"] if final_answer else [],
            "timestamp" : datetime.now().isoformat(),
        }

    except asyncio.TimeoutError:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=f"Agent timed out after {AGENT_TIMEOUT}s")
    except Exception as e:
        log.error(f"[{request_id}] Agent error: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Agent error")


@app.post("/agent/stream")
async def agent_stream(request: AgentRequest, req: Request):
    """Stream agent reasoning steps live as SSE."""
    if not check_rate_limit(req.client.host):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded")

    request_id = str(uuid.uuid4())[:8]
    log.info(f"[{request_id}] Agent stream: {request.question[:80]}")

    loop = asyncio.get_event_loop()

    async def generate():
        import queue
        q = queue.Queue()

        def _run():
            history = [{"role": m.role, "content": m.content} for m in request.history]
            for step in run_agent(request.question, history):
                q.put(step)
            q.put(None)  # sentinel

        loop.run_in_executor(executor, _run)

        while True:
            try:
                step = await asyncio.wait_for(
                    loop.run_in_executor(executor, q.get),
                    timeout=AGENT_TIMEOUT
                )
            except asyncio.TimeoutError:
                yield f"data: {json.dumps({'type': 'error', 'content': 'Timed out'})}\n\n"
                return

            if step is None:
                break

            yield f"data: {json.dumps(step)}\n\n"

        log.info(f"[{request_id}] Agent stream complete")

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control"    : "no-cache",
            "X-Accel-Buffering": "no",
            "X-Request-ID"     : request_id,
        }
    )


# ─── Debug ─────────────────────────────────────────────────────────────────

@app.post("/debug/retrieve")
async def debug_retrieve(request: ChatRequest):
    loop = asyncio.get_event_loop()
    chunks, sources = await loop.run_in_executor(
        executor, lambda: _retrieve(request.question)
    )
    return {
        "question": request.question,
        "chunks"  : chunks,
        "sources" : sources
    }