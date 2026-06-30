# OtakuAI — Project Memory
Last updated: 2026-06-30

## Project Location
```
L:\LLM\
├── onepiece-rag\       # FastAPI RAG server + ReAct agent (Python)
├── onepiece-api\       # Express BFF (Node.js)
├── onepiece-app\       # Ionic Angular mobile app (Android APK)
├── onepiece-e2e\       # Appium E2E test suite (WebdriverIO)
├── architecture.md     # Full architecture reference
├── devlog.md           # Chronological dev log
├── start-all.ps1       # Start everything (FastAPI + Express + ngrok)
└── build-apk.ps1       # Full APK rebuild pipeline
```

## GitHub
https://github.com/nizamudeen5619/onepiece-ai (private)

## Startup
```powershell
powershell -ExecutionPolicy Bypass -File L:\LLM\start-all.ps1
```
Starts FastAPI (:8000) + Express (:3000) + ngrok fixed domain tunnel.

## Ports
| Service   | Port  | Notes                                        |
|-----------|-------|----------------------------------------------|
| Ollama    | 11434 | Must be running (embeddings)                 |
| FastAPI   | 8000  | RAG + agent                                  |
| Express   | 3000  | BFF — exposed via ngrok tunnel               |
| MongoDB   | 27017 | Must be running (auth + chat sessions)       |
| ngrok     | —     | Fixed domain, exposes :3000 to internet      |

## ngrok Tunnel
- Config: `L:\LLM\ngrok.yml` (authtoken + fixed domain)
- Fixed domain: `https://precisely-nearby-foal.ngrok-free.app` (never changes)
- Command: `ngrok start onepiece --config L:\LLM\ngrok.yml`
- No APK rebuild needed on restart
- IMPORTANT: All API requests must include `ngrok-skip-browser-warning: true` header — handled globally by `authInterceptor` in Angular

## Stack
| Layer       | Tech                                              |
|-------------|---------------------------------------------------|
| LLM         | llama-3.3-70b-versatile via Groq API (remote)     |
| Embeddings  | nomic-embed-text via Ollama (local)               |
| Vector DB   | ChromaDB — 6 collections (one per universe)       |
| Keyword     | BM25 (rank-bm25)                                  |
| Reranker    | cross-encoder/ms-marco-MiniLM-L-6-v2              |
| Backend     | FastAPI (Python) + Express BFF (Node.js)          |
| Realtime    | Socket.IO (streaming chat + agent steps)          |
| Auth        | express-session + connect-mongo + bcrypt          |
| Database    | MongoDB (users + ChatSession per userId+universe) |
| Frontend    | Ionic Angular + Capacitor Android                 |
| Tunnel      | ngrok fixed domain (precisely-nearby-foal)        |

## Universes
| Anime           | Chunks  | Chunk size | Wiki                       |
|-----------------|---------|------------|----------------------------|
| One Piece       | 67,328  | 400 words  | onepiece.fandom.com        |
| Naruto          | 26,477  | 400 words  | naruto.fandom.com          |
| Bleach          | 23,119  | 400 words  | bleach.fandom.com          |
| Attack on Titan | 12,134  | 400 words  | attackontitan.fandom.com   |
| Tokyo Ghoul     | 6,537   | 400 words  | tokyoghoul.fandom.com      |
| Death Note      | 4,455   | 200 words* | deathnote.fandom.com       |
| **Total**       | **140,050** |        |                            |

*Death Note uses 200-word chunks — smaller wiki benefits from finer granularity.

## Session & Auth System

### Guest users
- Client generates a UUID via `crypto.randomUUID()` on first launch
- Stored in `localStorage('deviceId')`, persists across app restarts and logout
- Sent on every HTTP request as `x-device-id` header
- Socket.IO: passed via `socket.handshake.auth.deviceId`
- Server resolves identity: `req.session?.userId || req.deviceId`

### Authenticated users
- `POST /auth/register|login` → sets HttpOnly session cookie (`otakuai.sid`, 30d TTL)
- On login: `POST /auth/link-session { deviceId }` → `ChatSession.transferGuest(deviceId, userId)` migrates all guest history to the real account
- `GET /auth/me` → 200 with profile (cookie auto-sent) or 401 (guest mode)
- `GET /auth/history` → per-universe chat history from MongoDB
- `PUT /auth/profile` → update username / avatar / favorite universe
- `POST /auth/logout` → destroys session, clears cookie; deviceId persists in localStorage

### ChatSession model (`onepiece-api/src/models/chatSession.js`)
- MongoDB collection: `chatsessions`
- Key: `{ userId, universe }` — one document per user+universe combo
- `ChatSession.append(userId, universe, messages[])` — uses `$push.$slice` to cap at 100 messages atomically
- `ChatSession.transferGuest(guestId, userId)` — `updateMany` reassigns all guest docs to real userId

### No SQLite
`better-sqlite3` has been removed. There is no SQLite session store. The old `src/middleware/session.js` (SQLite schema + addMessage/getMessages/linkUser) is replaced with a 5-line middleware that reads `x-device-id` from headers.

## Config (onepiece-rag/config.py)
```python
EMBEDDING_MODEL    = "nomic-embed-text"
CHAT_MODEL         = "llama-3.3-70b-versatile"
GROQ_API_KEY       = os.environ.get("GROQ_API_KEY", "")  # from .env
SUPPORTED_UNIVERSES = { onepiece, naruto, bleach, aot, tokyoghoul, deathnote }
TOP_K              = 5
CHUNK_SIZE         = 400  # 200 for deathnote
```
API key lives in `onepiece-rag/.env` — never committed.

## Agent Tools (tools.py)
Two generic tools cover all entity types across all 6 universes:
- `lookup(name)` — any named entity (character, ability, arc, location, org…). Runs 2 queries (bare name + enriched), merges via RRF, reranks once.
- `search_wiki(query)` — general concepts, rankings, events, multi-subject questions.

Both tools respect the `universe` parameter — retrieval is scoped to the selected collection unless `universe=all`.

## Conversation Memory
Single MongoDB `chatsessions` collection:
- Guest: deviceId used as userId key
- Auth: MongoDB user._id used as userId key
- Express reads last 3 Q&A pairs from ChatSession for (userId, universe)
- Sent as `history[]` to FastAPI → prepended as PREVIOUS CONVERSATION in prompt
- History truncated to 9,000 chars per message before sending (prevents Pydantic 422)

## APK
- Release APK : `L:\LLM\onepiece-app\android\app\release\app-release.apk`
- Keystore    : `L:\LLM\onepiece-app\android\app\onepiece.jks` (alias: onepiece, pass: onepiece123)
- App ID      : `io.ionic.starter`
- Prod URL    : `https://precisely-nearby-foal.ngrok-free.app` (set in `environment.prod.ts`)
- JAVA_HOME   : `L:\Program Files\Android Studio\jbr`

## Key Files

### onepiece-rag (FastAPI)
| File              | Purpose                                                         |
|-------------------|-----------------------------------------------------------------|
| server.py         | FastAPI app, hybrid retrieval, _lookup(), endpoints             |
| agent.py          | ReAct loop generator, MAX_STEPS=8                               |
| agent_prompt.py   | System prompt, build_agent_prompt(), build_synthesis_prompt()   |
| tools.py          | lookup() + search_wiki() + call_tool() dispatcher               |
| config.py         | All config constants, reads GROQ_API_KEY from env               |
| build_index_anime.py | Per-universe ChromaDB indexer                                |
| scrape_wiki.py    | MediaWiki scraper for any fandom wiki                           |
| .env              | GROQ_API_KEY (not committed)                                    |

### onepiece-api (Express BFF)
| File                        | Purpose                                              |
|-----------------------------|------------------------------------------------------|
| src/routes/auth.js          | register, login, logout, me, history, link-session   |
| src/routes/chat.js          | /chat and /chat/agent routes (Socket.IO)             |
| src/services/rag.js         | FastAPI client                                       |
| src/middleware/session.js   | Reads x-device-id header → sets req.deviceId        |
| src/middleware/queue.js     | Max 2 concurrent requests                            |
| src/middleware/cache.js     | LRU cache (100 items, 5min TTL)                      |
| src/models/user.js          | Mongoose User model (no chatHistory[] — removed)     |
| src/models/chatSession.js   | ChatSession model keyed by (userId, universe)        |
| src/socket/index.js         | Socket.IO chat + agent event handlers                |

### onepiece-app (Ionic Angular)
| File                                      | Purpose                                        |
|-------------------------------------------|------------------------------------------------|
| src/app/home/home.page.ts                 | Chat UI logic, universe tabs, tips panel       |
| src/app/home/home.page.html               | Chat template, tips-panel, agent step UI       |
| src/app/services/chat.service.ts          | Socket.IO streaming, per-universe message map  |
| src/app/services/auth.service.ts          | BehaviorSubject user, login/register/logout    |
| src/app/interceptors/auth.interceptor.ts  | withCredentials + x-device-id + ngrok header   |
| src/environments/environment.prod.ts      | Prod API URL (ngrok fixed domain)              |
| capacitor.config.ts                       | androidScheme: https, CapacitorCookies enabled |

## Agent ReAct Guards
1. Reject FINAL_ANSWER before `_max_searches()` limit reached
2. Stop sequence `["OBSERVATION:"]` — prevents LLM faking tool results
3. Repetition detector — injects redirect if same tool+input called twice
4. Thought-only loop break — exits to synthesis after real searches done
5. `build_synthesis_prompt()` at MAX_STEPS — plain prompt, no ReAct format
6. `AGENT_TIMEOUT = 600s` (separate from `REQUEST_TIMEOUT = 120s`)

## LLM History
| Model               | Status     | Reason changed                          |
|---------------------|------------|-----------------------------------------|
| llama3.2:3b (local) | Replaced   | Struggled with 3+ tool planning         |
| mistral:latest      | Replaced   | Hedged on comparisons                   |
| qwen2.5:14b (local) | Replaced   | 3-5 tok/s, too slow                     |
| llama-3.3-70b (Groq)| **Active** | 300-500 tok/s, direct answers, free     |

## Windows Notes
- PowerShell required (not cmd)
- JAVA_HOME: `$env:JAVA_HOME = "L:\Program Files\Android Studio\jbr"`
- Android SDK: `C:\Users\admin\AppData\Local\Android\Sdk`
- apksigner: `C:\Users\admin\AppData\Local\Android\Sdk\build-tools\36.1.0\apksigner.bat`
