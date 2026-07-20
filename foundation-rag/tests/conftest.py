"""
Shared fixtures for foundation-rag tests.

GROQ_API_KEY must be set before any server/agent imports so Groq() doesn't
raise at module load time.  Setting it here at the top of conftest.py (which
pytest processes before any test-module imports) is the right place to do it.
"""

import os
os.environ.setdefault("GROQ_API_KEY", "gsk_test_placeholder_not_real")

import pytest
import time
import server


@pytest.fixture(autouse=True)
def reset_rate_limiter():
    server.rate_limiter.clear()
    yield
    server.rate_limiter.clear()


@pytest.fixture
def mock_collection():
    from unittest.mock import MagicMock
    col = MagicMock()
    col.count.return_value = 500
    col.query.return_value = {
        "documents": [["Ted Bundy operated across several US states."]],
        "metadatas": [[{"source": "Wikipedia/Ted_Bundy"}]],
        "distances": [[0.1]],
    }
    return col


@pytest.fixture
def mock_bm25():
    from unittest.mock import MagicMock
    bm25 = MagicMock()
    bm25.get_scores.return_value = [0.9, 0.5, 0.0]
    return bm25


def make_groq_response(text: str):
    from unittest.mock import MagicMock
    choice = MagicMock()
    choice.message.content = text
    resp = MagicMock()
    resp.choices = [choice]
    return resp
