# OtakuAI

An AI assistant that answers questions across 6 anime universes using a RAG pipeline and a ReAct reasoning agent — delivered as an Android app.

---

## What it does

**Chat mode** — pick an anime universe (or search All), ask any question, get an answer grounded in wiki content.

**Agent mode** — watch the AI reason step by step: it decides what to search, searches the wiki, reads the results, and builds its answer live on screen. Best for cross-universe comparison questions.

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

## Universes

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
| LLM | Llama 3.3 70B via Groq API (free tier) |
| Embeddings | nomic-embed-text via Ollama (local) |
| Vector DB | ChromaDB — one collection per universe |
| Keyword search | BM25 (rank-bm25) per universe |
| Reranker | cross-encoder/ms-marco-MiniLM-L-6-v2 |
| Retrieval | Hybrid: vector + BM25 → RRF → reranking |
| Backend | FastAPI (Python) + Express BFF (Node.js) |
| Realtime | Socket.IO (streaming chat + agent steps) |
| Auth | express-session + connect-mongo + bcrypt |
| Database | MongoDB (user accounts + chat history) |
| Frontend | Ionic Angular + Capacitor |
| Tunnel | ngrok fixed domain |

---

## Architecture

```
Android APK
    │ HTTPS + HttpOnly cookie (auth) / x-device-id header (guest)
ngrok tunnel (fixed domain)
    │ :3000
Express BFF          ← auth sessions (MongoDB), chat sessions (MongoDB ChatSession), universe routing
    │  ├── Socket.IO  ← streaming chat + agent steps
    │  └── REST       ← auth, history, health
    │ :8000
FastAPI
    ├── Groq API     ← LLM (remote, free)
    ├── Ollama       ← embeddings (local)
    └── ChromaDB ×6  ← one collection per universe

MongoDB              ← user accounts + per-(userId, universe) chat sessions
```

The agent uses two generic tools:
- `lookup(name)` — any named entity (character, ability, arc, location…)
- `search_wiki(query)` — general concepts, rankings, events

When universe=all, results from all 6 collections are merged via RRF before ranking.

Guests use a client-generated device UUID persisted to `localStorage` — sent as the `x-device-id` header on every request. Guests can chat immediately with no account. Registering transfers guest history to the new account. Logged-in users get cross-device chat history synced per universe via MongoDB.

---

## Project Structure

```
onepiece-rag/       FastAPI server, ReAct agent, RAG pipeline, scrapers
onepiece-api/       Express BFF (auth, sessions, Socket.IO, universe routing)
onepiece-app/       Ionic Angular app + Android project
onepiece-e2e/       Appium E2E test suite (WebdriverIO)
start-all.ps1       Start all services + ngrok tunnel
build-apk.ps1       Full APK build pipeline
architecture.md     Detailed architecture docs
devlog.md           Chronological dev log
```

---

## Setup

### Prerequisites
- Python 3.10+
- Node.js 18+
- MongoDB (local or Atlas)
- Ollama (with `nomic-embed-text` pulled)
- Groq API key (free at [console.groq.com](https://console.groq.com))
- Android Studio (for APK builds)
- ngrok account + fixed domain (for tunnel)

### 1. RAG server

```bash
cd onepiece-rag
pip install -r requirements.txt

# Create .env with your Groq key
echo "GROQ_API_KEY=your_key_here" > .env

# Scrape and index each universe (one-time)
python scrape_wiki.py --anime onepiece
python build_index_anime.py --anime onepiece
# repeat for naruto, bleach, aot, tokyoghoul, deathnote

# Start server
uvicorn server:app --host 0.0.0.0 --port 8000
```

### 2. Express BFF

```bash
cd onepiece-api
npm install

# Create .env
echo "MONGODB_URI=mongodb://localhost:27017/otakuai" >> .env
echo "SESSION_SECRET=change_me_in_prod" >> .env

npm start
```

### 3. Tunnel + APK

```powershell
# Start everything (FastAPI + Express + ngrok)
.\start-all.ps1

# Build and sign APK
.\build-apk.ps1
```

---

## Data

Each universe is scraped from its Fandom wiki using `scrape_wiki.py` (MediaWiki API) and indexed into a separate ChromaDB collection via `build_index_anime.py`.

Raw data files (`*_data.json`, `*_chroma_db/`) are gitignored due to size. Re-generate with:

```bash
python scrape_wiki.py --anime <name>
python build_index_anime.py --anime <name>
```

Death Note uses `--chunk-size 200` (smaller wiki, finer chunks improve retrieval).

---

## One-command start (Windows)

```powershell
powershell -ExecutionPolicy Bypass -File .\start-all.ps1
```

Kills old processes on ports 8000/3000, starts FastAPI + Express + ngrok, prints the public URL.
