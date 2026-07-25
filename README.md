# OtakuAI + Dark Archive

Two AI chat apps sharing a single codebase, single API server, and single ngrok tunnel. Persona is selected by URL path prefix and Angular build configuration.

| | OtakuAI | Dark Archive |
|---|---|---|
| Theme | Anime (6 universes + All) | True crime / dark history |
| Package | `com.otakuai.app` | `com.darkarchive.app` |
| RAG | onepiece-rag :8000 | foundation-rag :8001 |

---

## What it does

**Chat mode** — pick a universe (or All), ask any question, get an answer grounded in wiki content.

**Agent mode** — watch the AI reason step by step: it decides what to search, searches the wiki, reads the results, and builds its answer live on screen.

**Also** — source citations under every answer, bookmarks, copy/clear-chat, suggested-query chips, and accounts that sync history across devices.

```
User: If L, Kisuke Urahara, and Shikamaru teamed up, could they outsmart Light Yagami?

THOUGHT: I need to look up each character's abilities and intelligence.
ACTION: lookup → L
OBSERVATION: L is the world's greatest detective...
ACTION: lookup → Light Yagami
OBSERVATION: Light has the Death Note and near-perfect planning...
FINAL ANSWER: Together they could — L's deduction + Urahara's foresight...
```

---

## OtakuAI — Universes

| Anime | Chunks | Wiki |
|---|---|---|
| One Piece | 67,328 | onepiece.fandom.com |
| Naruto | 26,477 | naruto.fandom.com |
| Bleach | 23,119 | bleach.fandom.com |
| Attack on Titan | 12,134 | attackontitan.fandom.com |
| Tokyo Ghoul | 6,537 | tokyoghoul.fandom.com |
| Death Note | 4,455 | deathnote.fandom.com |
| **Total** | **140,050** | |

---

## Stack

| Layer | Tech |
|---|---|
| LLM | Llama 3.3 70B via Groq API (default) — or a local Ollama model via `LLM_BACKEND=ollama` |
| Embeddings | nomic-embed-text via Ollama (local) |
| Vector DB | ChromaDB — one collection per universe |
| Keyword search | BM25 (rank-bm25) per universe |
| Reranker | cross-encoder/ms-marco-MiniLM-L-6-v2 |
| Retrieval | Hybrid: vector + BM25 → RRF → reranking |
| Agent | ReAct loop — `lookup(name)`, `search_wiki(query)` |
| API | Express :3001 — persona-routed, single process |
| Realtime | Socket.IO (two paths: `/otakuai/socket.io`, `/darkarchive/socket.io`) |
| Auth | express-session + connect-mongo + bcrypt |
| Database | MongoDB (two DBs, two Mongoose connections) |
| Frontend | Ionic Angular + Capacitor (one project, two build configs) |
| Tunnel | ngrok fixed domain |

---

## Architecture

```
  OtakuAI APK                     Dark Archive APK
  com.otakuai.app                  com.darkarchive.app
  Ionic + Capacitor                Ionic + Capacitor
  Universe tabs (7 tabs)           Single chat mode
  apiUrl: .../otakuai              apiUrl: .../darkarchive
  socketPath: /otakuai/socket.io   socketPath: /darkarchive/socket.io
       |                                 |
       +----------------+----------------+
                        | HTTPS
                        v
           ngrok  precisely-nearby-foal.ngrok-free.app
                        |
                        | HTTP localhost:3001
                        v
                  unified-api  (Express :3001)
                  /:persona(otakuai|darkarchive)
                  - injects req.appId, req.appConfig
                  - injects req.User, req.ChatSession, req.rag
                  - REST: /auth/*, /chat, /health
                  - Socket.IO: /otakuai/socket.io
                               /darkarchive/socket.io
                  - OtakuAI: LRU cache + request queue
                        |
        +---------------+---------------+
        |               |               |
        v               v               v
onepiece-rag      foundation-rag      MongoDB
FastAPI :8000      FastAPI :8001       - otakuai db
6-universe anime   Dark Archive        - foundation db
RAG + ReAct        RAG + ReAct         - unified_sessions db
agent              agent
```

## Dark Archive — Knowledge Base

| Source | Wiki | Chunk size |
|---|---|---|
| SCP Foundation | scp-wiki.wikidot.com | 300 words |
| True Crime | Wikipedia | 350 words |
| Historical Atrocities | Wikipedia | 350 words |
| Criminal Organizations | Wikipedia | 350 words |
| Cults & Extremism | Wikipedia | 350 words |

Single ChromaDB collection (`darkarchive`). Same hybrid retrieval as OtakuAI: BM25 + vector → RRF → CrossEncoder reranker.

---

See [architecture.md](architecture.md) for full detail on middleware chain, socket init, dual Mongoose connections, and Android dual-APK build.

---

## Project Structure

```
unified-api/        Express :3001 — persona routing, auth, Socket.IO, RAG proxy
unified-app/        Ionic Angular app + Android project (both personas)
onepiece-rag/       FastAPI :8000 — OtakuAI RAG + ReAct agent
foundation-rag/     FastAPI :8001 — Dark Archive RAG + ReAct agent
start-unified.ps1   Start services for one or both personas
build-apk.ps1       Local APK build + sign
architecture.md     Full architecture reference
devlog.md           Chronological dev log
```

---

## Setup

### Prerequisites

- Python 3.10+
- Node.js 22+
- MongoDB (local)
- Ollama with `nomic-embed-text` pulled
- Groq API key — [console.groq.com](https://console.groq.com) (free tier)
- Android Studio (local APK builds only)
- ngrok account + fixed domain

### 1. RAG servers

```bash
# OtakuAI
cd onepiece-rag
pip install -r requirements.txt
echo "GROQ_API_KEY=your_key" > .env
uvicorn server:app --host 0.0.0.0 --port 8000

# Dark Archive
cd foundation-rag
pip install -r requirements.txt
echo "GROQ_API_KEY=your_key" > .env
uvicorn server:app --host 0.0.0.0 --port 8001
```

**Run the LLM locally (optional, no Groq rate limits):** set `LLM_BACKEND=ollama` before starting a RAG server. Embeddings always run locally; this also swaps the chat model to Ollama (the OpenAI-compatible endpoint, no code changes).

```powershell
$env:LLM_BACKEND='ollama'; $env:OLLAMA_CHAT_MODEL='llama3.2:3b'
python -m uvicorn server:app --host 0.0.0.0 --port 8000
```

Verify with `curl /health` → `"chat_model":"llama3.2:3b"`. Both `onepiece-rag` and `foundation-rag` support the flag. Unset it (or `=groq`) to revert to Groq.

First run only — scrape and index:

```bash
# OtakuAI universes
python scrape_wiki.py --anime onepiece
python build_index_anime.py --anime onepiece
# repeat for naruto, bleach, aot, tokyoghoul, deathnote

# Dark Archive
python scrape_wiki.py
python build_index.py
```

### 2. Unified API

```bash
cd unified-api
npm install
# .env
MONGODB_URI=mongodb://localhost:27017
SESSION_SECRET=change_me
node server.js
```

### 3. Start everything

```powershell
.\start-unified.ps1 -App otakuai      # OtakuAI only
.\start-unified.ps1 -App darkarchive  # Dark Archive only
.\start-unified.ps1 -App both         # Both personas
```

---

## Building APKs

### Local (one persona at a time)

```powershell
.\build-apk.ps1
```

Swaps Android persona files, runs Gradle, signs, installs via ADB.

### CI — both APKs in parallel (GitHub Actions)

Push to `main` or trigger manually via **Actions → Build & Sign APK → Run workflow**.

The workflow uses a matrix strategy (`persona: [otakuai, darkarchive]`). Each job runs on a separate runner simultaneously:

- **otakuai job** — builds `production-otakuai` Angular config, uses default Android files
- **darkarchive job** — builds `production` Angular config, then swaps `applicationId`, `strings.xml`, icons, and background color before Gradle

Both signed APKs are uploaded as artifacts (`otakuai-debug-<run>`, `darkarchive-debug-<run>`).

**Required secrets** (Settings → Secrets → Actions):

| Secret | Value |
|---|---|
| `ANDROID_KEYSTORE_BASE64` | `base64 -w0 your.jks` |
| `ANDROID_KEYSTORE_PASSWORD` | keystore password |
| `ANDROID_KEY_ALIAS` | key alias |
| `ANDROID_KEY_PASSWORD` | key password |

If secrets are not set, the CI generates a throwaway keystore — the APK installs but OTA updates won't work across runs.

---

## Auth & Guest Mode

Guests chat immediately with no account — identified by a UUID in `localStorage` sent as `x-device-id`. Registering merges guest history into the new account. Logged-in users get cross-device history per universe synced via MongoDB.

Sessions use `HttpOnly; Secure; SameSite=None` cookies stored in a shared `unified_sessions` MongoDB collection, so one cookie works across both personas.
