# One Piece AI Project — Nizam's Local Setup
Last updated: 2026-06-13 (agent added)

## Project Location
L:\LLM\
├── onepiece-rag\     # FastAPI RAG server (Python)
├── onepiece-api\     # Express BFF (Node.js)
├── onepiece-app\     # Ionic Angular mobile app
├── ngrok.yml         # Ngrok static domain config
└── start.ps1         # One-click startup script

## Startup
Run: powershell -ExecutionPolicy Bypass -File L:\LLM\start.ps1
Or manually:
1. Ollama     — auto runs on startup
2. FastAPI    → cd L:\LLM\onepiece-rag && python -m uvicorn server:app --host 0.0.0.0 --port 8000 --reload
3. Express    → cd L:\LLM\onepiece-api && npm run dev
4. Ngrok      → ngrok start onepiece --config L:\LLM\ngrok.yml

## Ports
- Ollama  : 11434
- FastAPI : 8000
- Express : 3000
- Ngrok   : https://precisely-nearby-foal.ngrok-free.app → localhost:3000

## Stack
- LLM        : mistral:latest via Ollama (switched from llama3.2:3b — better ReAct compliance, 3+ tool calls)
- Embeddings : nomic-embed-text via Ollama
- Vector DB  : ChromaDB (67,328 chunks from 7,955 One Piece wiki pages)
- BM25       : rank-bm25 (loaded from onepiece_data.json on startup)
- Reranker   : cross-encoder/ms-marco-MiniLM-L-6-v2 (sentence-transformers)
- RAG        : FastAPI + Hybrid Search + RRF + Reranking (server.py)
- API        : Express.js BFF with LRU cache, request queue, session management
- App        : Ionic Angular standalone components + Capacitor Android
- Tunnel     : Ngrok free static domain

## RAG Pipeline (v3)
Question
  → Vector Search (15 candidates via ChromaDB)
  + BM25 Search (15 candidates via rank-bm25)
  → RRF Fusion (Reciprocal Rank Fusion, k=60)
  → Cross-Encoder Reranker (top 5 final)
  → LLM generates answer (llama3.2:3b)

## Key Files
### onepiece-rag (FastAPI)
- config.py          # EMBEDDING_MODEL, CHAT_MODEL, CHROMA_DIR, COLLECTION_NAME, TOP_K=5
- server.py          # FastAPI server with hybrid search + reranking + /agent endpoints
- tools.py           # Agent tool definitions (search_wiki, get_character, get_arc, get_devil_fruit)
- agent_prompt.py    # ReAct system prompt + build_agent_prompt() + build_synthesis_prompt()
- agent.py           # ReAct core loop — generator, MAX_STEPS=8, stop sequence, repetition guard
- build_index.py     # Parallel ChromaDB indexer with retry logic
- parse_xml.py       # Fandom wiki XML parser
- fix_failed.py      # Recovers failed chunks by re-chunking
- onepiece_data.json # Single source of truth (67,257 chunks)
- onepiece_chroma_db/# ChromaDB persistent storage (67,328 vectors)

### onepiece-api (Express BFF)
- src/app.js                    # Express setup, CORS, helmet, rate limiting
- src/routes/chat.js            # Chat endpoints with validation + queue
- src/routes/health.js          # Health + stats endpoints
- src/middleware/cache.js        # LRU cache (100 items, 5min TTL)
- src/middleware/queue.js        # Request queue (max 2 concurrent)
- src/middleware/session.js      # In-memory session store (30min TTL)
- src/middleware/logger.js       # Morgan request logger
- src/services/rag.js            # FastAPI client with interceptors
- .env                           # PORT, RAG_SERVICE_URL, PUBLIC_URL, etc.

### onepiece-app (Ionic Angular)
- src/app/home/home.page.ts      # Main chat page (standalone)
- src/app/home/home.page.html    # Chat UI template
- src/app/home/home.page.scss    # Dark theme styles
- src/app/services/chat.service.ts # HTTP + SSE streaming service
- src/app/app.routes.ts          # Lazy loaded routes
- src/main.ts                    # Bootstrap with provideAnimations
- src/environments/environment.ts      # localhost:3000 (dev)
- src/environments/environment.prod.ts # ngrok URL (prod/APK)
- capacitor.config.ts            # androidScheme: https, allowMixedContent

## Config Values
- EMBEDDING_MODEL : nomic-embed-text
- CHAT_MODEL      : mistral:latest
- CHROMA_DIR      : ./onepiece_chroma_db
- COLLECTION_NAME : onepiece
- TOP_K           : 5
- Ngrok domain    : precisely-nearby-foal.ngrok-free.app

## Data
- Source         : One Piece Fandom Wiki XML export (7,955 pages, 94 skipped)
- Total chunks   : 67,257 in onepiece_data.json
- ChromaDB chunks: 67,328 (includes re-chunked failed chunks)
- Failed chunks  : 0 remaining (fixed via fix_failed.py)
- Chunk size     : ~400 words with 50 word overlap

## APK
- Release APK : L:\LLM\onepiece-app\android\app\release\app-release.apk
- Keystore    : L:\LLM\onepiece.jks  (alias: onepiece, password: onepiece123)
- App ID      : io.ionic.starter
- Device      : Samsung Galaxy S20+ (SM-G986B)

## Architecture
Phone (S20+) → Ngrok → Express:3000 → FastAPI:8000 → ChromaDB + BM25 + Reranker + Ollama

## Agent (Phase 1-5 complete)

### New Files (onepiece-rag/)
- tools.py          — 4 tools wrapping _retrieve(), TOOLS registry, call_tool(), init_tools()
- agent_prompt.py   — ReAct system prompt, build_agent_prompt(), build_synthesis_prompt()
- agent.py          — ReAct core loop (generator), MAX_STEPS=8, MAX_OBS_CHARS=600

### Tools
- search_wiki(query)       general RAG search
- get_character(name)      appends "abilities powers backstory history"
- get_arc(name)            appends "arc story events battles"
- get_devil_fruit(name)    appends "type powers awakening user"

### server.py Changes
- init_tools(_retrieve) called at end of lifespan
- AGENT_TIMEOUT = 600 (separate from REQUEST_TIMEOUT = 120)
- POST /agent         full agent run, returns steps + answer as JSON
- POST /agent/stream  streams steps live as SSE

### Agent Design
- Stop sequence ["OBSERVATION:"] in Ollama options — prevents LLM from faking tool results
- Compact history: old steps summarised at 150 chars, last observation shown in full
- [Already searched: X, Y] header in every prompt turn
- build_synthesis_prompt() used at MAX_STEPS — no ReAct format, just "answer from excerpts"

### Bugs Fixed (in order found)
1. LLM skipped tools → code guard: reject FINAL_ANSWER if tool_calls_made == 0
2. LLM faked OBSERVATIONs → stop sequence ["OBSERVATION:"] in Ollama options
3. LLM repeated same tool call → repetition detector injects redirect
4. THOUGHT-only loops after ≥2 searches → early break + jump to synthesis
5. Forced final answer was garbage → build_synthesis_prompt() (separate clean prompt)
6. Agent timeout → AGENT_TIMEOUT = 600s

### Known Limitation
- llama3.2:3b struggles with 3+ tool planning — enters THOUGHT loops after 2 searches
- Reliable for 1-2 tool questions; complex questions fall back to synthesis at MAX_STEPS

## Known Issues / Notes
- Ngrok free tier shows browser warning page — bypassed via ngrok-skip-browser-warning header
- BM25 index loads from onepiece_data.json (single source of truth, not ChromaDB)
- Reranker downloads from HuggingFace on first run (~90MB)
- PowerShell syntax required for Windows 11 (not cmd)
- JAVA_HOME must be set for Android builds: $env:JAVA_HOME = "L:\Program Files\Android Studio\jbr"
- express-rate-limit wildcard route fixed: app.options('/{*path}', cors())
- Ionic standalone components — IonicModule replaced with individual imports
- provideAnimations() required in main.ts for page transitions on Android