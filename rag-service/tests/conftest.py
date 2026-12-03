"""
Shared pytest fixtures and fakes for the unified multi-persona RAG service.
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Callable, Optional

import pytest
from fastapi.testclient import TestClient

_RAG_SERVICE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _RAG_SERVICE_DIR not in sys.path:
    sys.path.insert(0, _RAG_SERVICE_DIR)

_RAG_CORE_DIR = os.path.join(_RAG_SERVICE_DIR, "..", "rag-core")
if _RAG_CORE_DIR not in sys.path:
    sys.path.insert(0, _RAG_CORE_DIR)

from rag_core import LLMClients  # noqa: E402
from store import _PersonaMemoryAdapter, _normalize_entity  # noqa: E402


# ── Fake CrossEncoder ─────────────────────────────────────────────────────────


class FakeCrossEncoder:
    def __init__(self) -> None:
        self.calls: list[list[list[str]]] = []

    def predict(self, pairs: list[list[str]]) -> list[float]:
        self.calls.append(pairs)
        # Prefer chunks whose text overlaps more tokens with the query
        scores: list[float] = []
        for idx, (q, c) in enumerate(pairs):
            q_words = set(q.lower().split())
            c_words = set(c.lower().split())
            overlap = len(q_words & c_words)
            scores.append(float(overlap) + (len(pairs) - idx) * 0.01)
        return scores


# ── Fake LLM Client & Stream ──────────────────────────────────────────────────


class FakeStream:
    def __init__(self, tokens: list[str]) -> None:
        self._tokens = list(tokens)
        self.closed = False

    def __iter__(self):
        for tok in self._tokens:
            if self.closed:
                break
            yield SimpleNamespace(
                choices=[SimpleNamespace(delta=SimpleNamespace(content=tok))]
            )

    def close(self) -> None:
        self.closed = True


class FakeCompletions:
    def __init__(self, handler: Callable[..., Any]) -> None:
        self._handler = handler
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return self._handler(**kwargs)


class FakeLLMClient:
    def __init__(
        self,
        response_text: str = "Mocked answer from primary LLM.",
        stream_tokens: Optional[list[str]] = None,
        handler: Optional[Callable[..., Any]] = None,
    ) -> None:
        self.response_text = response_text
        self.stream_tokens = stream_tokens or ["Mocked ", "streamed ", "answer."]
        self._custom_handler = handler
        self.completions = FakeCompletions(self._dispatch)
        self.chat = SimpleNamespace(completions=self.completions)

    def _dispatch(self, **kwargs: Any) -> Any:
        if self._custom_handler is not None:
            return self._custom_handler(**kwargs)
        if kwargs.get("stream"):
            return FakeStream(self.stream_tokens)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self.response_text))]
        )


# ── Fake PGVectorStore (strictly persona-scoped) ──────────────────────────────


class FakePGVectorStore:
    """In-memory implementation of PGVectorStore with strict per-persona isolation."""

    def __init__(self, dsn: str = "postgresql://fake/test") -> None:
        self.dsn = dsn
        self.database_url = dsn
        self._open = True
        self.ping_calls = 0
        self.stats_calls = 0
        self.hybrid_calls: list[dict[str, Any]] = []
        self.chunks: list[dict[str, Any]] = []
        self.entities: list[dict[str, Any]] = []
        self.memories: list[dict[str, Any]] = []
        self._seed_default_data()

    def _seed_default_data(self) -> None:
        self.chunks = [
            # Omniverse — Star Wars Canon & Legends (Thrawn collision)
            {
                "id": "omni-1",
                "persona": "omniverse",
                "source": "Grand Admiral Thrawn",
                "universe": "starwars",
                "continuity": "canon",
                "text": "In Star Wars Canon, Grand Admiral Thrawn is a Chiss officer serving the Galactic Empire and exiled to Peridea.",
            },
            {
                "id": "omni-2",
                "persona": "omniverse",
                "source": "Grand Admiral Thrawn/Legends",
                "universe": "starwars",
                "continuity": "legends",
                "text": "In Star Wars Legends, Grand Admiral Thrawn led the Imperial remnant five years after Endor and was assassinated by Rukh.",
            },
            {
                "id": "omni-3",
                "persona": "omniverse",
                "source": "Peter Parker (Earth-616)",
                "universe": "marvel",
                "continuity": "earth-616",
                "text": "Peter Parker of Earth-616 is Spider-Man in the main Marvel Comics continuity.",
            },
            # OtakuAI
            {
                "id": "otaku-1",
                "persona": "otakuai",
                "source": "Monkey D. Luffy",
                "universe": "onepiece",
                "continuity": "default",
                "text": "Monkey D. Luffy is the captain of the Straw Hat Pirates who ate the Gomu Gomu no Mi and awakened Gear 5.",
            },
            {
                "id": "otaku-2",
                "persona": "otakuai",
                "source": "Naruto Uzumaki",
                "universe": "naruto",
                "continuity": "default",
                "text": "Naruto Uzumaki is the Seventh Hokage of Konohagakure and jinchuriki of Kurama.",
            },
            # Dark Archive
            {
                "id": "dark-1",
                "persona": "darkarchive",
                "source": "Heaven's Gate",
                "universe": "darkarchive",
                "continuity": "default",
                "text": "Heaven's Gate was an American new religious movement founded in 1974 by Marshall Applewhite and Bonnie Nettles.",
            },
        ]
        self.entities = [
            {
                "persona": "omniverse",
                "norm_key": "grand admiral thrawn",
                "display_name": "Grand Admiral Thrawn",
                "universe": "starwars",
                "continuity": "canon",
            },
            {
                "persona": "omniverse",
                "norm_key": "grand admiral thrawn",
                "display_name": "Grand Admiral Thrawn",
                "universe": "starwars",
                "continuity": "legends",
            },
            {
                "persona": "omniverse",
                "norm_key": "peter parker",
                "display_name": "Peter Parker",
                "universe": "marvel",
                "continuity": "earth-616",
            },
            {
                "persona": "otakuai",
                "norm_key": "monkey d. luffy",
                "display_name": "Monkey D. Luffy",
                "universe": "onepiece",
                "continuity": "default",
            },
        ]

    # ── Lifecycle ──

    def open(self) -> None:
        self._open = True

    def close(self) -> None:
        self._open = False

    @property
    def is_open(self) -> bool:
        return self._open

    def ensure_schema(self, schema_path: Optional[str] = None) -> None:
        return None

    def ping(self) -> bool:
        self.ping_calls += 1
        return self._open

    # ── Retrieval ──

    def hybrid_search(
        self,
        persona: str,
        query: str,
        query_embedding: Optional[list[float]] = None,
        universe: str = "all",
        continuity: Optional[str] = None,
        pool_size: int = 30,
    ) -> list[dict]:
        self.hybrid_calls.append(
            {
                "persona": persona,
                "query": query,
                "universe": universe,
                "continuity": continuity,
            }
        )
        if not self._open:
            return []
        q_terms = {w.strip(".,?!").lower() for w in query.split() if len(w) > 1}
        matched: list[dict] = []
        for row in self.chunks:
            if row["persona"] != persona:
                continue
            if universe and universe != "all" and row["universe"] != universe:
                continue
            if continuity and row["continuity"] != continuity:
                continue
            hay = f"{row['source']} {row['text']}".lower()
            overlap = sum(1 for t in q_terms if t in hay)
            matched.append(
                {
                    "id": row["id"],
                    "text": row["text"],
                    "source": row["source"],
                    "title": row["source"],
                    "universe": row["universe"],
                    "continuity": row["continuity"],
                    "score": float(overlap) + 0.1,
                }
            )
        matched.sort(key=lambda r: r["score"], reverse=True)
        return matched[:pool_size]

    def lookup_entity(
        self,
        persona: str,
        entity_name: str,
        continuity: Optional[str] = None,
        universe: str = "all",
        limit: int = 20,
    ) -> list[dict]:
        if not self._open or not entity_name.strip():
            return []
        cleaned = entity_name.strip().lower()
        exact: list[dict] = []
        partial: list[dict] = []
        for row in self.chunks:
            if row["persona"] != persona:
                continue
            if universe and universe != "all" and row["universe"] != universe:
                continue
            if continuity and row["continuity"] != continuity:
                continue
            src = row["source"].lower()
            item = {
                "id": row["id"],
                "source": row["source"],
                "title": row["source"],
                "universe": row["universe"],
                "continuity": row["continuity"],
                "text": row["text"],
            }
            if src == cleaned:
                exact.append(item)
            elif cleaned in src:
                partial.append(item)
        return (exact or partial)[:limit]

    def entity_continuities(
        self,
        persona: str,
        entity_name: str,
        universe: Optional[str] = None,
    ) -> list[str]:
        if not self._open:
            return []
        key = _normalize_entity(entity_name).lower()
        if not key:
            return []
        uni_filter = None if (not universe or universe == "all") else universe
        exact: set[str] = set()
        partial: set[str] = set()
        for e in self.entities:
            if e["persona"] != persona:
                continue
            if uni_filter and e["universe"] != uni_filter:
                continue
            if e["norm_key"] == key:
                exact.add(e["continuity"])
            elif key in e["norm_key"] or e["norm_key"] in key:
                partial.add(e["continuity"])
        return sorted(exact or partial)

    def list_collisions(
        self,
        persona: str,
        limit: int = 100,
        universe: Optional[str] = None,
    ) -> list[dict]:
        if not self._open:
            return []
        uni_filter = None if (not universe or universe == "all") else universe
        grouped: dict[str, dict[str, Any]] = {}
        for e in self.entities:
            if e["persona"] != persona:
                continue
            if uni_filter and e["universe"] != uni_filter:
                continue
            slot = grouped.setdefault(
                e["norm_key"], {"entity": e["display_name"], "continuities": set()}
            )
            slot["continuities"].add(e["continuity"])
        out = [
            {"entity": v["entity"], "continuities": sorted(v["continuities"])}
            for v in grouped.values()
            if len(v["continuities"]) >= 2
        ]
        out.sort(key=lambda x: x["entity"])
        return out[:limit]

    def stats(self, persona: Optional[str] = None, force_refresh: bool = False) -> dict:
        self.stats_calls += 1
        universes: dict[str, dict[str, Any]] = {}
        total = 0
        for row in self.chunks:
            if persona and row["persona"] != persona:
                continue
            total += 1
            uni = universes.setdefault(
                row["universe"], {"chunks": 0, "embedded": 0, "continuities": set()}
            )
            uni["chunks"] += 1
            uni["embedded"] += 1
            uni["continuities"].add(row["continuity"])
        for u in universes.values():
            u["continuities"] = sorted(u["continuities"])

        ents = [e for e in self.entities if not persona or e["persona"] == persona]
        norm_keys = {(e["persona"], e["norm_key"]) for e in ents}
        collisions = self.list_collisions(persona) if persona else []
        return {
            "persona": persona,
            "universes": universes,
            "total_chunks": total,
            "embedded_chunks": total,
            "continuity_graph": {
                "total_entities": len(norm_keys),
                "colliding_entities": len(collisions),
            },
        }

    # ── Bi-Temporal User Memory (strictly persona-scoped) ──

    def memory_store_for(self, persona: str) -> _PersonaMemoryAdapter:
        return _PersonaMemoryAdapter(self, persona)

    def search_memories(
        self,
        persona: str,
        user_id: str,
        query_embedding: Optional[list[float]],
        universe: str = "all",
        limit: int = 15,
    ) -> list[dict]:
        if not self._open or not user_id:
            return []
        uni = universe or "all"
        out: list[dict] = []
        for m in self.memories:
            if m["persona"] != persona or m["user_id"] != user_id:
                continue
            if m["valid_until"] is not None:
                continue
            if not (uni == "all" or m["universe"] == "all" or m["universe"] == uni):
                continue
            out.append(
                {
                    "id": m["id"],
                    "universe": m["universe"],
                    "memory_type": m["memory_type"],
                    "content": m["content"],
                    "importance": float(m["importance"]),
                    "access_count": int(m["access_count"]),
                    "last_accessed": m["last_accessed"],
                    "valid_from": m["valid_from"],
                    "similarity": 0.9 if query_embedding is not None else 0.5,
                }
            )
        return out[:limit]

    def touch_memories(self, persona: str, memory_ids: list[str]) -> None:
        now = datetime.now(timezone.utc)
        for m in self.memories:
            if m["persona"] == persona and m["id"] in memory_ids:
                m["access_count"] += 1
                m["last_accessed"] = now

    def add_memory(
        self,
        persona: str,
        user_id: str,
        universe: str,
        memory_type: str,
        content: str,
        importance: float,
        embedding: Optional[list[float]],
    ) -> Optional[str]:
        if not self._open or not user_id or not content.strip():
            return None
        now = datetime.now(timezone.utc)
        mid = str(uuid.uuid4())
        self.memories.append(
            {
                "id": mid,
                "persona": persona,
                "user_id": user_id,
                "universe": universe or "all",
                "memory_type": memory_type or "fact",
                "content": content.strip(),
                "importance": float(importance),
                "access_count": 0,
                "last_accessed": now,
                "valid_from": now,
                "valid_until": None,
                "embedding": embedding,
            }
        )
        return mid

    def supersede_memory(
        self,
        persona: str,
        old_memory_id: str,
        user_id: str,
        universe: str,
        memory_type: str,
        content: str,
        importance: float,
        embedding: Optional[list[float]],
    ) -> Optional[str]:
        if old_memory_id:
            self.close_memory(persona, old_memory_id, user_id)
        return self.add_memory(
            persona, user_id, universe, memory_type, content, importance, embedding
        )

    def close_memory(self, persona: str, memory_id: str, user_id: str) -> bool:
        for m in self.memories:
            if (
                m["persona"] == persona
                and m["id"] == memory_id
                and m["user_id"] == user_id
                and m["valid_until"] is None
            ):
                m["valid_until"] = datetime.now(timezone.utc)
                return True
        return False

    def clear_memories(
        self,
        persona: str,
        user_id: str,
        universe: Optional[str] = None,
    ) -> int:
        count = 0
        now = datetime.now(timezone.utc)
        for m in self.memories:
            if m["persona"] != persona or m["user_id"] != user_id or m["valid_until"] is not None:
                continue
            if universe and m["universe"] != universe:
                continue
            m["valid_until"] = now
            count += 1
        return count

    def list_memories(
        self,
        persona: str,
        user_id: str,
        universe: Optional[str] = None,
        include_inactive: bool = False,
        limit: int = 50,
    ) -> list[dict]:
        out: list[dict] = []
        for m in self.memories:
            if m["persona"] != persona or m["user_id"] != user_id:
                continue
            if not include_inactive and m["valid_until"] is not None:
                continue
            if universe and universe != "all" and m["universe"] not in ("all", universe):
                continue
            out.append(
                {
                    "id": m["id"],
                    "universe": m["universe"],
                    "memory_type": m["memory_type"],
                    "content": m["content"],
                    "importance": float(m["importance"]),
                    "access_count": int(m["access_count"]),
                    "last_accessed": m["last_accessed"].isoformat() if m["last_accessed"] else None,
                    "valid_from": m["valid_from"].isoformat() if m["valid_from"] else None,
                    "valid_until": m["valid_until"].isoformat() if m["valid_until"] else None,
                }
            )
        return out[:limit]


# ── Pytest Fixtures ───────────────────────────────────────────────────────────


@pytest.fixture
def fake_store() -> FakePGVectorStore:
    return FakePGVectorStore()


@pytest.fixture
def fake_reranker() -> FakeCrossEncoder:
    return FakeCrossEncoder()


@pytest.fixture
def fake_primary_llm() -> FakeLLMClient:
    return FakeLLMClient(
        response_text="Primary answer grounded in retrieved evidence.",
        stream_tokens=["Primary ", "streamed ", "answer."],
    )


@pytest.fixture
def fake_fallback_llm() -> FakeLLMClient:
    return FakeLLMClient(
        response_text="Fallback Ollama answer.",
        stream_tokens=["Fallback ", "Ollama ", "stream."],
    )


@pytest.fixture
def fake_llm_clients(
    fake_primary_llm: FakeLLMClient,
    fake_fallback_llm: FakeLLMClient,
) -> LLMClients:
    return LLMClients(
        client=fake_primary_llm,
        chat_model="fake-groq-model",
        fallback_client=fake_fallback_llm,
        fallback_model="fake-ollama-model",
    )


@pytest.fixture
def client(
    monkeypatch: pytest.MonkeyPatch,
    fake_store: FakePGVectorStore,
    fake_reranker: FakeCrossEncoder,
    fake_llm_clients: LLMClients,
):
    import server

    monkeypatch.setattr(server, "store", fake_store)
    monkeypatch.setattr(server, "reranker", fake_reranker)
    monkeypatch.setattr(server, "llm_clients", fake_llm_clients)
    monkeypatch.setattr(server, "INTERNAL_API_TOKEN", "")
    monkeypatch.setattr(server, "_embed_query", lambda text: [0.1] * 8)
    monkeypatch.setattr(server, "RATE_LIMIT_REQUESTS", 10)
    server.rate_limiter.clear()

    with TestClient(server.app) as tc:
        yield tc

    server.rate_limiter.clear()
