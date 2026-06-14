# One Piece AI — Architecture

## System Overview

```
┌─────────────────────────────────────────────────────┐
│                  Android APK                         │
│           (Ionic Angular — your phone)               │
└─────────────────┬───────────────────────────────────┘
                  │ HTTPS
                  ▼
┌─────────────────────────────────────────────────────┐
│            Cloudflare Tunnel                         │
│     nylon-caps-network-ericsson.trycloudflare.com    │
│   (free, no browser warning, exposes localhost)      │
└─────────────────┬───────────────────────────────────┘
                  │ HTTP localhost:3000
                  ▼
┌─────────────────────────────────────────────────────┐
│           Express BFF  (onepiece-api)                │
│                                                      │
│  • Session management (per-device conversation)      │
│  • Question validation / rate limiting               │
│  • Pipes requests to FastAPI                         │
│  • Captures final_answer → saves to session history  │
└─────────────────┬───────────────────────────────────┘
                  │ HTTP localhost:8000
                  ▼
┌─────────────────────────────────────────────────────┐
│           FastAPI  (onepiece-rag)                    │
│                                                      │
│  POST /chat  ──────► RAG pipeline                    │
│  POST /agent/stream ► ReAct agent loop               │
└──────┬──────────────────────┬───────────────────────┘
       │                      │
       ▼                      ▼
  Retrieval               ReAct Agent
  pipeline                loop (agent.py)
       │                      │
       ▼                      ▼
  ┌─────────┐          ┌─────────────┐
  │ ChromaDB│          │  Groq API   │
  │(vectors)│◄──┐      │llama-3.3-70b│
  └─────────┘   │      └─────────────┘
  ┌─────────┐   │
  │  BM25   │   │  tools
  │ (text)  │   └──────────────────────
  └─────────┘   lookup(name)     search_wiki(query)
  ┌─────────┐   2-query RRF      single BM25+vector
  │ Reranker│   merge + rerank
  │(cross-  │
  │encoder) │
  └─────────┘
       ▲
  ┌─────────┐
  │  Ollama │  (local — only used for embeddings)
  │nomic-   │
  │embed    │
  └─────────┘
```

---

## Components

### onepiece-app (Ionic Angular)
- Single page chat UI with two modes: **Chat** and **Agent** (⚡)
- **Chat mode:** simple Q&A with RAG, streams the answer token by token
- **Agent mode:** shows live reasoning steps — thought (purple), action (yellow), observation (green), then final answer
- Built as Android APK via Capacitor
- Prod API URL hardcoded in `environment.prod.ts` — rebuild APK when Cloudflare URL changes

### onepiece-api (Express)
- BFF (Backend For Frontend) — the app never talks to FastAPI directly
- Manages per-device sessions (conversation history across messages)
- Validates questions, enforces rate limits, queues concurrent requests
- Two agent endpoints: `POST /chat/agent` (full) and `POST /chat/agent/stream` (SSE)
- Parses SSE stream to capture `final_answer` and save it to session history

### onepiece-rag (FastAPI)
- Core backend: RAG retrieval + ReAct agent + LLM calls
- Hybrid retrieval: BM25 (keyword) + ChromaDB (semantic vector) → RRF merge → CrossEncoder reranker
- Embedding model: `nomic-embed-text` via Ollama (local, fast)
- LLM: `llama-3.3-70b-versatile` via Groq API (remote, free tier, ~300-500 tok/s)
- Two tools exposed to agent: `lookup(name)` and `search_wiki(query)`

---

## Retrieval Pipeline

```
Question
   │
   ├─► Ollama embed ──► ChromaDB vector search ──► top-N chunks
   │
   └─► BM25 tokenize ──► BM25 keyword search ──► top-N chunks
                │
                ▼
           RRF merge (Reciprocal Rank Fusion)
                │
                ▼
         CrossEncoder reranker
                │
                ▼
           top-K final chunks → sent to LLM
```

**Why hybrid?** Vector search finds semantically similar text but misses exact names. BM25 catches exact keyword matches but misses paraphrasing. RRF combines both without needing to tune weights.

---

## ReAct Agent Loop

```
Question + conversation history
         │
         ▼
    Build prompt (SYSTEM_PROMPT + history + steps so far)
         │
         ▼
    Groq LLM (stop sequence: "OBSERVATION:")
         │
         ▼
    Parse output
    ┌────────────────────────────────────┐
    │ THOUGHT: reasoning                 │
    │ ACTION: lookup / search_wiki       │
    │ INPUT: query string                │
    └────────────────────────────────────┘
         │
         ├─ tool call → get OBSERVATION → append → loop
         │
         └─ FINAL_ANSWER → stream to client
```

**Guards:**
- `_max_searches()` — scales searches by question complexity (1 simple, 2 comparison, 3 ranking)
- Repetition detector — injects redirect if same tool+input called twice
- Synthesis fallback — if MAX_STEPS reached, forces a plain synthesis prompt for a clean answer
- Search cap — breaks to synthesis immediately after search limit hit (no extra LLM steps wasted)

---

## Tool Design

| Tool | When used | How it works |
|---|---|---|
| `lookup(name)` | Any specific named entity (character, ship, fruit, location…) | Runs 2 queries: bare name + enriched query. Merges both BM25+vector results via RRF. Single reranker pass. |
| `search_wiki(query)` | General concepts, rankings, events, multi-subject questions | Single BM25+vector search + reranker. |

**Why only 2 tools?** One Piece has hundreds of entity types (characters, ships, fruits, swords, races, techniques, locations, organizations…). Category-specific tools don't scale. Two generic tools cover everything.

---

## Conversation Memory

```
Session store (Express in-memory)
   └── sessionId → [ {role, content}, ... ]

Per request:
   Express reads last 3 Q&A pairs from session
      → sends as history[] in AgentRequest to FastAPI
         → FastAPI passes to run_agent()
            → build_agent_prompt() prepends as PREVIOUS CONVERSATION block
```

History is truncated to last 3 turns and answers are capped at 200 chars to keep the prompt short.

---

## Key Design Decisions

| Decision | Why |
|---|---|
| Groq instead of local LLM | 100x faster (300+ tok/s vs 3-5), free tier, no GPU needed, better instruction following |
| Ollama stays for embeddings | Groq doesn't offer embedding models; nomic-embed-text is fast and local |
| BM25 + vector + reranker | Each catches what the others miss — hybrid is more reliable than any single method |
| 2-query lookup | Named entity retrieval is better when you also search with an enriched context query |
| Express BFF | Keeps session logic out of FastAPI; isolates the mobile app from backend changes |
| Cloudflare Tunnel | Free, no browser warning, more stable than Ngrok free tier |
| Private GitHub repo | Code is on GitHub for backup/portability; secrets in .env, large data files gitignored |

---

## Local Infrastructure

| Service | Port | Notes |
|---|---|---|
| FastAPI | 8000 | Must be running for any request |
| Express | 3000 | Exposed via Cloudflare Tunnel |
| Ollama | 11434 | Must be running for embeddings |
| ChromaDB | — | File-based, no server needed |
| Cloudflare Tunnel | — | Exposes :3000 to internet |

**Start everything:** `L:\LLM\start-all.ps1`  
**Rebuild APK:** `L:\LLM\build-apk.ps1`
