# OtakuAI — Architecture

## System Overview

```
┌─────────────────────────────────────────────────────┐
│                  Android APK                         │
│         (Ionic Angular + Capacitor)                  │
│                                                      │
│  Universe selector tabs:                             │
│  🌐 All  🏴‍☠️ One Piece  🍥 Naruto  ⚔️ Bleach         │
│  👹 AOT  👁️ Tokyo Ghoul  📓 Death Note               │
└─────────────────┬───────────────────────────────────┘
                  │ HTTPS
                  ▼
┌─────────────────────────────────────────────────────┐
│            ngrok tunnel (fixed domain)               │
│     precisely-nearby-foal.ngrok-free.app             │
└─────────────────┬───────────────────────────────────┘
                  │ HTTP localhost:3000
                  ▼
┌─────────────────────────────────────────────────────┐
│           Express BFF  (onepiece-api)                │
│                                                      │
│  • Session management (per-device conversation)      │
│  • Question validation / rate limiting               │
│  • Forwards universe field to FastAPI                │
│  • Captures final_answer → saves to session history  │
└─────────────────┬───────────────────────────────────┘
                  │ HTTP localhost:8000
                  ▼
┌─────────────────────────────────────────────────────┐
│           FastAPI  (onepiece-rag)                    │
│                                                      │
│  POST /chat/stream    ──► RAG pipeline               │
│  POST /chat/agent/stream ► ReAct agent loop          │
└──────┬──────────────────────┬───────────────────────┘
       │                      │
       ▼                      ▼
  Retrieval               ReAct Agent
  pipeline                loop (agent.py)
       │                      │
       ▼                      ▼
  ┌──────────────┐      ┌─────────────┐
  │ ChromaDB ×6  │      │  Groq API   │
  │ (per-universe│◄──┐  │llama-3.3-70b│
  │  collections)│   │  └─────────────┘
  └──────────────┘   │
  ┌──────────────┐   │  tools
  │  BM25 ×6     │   └──────────────────────
  │ (per-universe│   lookup(name)  search_wiki(query)
  │  indexes)    │   2-query RRF   single BM25+vector
  └──────────────┘   merge + rerank
  ┌──────────────┐
  │   Reranker   │
  │ (cross-      │
  │  encoder)    │
  └──────────────┘
       ▲
  ┌──────────────┐
  │    Ollama    │  (local — embeddings only)
  │  nomic-embed │
  └──────────────┘
```

---

## Components

### onepiece-app (Ionic Angular)
- Single page chat UI with two modes: **Chat** and **Agent** (⚡)
- **Chat mode:** simple Q&A with RAG, streams the answer token by token
- **Agent mode:** shows live reasoning steps — thought (purple), action (blue), observation (cyan), then final answer
- Universe selector: 7 tabs (All + 6 anime); scopes retrieval to a single collection or all 6
- Built as Android APK via Capacitor
- Prod API URL fixed in `environment.prod.ts` — ngrok fixed domain never changes so no APK rebuild needed on restart

### onepiece-api (Express)
- BFF (Backend For Frontend) — the app never talks to FastAPI directly
- Manages per-device sessions (conversation history across messages)
- Validates questions, enforces rate limits, queues concurrent requests
- Extracts `universe` from request body and forwards it to FastAPI on all routes
- Parses SSE stream to capture `final_answer` and save it to session history

### onepiece-rag (FastAPI)
- Core backend: RAG retrieval + ReAct agent + LLM calls
- Loads one ChromaDB collection + BM25 index per universe at startup (6 total)
- Per-universe hybrid retrieval: BM25 (keyword) + ChromaDB (semantic) → RRF merge → CrossEncoder reranker
- Cross-universe mode (`universe=all`): retrieves from all 6 collections, merges via RRF
- Embedding model: `nomic-embed-text` via Ollama (local)
- LLM: `llama-3.3-70b-versatile` via Groq API (free tier, ~300–500 tok/s)

---

## Knowledge Base

| Universe | Chunks | Chunk size | Wiki |
|---|---|---|---|
| One Piece | 67,328 | 400 words | onepiece.fandom.com |
| Naruto | 26,477 | 400 words | naruto.fandom.com |
| Bleach | 23,119 | 400 words | bleach.fandom.com |
| Attack on Titan | 12,134 | 400 words | attackontitan.fandom.com |
| Tokyo Ghoul | 6,537 | 400 words | tokyoghoul.fandom.com |
| Death Note | 4,455 | 200 words* | deathnote.fandom.com |
| **Total** | **140,050** | | |

*Death Note uses 200-word chunks — smaller wiki benefits from finer granularity for better retrieval.

**Scraping pipeline:**
```
scrape_wiki.py --anime <name>         → {anime}_data.json
build_index_anime.py --anime <name>   → {anime}_chroma_db/
fix_failed.py --anime <name>          → recover oversized/failed chunks
```

---

## Retrieval Pipeline

```
Question + universe
   │
   ├─ if universe != "all":
   │     │
   │     ├─► Ollama embed ──► ChromaDB[universe] vector search ──► top-N
   │     └─► BM25[universe] keyword search ──────────────────────► top-N
   │                │
   │                ▼
   │           RRF merge → CrossEncoder rerank → top-K chunks
   │
   └─ if universe == "all":
         │
         ├─► run retrieval on all 6 universes in parallel
         └─► merge all results via RRF → top-K chunks
```

**Why hybrid?** Vector search finds semantically similar text but misses exact names. BM25 catches exact keyword matches but misses paraphrasing. RRF combines both without tuning weights.

---

## ReAct Agent Loop

```
Question + conversation history + universe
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
         ├─ tool call → retrieval (scoped to universe) → OBSERVATION → loop
         │
         └─ FINAL_ANSWER → stream to client
```

**Guards:**
- `_max_searches()` — scales search count by complexity (1 simple, 2 comparison, 3 ranking)
- Repetition detector — injects redirect if same tool+input called twice
- Synthesis fallback — if MAX_STEPS reached, forces a plain synthesis prompt
- Search cap — breaks to synthesis immediately after limit (no wasted LLM steps)

---

## Tool Design

| Tool | When used | How it works |
|---|---|---|
| `lookup(name)` | Any specific named entity (character, ability, arc, location…) | Runs 2 queries: bare name + enriched query. Merges both BM25+vector results via RRF. Single reranker pass. |
| `search_wiki(query)` | General concepts, rankings, events, multi-subject questions | Single BM25+vector search + reranker. |

Both tools respect the `universe` parameter — retrieval is scoped to the selected collection unless `universe=all`.

---

## Conversation Memory

```
Session store (Express in-memory)
   └── sessionId → [ {role, content}, ... ]

Per request:
   Express reads last 3 Q&A pairs from session
      → sends as history[] in request to FastAPI
         → FastAPI passes to run_agent() / build_prompt()
            → prepended as PREVIOUS CONVERSATION block in prompt
```

History is truncated to last 3 turns; answers capped at 200 chars to keep prompts short.

---

## Key Design Decisions

| Decision | Why |
|---|---|
| Groq instead of local LLM | 100× faster (300+ tok/s vs 3–5), free tier, no GPU needed |
| Ollama stays for embeddings | Groq has no embedding models; nomic-embed-text is fast and local |
| Per-universe ChromaDB collections | Cleanest isolation — universe filter is a collection lookup, not a metadata filter |
| BM25 + vector + reranker | Each catches what the others miss — hybrid is more reliable than any single method |
| 200-word chunks for Death Note | Small wiki (620 pages) benefits from finer granularity for specific fact retrieval |
| ngrok fixed domain | URL never changes on restart — APK doesn't need rebuilding |
| Express BFF | Keeps session logic out of FastAPI; isolates the mobile app from backend changes |

---

## Local Infrastructure

| Service | Port | Notes |
|---|---|---|
| FastAPI | 8000 | Must be running for any request |
| Express | 3000 | Exposed via ngrok tunnel |
| Ollama | 11434 | Must be running for embeddings |
| ChromaDB | — | File-based, no server needed (6 dirs) |
| ngrok | — | Fixed domain, exposes :3000 to internet |

**Start everything:** `.\start-all.ps1`
**Rebuild APK:** `.\build-apk.ps1`
**Add a new universe:** `python scrape_wiki.py --anime <name>` → `python build_index_anime.py --anime <name>` → add to `config.py` + `server.py` + `chat.service.ts` + `home.page.ts`
