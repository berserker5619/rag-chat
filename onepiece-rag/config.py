import os

EMBEDDING_MODEL = "nomic-embed-text"
CHAT_MODEL      = "llama-3.3-70b-versatile"
GROQ_API_KEY    = os.environ.get("GROQ_API_KEY", "")
CHROMA_DIR      = "./onepiece_chroma_db"
COLLECTION_NAME = "onepiece"
TOP_K           = 5
CHUNK_SIZE      = 400
LOG_FILE        = "index_log.txt"
RETRY_FILE      = "failed_chunks.json"