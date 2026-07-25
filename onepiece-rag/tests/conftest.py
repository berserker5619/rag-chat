"""
Shared fixtures for onepiece-rag (OtakuAI) tests.

GROQ_API_KEY must be set before `import server` so Groq() doesn't raise at
module load time. conftest.py is processed before any test-module imports,
so setting it here is the right place.
"""

import os
os.environ.setdefault("GROQ_API_KEY", "gsk_test_placeholder_not_real")

from unittest.mock import MagicMock

import pytest
import server


@pytest.fixture(autouse=True)
def reset_rate_limiter():
    server.rate_limiter.clear()
    yield
    server.rate_limiter.clear()


@pytest.fixture
def mock_universe():
    """One fake universe dict shaped exactly like an entry in server.universes."""
    col = MagicMock()
    col.query.return_value = {
        "ids":       [["id0", "id1"]],
        "documents": [["Luffy is captain of the Straw Hats.",
                       "Zoro is the swordsman of the crew."]],
        "metadatas": [[{"source": "Monkey D. Luffy"},
                       {"source": "Roronoa Zoro"}]],
        "distances": [[0.1, 0.2]],
    }
    bm25 = MagicMock()
    bm25.get_scores.return_value = [0.9, 0.4]
    return {
        "collection":   col,
        "bm25_index":   bm25,
        "bm25_docs":    ["Luffy is captain of the Straw Hats.",
                         "Zoro is the swordsman of the crew."],
        "bm25_ids":     ["id0", "id1"],
        "bm25_sources": ["Monkey D. Luffy", "Roronoa Zoro"],
        "chunk_count":  2,
        "display_name": "One Piece",
    }


def make_response(text: str):
    """Build a fake OpenAI/Groq chat-completion response object."""
    choice = MagicMock()
    choice.message.content = text
    resp = MagicMock()
    resp.choices = [choice]
    return resp
