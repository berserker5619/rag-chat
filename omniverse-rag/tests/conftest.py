"""Shared fixtures for omniverse-rag tests (PGStore-backed)."""

import os
import uuid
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

    def ping(self) -> bool:
        return True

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

    # Memory methods matching PGStore
    def _init_mem(self):
        if not hasattr(self, "_memories"):
            self._memories = []
            self._mem_seq = 0

    def search_memories(self, user_id, query_embedding=None, universe="all", limit=15):
        self._init_mem()
        out = [
            m for m in self._memories
            if m["user_id"] == user_id
            and m["valid_until"] is None
            and (universe == "all" or m["universe"] in ("all", universe))
        ]
        return out[:limit]

    def touch_memories(self, memory_ids):
        self._init_mem()
        for m in self._memories:
            if m["id"] in memory_ids:
                m["access_count"] += 1

    def add_memory(self, user_id, universe, memory_type, content, importance, embedding):
        self._init_mem()
        self._mem_seq += 1
        mid = str(uuid.uuid4())
        self._memories.append({
            "id": mid, "user_id": user_id, "universe": universe,
            "memory_type": memory_type, "content": content,
            "importance": importance, "embedding": embedding,
            "access_count": 0, "last_accessed": None,
            "valid_from": "2026-12-01T00:00:00Z", "valid_until": None,
            "similarity": 0.9,
        })
        return mid

    def close_memory(self, memory_id, user_id):
        self._init_mem()
        for m in self._memories:
            if m["id"] == memory_id and m["user_id"] == user_id and m["valid_until"] is None:
                m["valid_until"] = "2026-12-01T01:00:00Z"
                return True
        return False

    def clear_memories(self, user_id, universe=None):
        self._init_mem()
        n = 0
        for m in self._memories:
            if m["user_id"] == user_id and m["valid_until"] is None:
                if universe is None or m["universe"] == universe:
                    m["valid_until"] = "2026-12-01T01:00:00Z"
                    n += 1
        return n

    def list_memories(self, user_id, universe=None, include_inactive=False, limit=50):
        self._init_mem()
        return [
            m for m in self._memories
            if m["user_id"] == user_id
            and (include_inactive or m["valid_until"] is None)
            and (not universe or universe == "all" or m["universe"] in ("all", universe))
        ][:limit]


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
