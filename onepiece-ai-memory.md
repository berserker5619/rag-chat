# One Piece AI — Project Memory
Last updated: 2026-06-14

## Project Location
```
L:\LLM\
├── onepiece-rag\       # FastAPI RAG server + ReAct agent (Python)
├── onepiece-api\       # Express BFF (Node.js)
├── onepiece-app\       # Ionic Angular mobile app (Android APK)
├── architecture.md     # Full architecture reference
├── devlog.md           # Chronological dev log
├── start-all.ps1       # Start everything (FastAPI + Express + Cloudflare tunnel)
└── build-apk.ps1       # Full APK rebuild pipeline
```

## GitHub
https://github.com/nizamudeen5619/onepiece-ai (private)

## Startup
```powershell
powershell -ExecutionPolicy Bypass -File L:\LLM\start-all.ps1
```
Starts FastAPI (:8000) + Express (:3000) + Cloudflare tunnel, prints tunnel URL.

## Ports
| Service       | Port  | Notes                              |
|---------------|-------|------------------------------------|
| Ollama        | 11434 | Must be running (embeddings)       |
| FastAPI       | 8000  | RAG + agent                        |
| Express       | 3000  | BFF — exposed via Cloudflare       |
| Cloudflare    | —     | Quick tunnel → trycloudflare.com   |

## Stack
| Layer       | Tech                                          |
|-------------|-----------------------------------------------|
| LLM         | llama-3.3-70b-versatile via Groq API (remote) |
| Embeddings  | nomic-embed-text via Ollama (local)           |
| Vector DB   | ChromaDB — 67,328 chunks                      |
| Keyword     | BM25 (rank-bm25)                              |
| Reranker    | cross-encoder/ms-marco-MiniLM-L-6-v2          |
| Backend     | FastAPI (Python) + Express (Node.js)          |
| Frontend    | Ionic Angular + Capacitor Android             |
| Tunnel      | Cloudflare quick tunnel (free)                |

## Config (onepiece-rag/config.py)
```python
EMBEDDING_MODEL = "nomic-embed-text"
CHAT_MODEL      = "llama-3.3-70b-versatile"
GROQ_API_KEY    = os.environ.get("GROQ_API_KEY", "")  # from .env
CHROMA_DIR      = "./onepiece_chroma_db"
COLLECTION_NAME = "onepiece"
TOP_K           = 5
CHUNK_SIZE      = 400
```
API key lives in `onepiece-rag/.env` — never committed.

## Agent Tools (tools.py)
Two generic tools cover all One Piece entity types:
- `lookup(name)` — any named entity (character, ship, fruit, location, org…). Runs 2 queries (bare name + enriched), merges via RRF, reranks once.
- `search_wiki(query)` — general concepts, rankings, events.

## Conversation Memory
- Express sessions store last N Q&A pairs per device
- Each request passes last 3 turns as `history[]` to FastAPI
- `build_agent_prompt()` prepends as PREVIOUS CONVERSATION block (answers capped at 200 chars)

## APK
- Release APK : `L:\LLM\onepiece-app\android\app\release\app-release.apk`
- Keystore    : `L:\LLM\onepiece-app\android\app\onepiece.jks` (alias: onepiece, pass: onepiece123)
- App ID      : `io.ionic.starter`
- Prod URL    : set in `onepiece-app/src/environments/environment.prod.ts`
- JAVA_HOME   : `L:\Program Files\Android Studio\jbr`

## Cloudflare Tunnel
- Exe: `C:\Program Files (x86)\cloudflared\cloudflared.exe`
- Command: `cloudflared tunnel --url http://localhost:3000 --no-autoupdate`
- URL changes on each restart → rebuild APK with `build-apk.ps1` when it changes
- Current built URL: `https://nylon-caps-network-ericsson.trycloudflare.com`

## Data
- Source          : One Piece Fandom Wiki XML export (7,955 pages)
- Total chunks    : 67,257 in `onepiece_data.json` (gitignored — 57MB)
- ChromaDB chunks : 67,328 vectors (gitignored — large)
- Chunk size      : ~400 words with 50 word overlap
- Rebuild index   : `python build_index.py` (in onepiece-rag/)

## Key Files
### onepiece-rag (FastAPI)
| File             | Purpose                                              |
|------------------|------------------------------------------------------|
| server.py        | FastAPI app, hybrid retrieval, _lookup(), endpoints  |
| agent.py         | ReAct loop generator, MAX_STEPS=8                    |
| agent_prompt.py  | System prompt, build_agent_prompt(), build_synthesis_prompt() |
| tools.py         | lookup() + search_wiki() + call_tool() dispatcher    |
| config.py        | All config constants, reads GROQ_API_KEY from env    |
| build_index.py   | Parallel ChromaDB indexer with retry logic           |
| .env             | GROQ_API_KEY (not committed)                         |

### onepiece-api (Express BFF)
| File                        | Purpose                              |
|-----------------------------|--------------------------------------|
| src/routes/chat.js          | /chat and /chat/agent/stream routes  |
| src/services/rag.js         | FastAPI client, agentStream()        |
| src/middleware/session.js   | In-memory session store (30min TTL)  |
| src/middleware/queue.js     | Max 2 concurrent requests            |
| src/middleware/cache.js     | LRU cache (100 items, 5min TTL)      |

### onepiece-app (Ionic Angular)
| File                              | Purpose                           |
|-----------------------------------|-----------------------------------|
| src/app/home/home.page.ts         | Chat UI logic, agent mode toggle  |
| src/app/home/home.page.html       | Chat template + agent step UI     |
| src/app/services/chat.service.ts  | HTTP + SSE streaming, AgentStep   |
| src/environments/environment.prod.ts | Prod API URL (Cloudflare tunnel) |
| capacitor.config.ts               | androidScheme: https              |

## Agent ReAct Guards
1. Reject FINAL_ANSWER before `_max_searches()` limit reached
2. Stop sequence `["OBSERVATION:"]` — prevents LLM faking tool results
3. Repetition detector — injects redirect if same tool+input called twice
4. Thought-only loop break — exits to synthesis after real searches done
5. `build_synthesis_prompt()` at MAX_STEPS — plain prompt, no ReAct format
6. `AGENT_TIMEOUT = 600s` (separate from `REQUEST_TIMEOUT = 120s`)

## LLM History
| Model               | Status    | Reason changed                          |
|---------------------|-----------|-----------------------------------------|
| llama3.2:3b (local) | Replaced  | Struggled with 3+ tool planning         |
| mistral:latest      | Replaced  | Hedged on comparisons                   |
| qwen2.5:14b (local) | Replaced  | 3-5 tok/s, too slow                     |
| llama-3.3-70b (Groq)| **Active**| 300-500 tok/s, direct answers, free     |

## Windows Notes
- PowerShell required (not cmd)
- JAVA_HOME: `$env:JAVA_HOME = "L:\Program Files\Android Studio\jbr"`
- Android SDK: `C:\Users\admin\AppData\Local\Android\Sdk`
- apksigner: `C:\Users\admin\AppData\Local\Android\Sdk\build-tools\36.1.0\apksigner.bat`
- cloudflared: `C:\Program Files (x86)\cloudflared\cloudflared.exe`
