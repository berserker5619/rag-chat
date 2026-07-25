import os

EMBEDDING_MODEL = "nomic-embed-text"
CHAT_MODEL      = "llama-3.3-70b-versatile"
GROQ_API_KEY    = os.environ.get("GROQ_API_KEY", "")

# ── LLM backend selection ─────────────────────────────────────────────────────
# Default is Groq (cloud). Set LLM_BACKEND=ollama to run the chat model locally
# via Ollama's OpenAI-compatible endpoint — no cloud rate limits. Embeddings
# always run locally via Ollama regardless.
LLM_BACKEND       = os.environ.get("LLM_BACKEND", "groq").lower()
OLLAMA_BASE_URL   = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1")
OLLAMA_CHAT_MODEL = os.environ.get("OLLAMA_CHAT_MODEL", "llama3.2:3b")

TOP_K           = 6      # final chunks handed to the LLM
RERANK_POOL     = 30     # candidates fed INTO the cross-encoder before cutting to TOP_K
CHUNK_SIZE      = 300
LOG_FILE        = "index_log.txt"

CHROMA_DIR      = "./wiki_chroma_db"
COLLECTION_NAME = "darkarchive"
DATA_FILE       = "wiki_data.json"
