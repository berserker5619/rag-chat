"""Shared fixtures for omniverse-rag tests (PGStore-backed)."""

import os
os.environ.setdefault("GROQ_API_KEY", "gsk_test_placeholder_not_real")

from unittest.mock import MagicMock
import pytest

import server
from continuity import ContinuityGraph, continuity_label


class FakePGStore:
    """In-memory test double matching PGStore's interface so tests run without Docker."""

    def __init__(self):
        self.rows = [
            {
                "id": "sw_0", "universe": "starwars", "continuity": "canon",
                "source": "Grand Admiral Thrawn",
                "text": "In Star Wars Canon, Grand Admiral Thrawn was exiled to Peridea by Ezra Bridger.",
            },
            {
                "id": "sw_1", "universe": "starwars", "continuity": "legends",
                "source": "Grand Admiral Thrawn/Legends",
                "text": "In Star Wars Legends, Grand Admiral Thrawn was assassinated by his bodyguard Rukh at Bilbringi.",
            },
        ]
        self.graph = ContinuityGraph()
        for r in self.rows:
            self.graph.add(r["source"], r["universe"], r["continuity"])

    def stats(self):
        return {
            "universes"       : {"starwars": {"chunks": len(self.rows), "embedded": len(self.rows), "continuities": ["canon", "legends"]}},
            "total_chunks"    : len(self.rows),
            "embedded_chunks" : len(self.rows),
            "continuity_graph": self.graph.stats(),
        }

    def continuities_for(self, entity, universe=None):
        return self.graph.continuities_for(entity, universe=universe)

    def colliding_entities(self, universe=None, limit=100):
        return self.graph.colliding_entities(universe=universe)[:limit]

    def plan_retrieval(self, question, universe="all", allowed_continuities=None):
        return self.graph.plan_retrieval(question, universe=universe, allowed_continuities=allowed_continuities)

    def hybrid_search(self, query, query_embedding=None, universe="all", continuity=None, pool_size=30):
        matched = [
            r for r in self.rows
            if (universe in (None, "all") or r["universe"] == universe)
            and (continuity is None or r["continuity"] == continuity)
        ]
        docs = [r["text"] for r in matched[:pool_size]]
        srcs = [f"[{continuity_label(r['continuity'])}] {r['source']}" for r in matched[:pool_size]]
        return docs, srcs


@pytest.fixture(autouse=True)
def reset_state():
    server.rate_limiter.clear()
    yield
    server.rate_limiter.clear()


@pytest.fixture
def fake_pg_store():
    return FakePGStore()


def make_completion(text: str):
    choice = MagicMock()
    choice.message.content = text
    resp = MagicMock()
    resp.choices = [choice]
    return resp
