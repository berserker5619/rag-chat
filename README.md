# Unified RAG Chat — Omniverse · OtakuAI · Dark Archive

Three AI encyclopedia & lore chat apps sharing **one** multi-persona FastAPI RAG engine (`rag-service`), **one** PostgreSQL 16 + `pgvector` database (1,076,815 embedded chunks), **one** Express/Socket.IO gateway (`unified-api`), **one** canonical Ionic Angular frontend (`unified-app`), and a single **Docker Compose** stack.

| | Omniverse | OtakuAI | Dark Archive |
|---|---|---|---|
| **Domain** | Star Wars · Marvel · DC (continuity-aware) | Anime & Manga (6 universes + All) | True crime, SCP & dark history |
| **Web (Docker)** | `http://localhost:8102` | `http://localhost:8101` | `http://localhost:8100` |
| **API Prefix** | `/omniverse` | `/otakuai` | `/darkarchive` |
| **Package ID** | `com.omniverse.app` | `com.otakuai.app` | `com.darkarchive.app` |
| **Chunks** | 468,895 | 140,050 | 467,870 |

---

## Features

- **Chat Mode** — hybrid vector + full-text (`pgvector` HNSW + Postgres GIN `tsvector` → RRF → CrossEncoder reranking) grounded in 1M+ wiki chunks.
- **Agent Mode (ReAct)** — multi-step reasoning (`lookup`, `search_wiki`, `compare_continuities`) streamed live via SSE & Socket.IO.
- **Continuity Awareness (Omniverse)** — detects cross-timeline entities (Star Wars Canon vs Legends, Marvel Earth-616 vs MCU vs Ultimate, DC Prime Earth vs Elseworlds) and keeps continuities separated.
- **3-Tier Context Memory Engine (`rag-core`)** — persona-scoped bi-temporal `user_memories` in `pgvector` with contextual query rewriting, composite similarity + recency + importance recall, Mem0-style `ADD/UPDATE/DELETE/NOOP` reconciliation, and `/memories` CRUD endpoints.
- **Full-Width Editorial UI** — single shared `HomePage` styled per persona via CSS themes (Omniverse Celestial Gold & Deep Nebula + Armillary Rings nexus logo, OtakuAI neon cyan/violet, Dark Archive crimson/obsidian), rich markdown rendering (tables, headings, blockquotes, code blocks) with `SecurityContext.HTML` XSS sanitization, source citations, bookmarks, and cross-device accounts.
- **Local-First or Cloud LLM (`USE_GROQ` flag)** — run 100% locally via **Docker Model Runner** (`USE_GROQ=false`) or use **Groq API** (`USE_GROQ=true`) with automatic local fallback.

---

## Knowledge Base (1,076,815 Chunks in PostgreSQL + `pgvector`)

| Persona | Universe | Chunks |
|---|---|---:|
| **Omniverse** | Marvel (`earth-616`, `mcu`, `ultimate`) | 198,775 |
| **Omniverse** | Star Wars (`canon`, `legends`) | 197,989 |
| **Omniverse** | DC (`prime-earth`, `elseworlds`) | 72,131 |
| **OtakuAI** | One Piece | 67,328 |
| **OtakuAI** | Naruto | 26,477 |
| **OtakuAI** | Bleach | 23,119 |
| **OtakuAI** | Attack on Titan | 12,134 |
| **OtakuAI** | Tokyo Ghoul | 6,537 |
| **OtakuAI** | Death Note | 4,455 |
| **Dark Archive** | SCP · True Crime · History · Cults | 467,870 |
| **Total** | | **1,076,815** |

---

## Stack

| Layer | Technology |
|---|---|
| **LLM (Local)** | Docker Model Runner (`ai/llama3.2` via OpenAI-compatible `/v1/chat/completions`) when `USE_GROQ=false` |
| **LLM (Cloud)** | Groq API (`openai/gpt-oss-120b`) with automatic local fallback when `USE_GROQ=true` |
| **Embeddings** | `hf.co/nomic-ai/nomic-embed-text-v1.5-GGUF:Q8_0` (768-dim) via Docker Model Runner |
| **Vector + FTS DB** | PostgreSQL 16 + `pgvector` (HNSW + GIN `tsvector`, persona-scoped `chunks`, `entities`, `user_memories`) |
| **Reranker** | `cross-encoder/ms-marco-MiniLM-L-6-v2` (1 shared instance across all personas) |
| **RAG Backend** | `rag-service` — single FastAPI app (`:8000`) serving `/{persona}/*` |
| **Shared Python Core** | `rag-core` — LLM clients, 3-tier memory engine, SSE, text utilities |
| **API Gateway** | `unified-api` — Express + Socket.IO (`:3001`), MongoDB 7 auth/sessions/bookmarks, `X-Internal-Token` |
| **Frontend** | `unified-app` — Ionic Angular + Capacitor (1 canonical `HomePage`, 3 CSS themes, non-root Nginx in Docker) |

---

## Architecture

```text
  unified-web (Nginx — non-root)
  ├─ :8100  Dark Archive
  ├─ :8101  OtakuAI
  └─ :8102  Omniverse
             │
             ▼ HTTP / Socket.IO (:3001)
  unified-api (Express + Socket.IO — non-root)
  /:persona(omniverse|otakuai|darkarchive)
  ├─ MongoDB 7 (rag-mongo — auth, sessions, bookmarks)
  └─ X-Internal-Token ──▶ rag-service (FastAPI :8000 — non-root)
                          ├─ personas/: omniverse | otakuai | darkarchive
                          ├─ 1x shared CrossEncoder + generic ReAct agent
                          ├─ PostgreSQL 16 + pgvector (chunks, entities, user_memories)
                          └─ LLM + Embeddings:
                             • USE_GROQ=false ──▶ Docker Model Runner (100% local)
                             • USE_GROQ=true  ──▶ Groq API + Docker Model Runner fallback
```

---

## Project Structure

```text
rag-service/         Unified FastAPI :8000 — server, PGVectorStore, generic ReAct agent, personas/
rag-core/            Shared Python package — 3-tier pgvector memory, LLM clients, SSE, text utils
unified-api/         Express :3001 — persona routing, auth, Socket.IO, RAG proxy
unified-app/         Ionic Angular + Capacitor (1 canonical HomePage, 3 themes, Android builds)
unified-e2e/         Appium + WebdriverIO Android E2E tests (persona-driven via APP_TARGET)
docker-compose.yml   Full 5-container stack (postgres, mongo, rag-service, unified-api, web)
personas.json        Single source of truth for personas (used by CI & local scripts)
hooks/pre-push       Runs all 4 test suites before every git push
build-apk.ps1        Local Android APK build & sign
start-unified.ps1    Local non-Docker dev launcher
devlog.md            Chronological engineering log
```

---

## Quick Start (Docker — Recommended)

### 1. Pull local models in Docker Model Runner

Enable **Docker Model Runner** in Docker Desktop, then pull the chat and embedding models:

```bash
docker model pull ai/llama3.2
docker model pull hf.co/nomic-ai/nomic-embed-text-v1.5-GGUF:Q8_0
docker model configure --mode embedding hf.co/nomic-ai/nomic-embed-text-v1.5-GGUF:Q8_0
```

> **Windows AMD iGPU note:** If `llama.cpp` reports a Vulkan extension error (`vk::PhysicalDevice::createDevice: ErrorExtensionNotPresent`), run:
> ```bash
> docker model configure ai/llama3.2 -- --device none
> docker model configure --mode embedding hf.co/nomic-ai/nomic-embed-text-v1.5-GGUF:Q8_0 -- --device none
> ```

### 2. Configure `.env`

```bash
cp .env.example .env
```

Toggle between **100% local Docker Model Runner** and **Groq Cloud API** with a single flag in `.env`:

```env
USE_GROQ=false          # false = Docker Model Runner (local), true = Groq API + local fallback
GROQ_API_KEY=...        # only required when USE_GROQ=true
INTERNAL_API_TOKEN=...  # shared secret between unified-api and rag-service
SESSION_SECRET=...      # Express session signing secret
```

### 3. Start the full stack

```bash
docker compose up -d --build
```

Open:
- **Dark Archive:** http://localhost:8100
- **OtakuAI:** http://localhost:8101
- **Omniverse:** http://localhost:8102

---

## Running Tests

All 4 test suites (**309 tests**) run automatically via `hooks/pre-push` before every `git push`:

```bash
cd unified-app && npx jest --config jest.config.js --no-coverage --maxWorkers=2  # 161 tests
cd unified-api && npx jest --forceExit --no-coverage                             #  82 tests
cd rag-service && python -m pytest -q                                            #  50 tests
cd rag-core    && python -m pytest -q                                            #  16 tests
```

### Android E2E Tests (Appium + WebdriverIO)

Run the persona-driven mobile E2E suite against debug APKs (`assembleDebug`, required for Android WebView debugging) on an emulator or device:

```bash
cd unified-e2e
APP_TARGET=omniverse   SKIP_INSTALL=1 npx wdio run wdio.conf.ts   # 21 specs
APP_TARGET=otakuai     SKIP_INSTALL=1 npx wdio run wdio.conf.ts   # 21 specs
APP_TARGET=darkarchive SKIP_INSTALL=1 npx wdio run wdio.conf.ts   # 17 specs
```

---

## Building Android APKs

Push to `main` or trigger **Actions → Build & Sign APK → Run workflow**. The GitHub Actions matrix reads `personas.json` and builds signed APKs for all 3 personas (`omniverse`, `otakuai`, `darkarchive`) in parallel.

Required repository secrets: `ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`.

---

## Auth & Guest Mode

- Guests can chat immediately without an account.
- Authenticated users get cross-device chat history synced in MongoDB (`unified_sessions` cookie shared across all 3 personas) and persona-scoped long-term memory in PostgreSQL (`user_memories`).
