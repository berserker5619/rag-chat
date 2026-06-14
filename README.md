# One Piece AI

An AI assistant that answers questions about the One Piece universe using a RAG pipeline and a ReAct reasoning agent — delivered as an Android app.

---

## What it does

**Chat mode** — ask any question about One Piece, get an answer grounded in wiki content.

**Agent mode** — watch the AI reason step by step: it decides what to search, searches the wiki, reads the results, and builds its answer live on screen.

```
User: Who is stronger, Kaido or Shanks?

THOUGHT: I need to look up both characters before comparing.
ACTION: lookup → Kaido
OBSERVATION: Kaido is known as the "Strongest Creature"...
ACTION: lookup → Shanks
OBSERVATION: Shanks is one of the Four Emperors...
FINAL ANSWER: Kaido edges out Shanks in raw power...
```

---

## Stack

| Layer | Tech |
|---|---|
| LLM | Llama 3.3 70B via Groq API (free tier) |
| Embeddings | nomic-embed-text via Ollama (local) |
| Vector DB | ChromaDB — 67,000+ chunks from One Piece wiki |
| Keyword search | BM25 (rank-bm25) |
| Reranker | cross-encoder/ms-marco-MiniLM-L-6-v2 |
| Backend | FastAPI (Python) + Express BFF (Node.js) |
| Frontend | Ionic Angular + Capacitor |
| Tunnel | Cloudflare Tunnel |

---

## Architecture

```
Android APK
    │ HTTPS
Cloudflare Tunnel
    │ :3000
Express BFF          ← session management, validation, SSE streaming
    │ :8000
FastAPI
    ├── Groq API     ← LLM (remote, free)
    ├── Ollama       ← embeddings (local)
    └── ChromaDB     ← vector store (local)
```

The agent uses two generic tools:
- `lookup(name)` — any named entity (character, ship, Devil Fruit, location…)
- `search_wiki(query)` — general concepts, rankings, events

Two tools cover the entire One Piece universe without needing a function for every entity type.

---

## Project Structure

```
onepiece-rag/       FastAPI server, ReAct agent, RAG pipeline
onepiece-api/       Express BFF (session, queue, SSE)
onepiece-app/       Ionic Angular app + Android project
start-all.ps1       Start all services + Cloudflare tunnel
build-apk.ps1       Full APK build pipeline
architecture.md     Detailed architecture docs
devlog.md           Chronological dev log
```

---

## Setup

### Prerequisites
- Python 3.10+
- Node.js 18+
- Ollama (with `nomic-embed-text` pulled)
- Groq API key (free at [console.groq.com](https://console.groq.com))
- Android Studio (for APK builds)

### 1. RAG server

```bash
cd onepiece-rag
pip install -r requirements.txt

# Create .env with your Groq key
echo "GROQ_API_KEY=your_key_here" > .env

# Build the vector index (one-time, needs onepiece_data.json)
python build_index.py

# Start server
python server.py
```

### 2. Express BFF

```bash
cd onepiece-api
npm install
npm start
```

### 3. Expose publicly (optional)

```bash
cloudflared tunnel --url http://localhost:3000
```

Update `onepiece-app/src/environments/environment.prod.ts` with the tunnel URL, then rebuild the APK.

### 4. Android APK

```powershell
# Windows — sets JAVA_HOME automatically
.\build-apk.ps1
```

---

## Data

The knowledge base is built from the [One Piece Wiki](https://onepiece.fandom.com) XML export:
- ~7,900 wiki pages
- ~67,000 text chunks (~400 words each)
- Hybrid retrieval: BM25 + vector search → RRF fusion → cross-encoder reranking

The raw data files (`onepiece_data.json`, `onepiece_chroma_db/`) are not included in this repo due to size. Run `build_index.py` to regenerate from your own wiki export.

---

## One-command start (Windows)

```powershell
powershell -ExecutionPolicy Bypass -File .\start-all.ps1
```

Kills old processes, starts all three services, launches the Cloudflare tunnel, and prints the public URL.
