import logging
import os

logger = logging.getLogger(__name__)

EMBEDDING_MODEL = "nomic-embed-text"
CHAT_MODEL      = os.environ.get("CHAT_MODEL", "openai/gpt-oss-120b")
GROQ_API_KEY    = os.environ.get("GROQ_API_KEY", "")

LLM_BACKEND       = os.environ.get("LLM_BACKEND", "groq").lower()
OLLAMA_BASE_URL   = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1")
OLLAMA_CHAT_MODEL = os.environ.get("OLLAMA_CHAT_MODEL", "llama3.2:3b")
if "DATABASE_URL" not in os.environ:
    logger.warning(
        "DATABASE_URL is not set in environment; using default local Postgres credentials. "
        "Set DATABASE_URL in your environment or .env file."
    )
DATABASE_URL      = os.environ.get("DATABASE_URL", "postgresql://omniverse:omniverse@localhost:5432/omniverse")

TOP_K       = 6    # final chunks handed to the LLM per retrieval slice
RERANK_POOL = 30   # candidates fed into cross-encoder before cutting to TOP_K
CHUNK_SIZE  = 400
LOG_FILE    = "index_log.txt"

SUPPORTED_UNIVERSES = {
    "starwars": {
        "chroma_dir"  : "./starwars_chroma_db",
        "collection"  : "starwars",
        "data_file"   : "starwars_data.json",
        "display_name": "Star Wars",
        "wiki_domain" : "starwars.fandom.com",
        "continuities": ["canon", "legends"],
    },
    "marvel": {
        "chroma_dir"  : "./marvel_chroma_db",
        "collection"  : "marvel",
        "data_file"   : "marvel_data.json",
        "display_name": "Marvel",
        "wiki_domain" : "marvel.fandom.com",
        "continuities": ["earth-616", "mcu", "ultimate"],
    },
    "dc": {
        "chroma_dir"  : "./dc_chroma_db",
        "collection"  : "dc",
        "data_file"   : "dc_data.json",
        "display_name": "DC",
        "wiki_domain" : "dc.fandom.com",
        "continuities": ["prime-earth", "elseworlds"],
    },
}

DEFAULT_UNIVERSE = "all"
