import os

EMBEDDING_MODEL = "nomic-embed-text"
CHAT_MODEL      = "llama-3.3-70b-versatile"
GROQ_API_KEY    = os.environ.get("GROQ_API_KEY", "")
TOP_K           = 5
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
}

DEFAULT_UNIVERSE = "all"