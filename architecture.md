# OtakuAI — Architecture

## System Overview

```
+-------------------------------------------------------+
|                    Android APK                        |
|           (Ionic Angular + Capacitor)                 |
|                                                       |
|  Universe tabs: All  One Piece  Naruto  Bleach        |
|                 AOT  Tokyo Ghoul  Death Note          |
|                                                       |
|  Auth : HttpOnly cookie (auto-sent by WebView)        |
|  Guest: x-device-id header (client-generated UUID)   |
+------------------------+------------------------------+
                         | HTTPS
                         v
+-------------------------------------------------------+
|              ngrok tunnel (fixed domain)              |
|        precisely-nearby-foal.ngrok-free.app           |
+------------------------+------------------------------+
                         | HTTP localhost:3000
                         v
+-------------------------------------------------------+
|              Express BFF  (onepiece-api)              |
|                                                       |
|  REST endpoints:                                      |
|    POST /auth/register | login | logout               |
|    GET  /auth/me | history                            |
|    PUT  /auth/profile                                 |
|    POST /auth/link-session                            |
|    GET  /health | /health/stats                       |
|                                                       |
|  Socket.IO:                                           |
|    chat event  --> stream tokens + sources            |
|    agent event --> stream reasoning steps + answer    |
|                                                       |
|  Middleware:                                          |
|    express-session + connect-mongo (auth, 30d TTL)    |
|    x-device-id middleware (guest identity)            |
|    HMAC API key guard  |  rate limiting               |
+----------+-----------------------------+--------------+
           | HTTP :8000                  |
           v                             v
+------------------+          +---------------------+
|     FastAPI      |          |      MongoDB        |
|                  |          |                     |
|  POST /chat      |          |  users              |
|  POST /agent     |          |  chatsessions       |
|                  |          |    (userId+universe)|
+--------+---------+          +---------------------+
         |
         +-- Retrieval pipeline
         |     +-- Ollama (nomic-embed-text)
         |     +-- ChromaDB x6 (per-universe)
         |     +-- BM25 x6 (per-universe)
         |     +-- CrossEncoder reranker
         |
         +-- ReAct Agent loop (agent.py)
               +-- Groq API (llama-3.3-70b)
               +-- tools: lookup() + search_wiki()
```

---

## Components

### onepiece-app (Ionic Angular)
- Single page chat UI with two modes: **Chat** and **Agent** (⚡)
- **Chat mode:** simple Q&A with RAG, streams the answer token by token via Socket.IO
- **Agent mode:** shows live reasoning steps — thought (purple), action (blue), observation (cyan), then final answer
- Universe selector: 7 tabs (All + 6 anime); scopes retrieval and chat history per universe
- Per-universe message store: `Map<Universe, Message[]>` — switching tabs shows only that universe's messages
- Sample question chips per universe and per mode (chat vs agent), tappable to send
- Auth: login/register pages, profile page (edit username, avatar, favorite universe)
- Guest: chat immediately; UUID deviceId auto-generated via `crypto.randomUUID()` and persisted to `localStorage`; sent as `x-device-id` header on every request
- History restore: on login, `POST /auth/link-session` transfers guest deviceId history to the user account, then MongoDB history is loaded and grouped by universe
- On logout: all messages cleared, new guest session started
- Bookmarks, search history, share, offline banner, markdown rendering, haptics
- Built as Android APK via Capacitor; prod API URL fixed in `environment.prod.ts`

### onepiece-api (Express)
- BFF (Backend For Frontend) — the app never talks to FastAPI directly
- **Auth:** express-session + connect-mongo; HttpOnly cookie; 30-day session; bcrypt passwords
- **Guest sessions:** `x-device-id` header carries a client-generated UUID (no server-side SQLite). Middleware reads the header and sets `req.deviceId`. User identity resolved as `req.session?.userId || req.deviceId`.
- **Chat history:** `ChatSession` MongoDB model keyed by `(userId, universe)`. One document per user+universe combo. `append()` static caps at 100 messages via `$push.$slice`.
- **Link session:** `POST /auth/link-session { deviceId }` calls `ChatSession.transferGuest(deviceId, userId)` to migrate all guest history to the authenticated user on login.
- Socket.IO: handles `chat` and `agent` events; streams tokens and reasoning steps to client; saves completed Q&A to MongoDB ChatSession; resolves userId from `socket.request.session?.userId || socket.handshake.auth.deviceId`
- Validates questions, enforces rate limits per IP, queues concurrent requests
- Extracts `universe` from Socket.IO payload and forwards it to FastAPI on all routes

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

One MongoDB `chatsessions` collection handles all users — guest and authenticated:

```
Single store (MongoDB ChatSession):
   Collection: chatsessions
   Key: { userId, universe }  — one document per user+universe combo
      └── messages[] capped at 100 via $push.$slice

Guest (no account):
   userId = client-generated UUID (crypto.randomUUID()) from localStorage
   Sent as x-device-id header; server uses it as the ChatSession userId key.

Logged-in user:
   userId = MongoDB user._id (string)
   On login: ChatSession.transferGuest(deviceId, userId) updates all docs
             where userId == deviceId → sets them to the real userId.

Per request (FastAPI):
   Express reads last 3 Q&A pairs from ChatSession for (userId, universe)
      → sends as history[] to FastAPI
         → FastAPI passes to run_agent() / build_prompt()
            → prepended as PREVIOUS CONVERSATION block in prompt
   History content truncated to 9,000 chars per message before sending to Python
   (prevents Pydantic 422 on long AI responses).
```

---

## Auth Flow

```
Register / Login:
  POST /auth/register|login  { withCredentials: true }
     → BFF verifies, sets req.session.userId
     → Set-Cookie: otakuai.sid (HttpOnly, Secure, SameSite=None, 30d)
     → Returns user profile + last 20 history entries

App start (session check):
  GET /auth/me  → 200 (cookie auto-sent) → restore profile
               → 401 (no/expired cookie)  → guest mode

On login (guest → authenticated):
  POST /auth/link-session { deviceId: <client-uuid> }
     → ChatSession.transferGuest(deviceId, userId)
     → all ChatSession docs with userId==deviceId reassigned to real userId
     → guest history seamlessly migrated; no data lost

History sync (login):
  GET /auth/history → MongoDB chatsessions grouped by universe
     → Angular restores per-universe message map
```

Note: CapacitorCookies plugin patches the Android WebView HTTP cookie jar. HTTP requests forward the cookie correctly. WebSocket handshake cookies are not reliably forwarded on Android — hence the explicit `POST /auth/link-session` HTTP call instead of relying on socket session.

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
| HttpOnly cookie auth | XSS-proof — Angular never sees the token; cookie auto-forwarded by WebView |
| MongoDB ChatSession per (userId, universe) | Single store for all users (guest + auth); guest uses deviceId as userId; one doc per user+universe; `$push.$slice` caps at 100 messages atomically |
| Client-generated deviceId (x-device-id) | No server-side SQLite needed; device UUID persisted in localStorage survives logout; `transferGuest()` migrates history on login |
| Socket.IO for streaming | SSE (EventSource) is unreliable on Capacitor Android WebView; Socket.IO is stable |
| HTTP link-session endpoint | Android WebView WebSocket handshakes don't reliably forward cookies; HTTP does |
| ngrok-skip-browser-warning in HTTP interceptor | Plain GET requests (no preflight) from browser User-Agents are intercepted by ngrok and return an HTML warning page — browser blocks response with status 0. Adding this header globally via `authInterceptor` bypasses the interception for all API calls. |

---

## Local Infrastructure

| Service | Port | Notes |
|---|---|---|
| FastAPI | 8000 | Must be running for any request |
| Express | 3000 | Exposed via ngrok tunnel |
| MongoDB | 27017 | Must be running for auth + user history |
| Ollama | 11434 | Must be running for embeddings |
| ChromaDB | — | File-based, no server needed (6 dirs) |
| ngrok | — | Fixed domain, exposes :3000 to internet |

**Start everything:** `.\start-all.ps1`
**Rebuild APK:** `.\build-apk.ps1`
**Add a new universe:** `python scrape_wiki.py --anime <name>` → `python build_index_anime.py --anime <name>` → add to `config.py` + `server.py` + `chat.service.ts` + `home.page.ts`
