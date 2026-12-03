import os

EMBEDDING_MODEL = "nomic-embed-text"
CHAT_MODEL      = os.environ.get("CHAT_MODEL", "openai/gpt-oss-120b")
GROQ_API_KEY    = os.environ.get("GROQ_API_KEY", "")

# ── LLM backend selection ─────────────────────────────────────────────────────
# Default is Groq (cloud). Set LLM_BACKEND=ollama to run the chat model locally
# via Ollama's OpenAI-compatible endpoint — no cloud rate limits (useful for E2E
# tests / offline dev). Embeddings always run locally via Ollama regardless.
LLM_BACKEND       = os.environ.get("LLM_BACKEND", "groq").lower()
OLLAMA_BASE_URL   = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1")
OLLAMA_CHAT_MODEL = os.environ.get("OLLAMA_CHAT_MODEL", "llama3.2:3b")
DATABASE_URL      = os.environ.get("DATABASE_URL", "postgresql://omniverse:omniverse@localhost:5432/omniverse")
TOP_K           = 6      # final chunks handed to the LLM
RERANK_POOL     = 30     # candidates fed INTO the cross-encoder before cutting to TOP_K
CHUNK_SIZE      = 400
LOG_FILE        = "index_log.txt"
RETRY_FILE      = "failed_chunks.json"

# Legacy — kept so build_index.py and rag.py don't break
CHROMA_DIR      = "./onepiece_chroma_db"
COLLECTION_NAME = "onepiece"

SUPPORTED_UNIVERSES = {
    "onepiece": {
        "chroma_dir"  : "./onepiece_chroma_db",
        "collection"  : "onepiece",
        "data_file"   : "onepiece_data.json",
        "display_name": "One Piece",
    },
    "naruto": {
        "chroma_dir"  : "./naruto_chroma_db",
        "collection"  : "naruto",
        "data_file"   : "naruto_data.json",
        "display_name": "Naruto",
    },
    "bleach": {
        "chroma_dir"  : "./bleach_chroma_db",
        "collection"  : "bleach",
        "data_file"   : "bleach_data.json",
        "display_name": "Bleach",
    },
    "aot": {
        "chroma_dir"  : "./aot_chroma_db",
        "collection"  : "aot",
        "data_file"   : "aot_data.json",
        "display_name": "Attack on Titan",
    },
    "tokyoghoul": {
        "chroma_dir"  : "./tokyoghoul_chroma_db",
        "collection"  : "tokyoghoul",
        "data_file"   : "tokyoghoul_data.json",
        "display_name": "Tokyo Ghoul",
    },
    "deathnote": {
        "chroma_dir"  : "./deathnote_chroma_db",
        "collection"  : "deathnote",
        "data_file"   : "deathnote_data.json",
        "display_name": "Death Note",
    },
}

DEFAULT_UNIVERSE = "all"