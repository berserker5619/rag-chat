import os

EMBEDDING_MODEL = "nomic-embed-text"
CHAT_MODEL      = "llama-3.3-70b-versatile"
GROQ_API_KEY    = os.environ.get("GROQ_API_KEY", "")
TOP_K           = 6
CHUNK_SIZE      = 300
LOG_FILE        = "index_log.txt"

CHROMA_DIR      = "./wiki_chroma_db"
COLLECTION_NAME = "darkarchive"
DATA_FILE       = "wiki_data.json"
