"""
Shared configuration for the unified multi-persona RAG service.
"""

import logging
import os

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

EMBEDDING_MODEL = "nomic-embed-text"
CHAT_MODEL      = os.environ.get("CHAT_MODEL", "openai/gpt-oss-120b")
MEMORY_MODEL    = os.environ.get("MEMORY_MODEL", CHAT_MODEL)
GROQ_API_KEY    = os.environ.get("GROQ_API_KEY", "")

LLM_BACKEND       = os.environ.get("LLM_BACKEND", "groq").lower()
OLLAMA_BASE_URL   = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1")
OLLAMA_CHAT_MODEL = os.environ.get("OLLAMA_CHAT_MODEL", "llama3.2:3b")

if "DATABASE_URL" not in os.environ:
    logger.warning(
        "DATABASE_URL is not set in environment; using default local Postgres credentials. "
        "Set DATABASE_URL in your environment or .env file."
    )
DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://omniverse:omniverse@localhost:5432/omniverse",
)

TOP_K       = 6    # final chunks handed to the LLM per retrieval slice
RERANK_POOL = 30   # candidates fed into cross-encoder before cutting to TOP_K
CHUNK_SIZE  = 400

INTERNAL_API_TOKEN = os.environ.get("INTERNAL_API_TOKEN", "")
CORS_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "CORS_ORIGINS",
        "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173,http://127.0.0.1:3000",
    ).split(",")
    if origin.strip()
]

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8000"))
