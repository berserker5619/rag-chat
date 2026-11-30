"""Shared fixtures for omniverse-rag tests."""

import os
os.environ.setdefault("GROQ_API_KEY", "gsk_test_placeholder_not_real")

from unittest.mock import MagicMock
import pytest

import server
from continuity import ContinuityGraph


@pytest.fixture(autouse=True)
def reset_state():
    server.rate_limiter.clear()
    yield
    server.rate_limiter.clear()


@pytest.fixture
def mock_starwars_universe():
    """Fake Star Wars universe with both Canon and Legends chunks for Thrawn."""
    docs = [
        "In Star Wars Canon, Grand Admiral Thrawn was exiled to Peridea by Ezra Bridger.",
        "In Star Wars Legends, Grand Admiral Thrawn was assassinated by his bodyguard Rukh at Bilbringi.",
    ]
    ids = ["sw_0", "sw_1"]
    sources = ["Grand Admiral Thrawn", "Grand Admiral Thrawn/Legends"]
    continuities = ["canon", "legends"]

    col = MagicMock()

    def _query(**kwargs):
        where = kwargs.get("where") or {}
        cont = where.get("continuity")
        idxs = [i for i, c in enumerate(continuities) if cont is None or c == cont]
        return {
            "ids"      : [[ids[i] for i in idxs]],
            "documents": [[docs[i] for i in idxs]],
            "metadatas": [[{"source": sources[i], "continuity": continuities[i]} for i in idxs]],
            "distances": [[0.1] * len(idxs)],
        }

    col.query.side_effect = _query

    bm25 = MagicMock()
    bm25.get_scores.return_value = [0.9, 0.85]

    graph = ContinuityGraph()
    for s, c in zip(sources, continuities):
        graph.add(s, "starwars", c)

    ud = {
        "collection"       : col,
        "bm25_index"       : bm25,
        "bm25_docs"        : docs,
        "bm25_ids"         : ids,
        "bm25_sources"     : sources,
        "bm25_continuities": continuities,
        "chunk_count"      : 2,
        "display_name"     : "Star Wars",
        "continuities"     : ["canon", "legends"],
    }
    return ud, graph


def make_completion(text: str):
    choice = MagicMock()
    choice.message.content = text
    resp = MagicMock()
    resp.choices = [choice]
    return resp
