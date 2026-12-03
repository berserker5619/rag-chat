"""
Route-level tests for the unified multi-persona FastAPI server (`server.py`).
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace

import groq
import httpx
import pytest


def _parse_sse(body: str) -> list[dict]:
    events: list[dict] = []
    for line in body.splitlines():
        if line.startswith("data: "):
            events.append(json.loads(line[6:]))
    return events


# ── Health & Persona Resolution ───────────────────────────────────────────────


def test_global_health(client, fake_store):
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["db"] is True
    assert set(data["personas"]) == {"omniverse", "otakuai", "darkarchive"}
    assert fake_store.ping_calls >= 1


@pytest.mark.parametrize("persona", ["omniverse", "otakuai", "darkarchive"])
def test_persona_health_uses_ping_not_stats(client, fake_store, persona):
    before_ping = fake_store.ping_calls
    before_stats = fake_store.stats_calls
    resp = client.get(f"/{persona}/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["persona"] == persona
    assert data["db"] is True
    assert fake_store.ping_calls == before_ping + 1
    assert fake_store.stats_calls == before_stats


def test_unknown_persona_returns_404(client):
    for path in (
        "/unknown/health",
        "/unknown/stats",
        "/unknown/continuities",
        "/unknown/memories?user_id=u1",
    ):
        assert client.get(path).status_code == 404

    assert client.post("/unknown/chat", json={"question": "Who is Luffy?"}).status_code == 404
    assert client.post("/unknown/agent", json={"question": "Who is Luffy?"}).status_code == 404


def test_persona_health_deep(client, fake_store):
    resp = client.get("/omniverse/health/deep")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["persona"] == "omniverse"
    assert data["rag"] is True
    assert data["llm"] is True
    assert data["reranker"] is True


def test_persona_health_deep_requires_internal_token(client, monkeypatch):
    import server

    monkeypatch.setattr(server, "INTERNAL_API_TOKEN", "deep-secret")

    assert client.get("/omniverse/health/deep").status_code == 401
    assert (
        client.get(
            "/omniverse/health/deep",
            headers={"X-Internal-Token": "wrong-token"},
        ).status_code
        == 401
    )
    ok = client.get(
        "/omniverse/health/deep",
        headers={"X-Internal-Token": "deep-secret"},
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "ok"


# ── Stats & Continuities ──────────────────────────────────────────────────────


@pytest.mark.parametrize("persona", ["omniverse", "otakuai", "darkarchive"])
def test_persona_stats(client, persona):
    resp = client.get(f"/{persona}/stats")
    assert resp.status_code == 200
    data = resp.json()
    assert data["persona"] == persona
    assert data["total_chunks"] >= 1
    assert data["storage"] == "postgresql+pgvector"


def test_continuities_omniverse_and_non_continuity_personas(client):
    omni = client.get("/omniverse/continuities?limit=10")
    assert omni.status_code == 200
    data = omni.json()
    assert len(data["collisions"]) == 1
    assert data["collisions"][0]["entity"] == "Grand Admiral Thrawn"
    assert data["collisions"][0]["continuities"] == ["canon", "legends"]

    for p in ("otakuai", "darkarchive"):
        r = client.get(f"/{p}/continuities")
        assert r.status_code == 200
        assert r.json() == {"collisions": []}


@pytest.mark.parametrize("bad_limit", [-1, 0, 501])
def test_continuities_limit_validation(client, bad_limit):
    resp = client.get(f"/omniverse/continuities?limit={bad_limit}")
    assert resp.status_code == 422


# ── Auth & Rate Limiting ──────────────────────────────────────────────────────


def test_internal_token_auth(client, monkeypatch):
    import server

    monkeypatch.setattr(server, "INTERNAL_API_TOKEN", "super-secret-token")

    # Missing or wrong token -> 401
    assert client.get("/omniverse/memories?user_id=u1").status_code == 401
    assert (
        client.get(
            "/omniverse/memories?user_id=u1",
            headers={"X-Internal-Token": "wrong"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/omniverse/chat",
            json={"question": "Who is Thrawn?"},
        ).status_code
        == 401
    )

    # Correct token -> 200
    ok = client.get(
        "/omniverse/memories?user_id=u1",
        headers={"X-Internal-Token": "super-secret-token"},
    )
    assert ok.status_code == 200


def test_rate_limit_returns_429(client, monkeypatch):
    import server

    monkeypatch.setattr(server, "RATE_LIMIT_REQUESTS", 2)
    server.rate_limiter.clear()

    assert client.get("/omniverse/memories?user_id=ratelimited").status_code == 200
    assert client.get("/omniverse/memories?user_id=ratelimited").status_code == 200
    assert client.get("/omniverse/memories?user_id=ratelimited").status_code == 429


# ── Chat & Streaming Chat ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("persona", "universe", "question"),
    [
        ("omniverse", "starwars", "Compare Grand Admiral Thrawn in Canon vs Legends"),
        ("otakuai", "onepiece", "Who is Monkey D. Luffy?"),
        ("darkarchive", "darkarchive", "What was Heaven's Gate?"),
    ],
)
def test_chat_all_personas(client, fake_store, persona, universe, question):
    resp = client.post(
        f"/{persona}/chat",
        json={"question": question, "universe": universe},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["persona"] == persona
    assert data["answer"] == "Primary answer grounded in retrieved evidence."
    assert len(data["sources"]) >= 1
    if persona == "omniverse":
        assert data["retrieval_plan"]["mode"] == "dialectic"
        assert set(data["retrieval_plan"]["continuities"]) == {"canon", "legends"}


def test_chat_invalid_universe_returns_422(client):
    resp = client.post(
        "/omniverse/chat",
        json={"question": "Who is Luffy?", "universe": "onepiece"},
    )
    assert resp.status_code == 422


@pytest.mark.parametrize(
    "payload",
    [
        {"question": "What was Heaven's Gate?"},
        {"question": "What was Heaven's Gate?", "universe": "all"},
    ],
)
def test_darkarchive_chat_universe_normalization(client, payload):
    resp = client.post("/darkarchive/chat", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["persona"] == "darkarchive"
    assert data["answer"] == "Primary answer grounded in retrieved evidence."
    assert len(data["sources"]) >= 1


def test_chat_stream_sse(client):
    resp = client.post(
        "/otakuai/chat/stream",
        json={"question": "Who is Monkey D. Luffy?", "universe": "onepiece"},
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    events = _parse_sse(resp.text)
    types = [e["type"] for e in events]
    assert types[0] == "sources"
    assert "token" in types
    assert types[-1] == "done"
    text = "".join(e["token"] for e in events if e["type"] == "token")
    assert text == "Primary streamed answer."


def test_chat_groq_api_error_falls_back_to_ollama(client, fake_llm_clients):
    def failing_primary(**kwargs):
        req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        raise groq.APIError("Groq 503 outage", request=req, body=None)

    fake_llm_clients.client._custom_handler = failing_primary

    resp = client.post(
        "/omniverse/chat",
        json={"question": "Tell me about Peter Parker", "universe": "marvel"},
    )
    assert resp.status_code == 200
    assert resp.json()["answer"] == "Fallback Ollama answer."


# ── Agent & Streaming Agent ───────────────────────────────────────────────────


def test_agent_and_agent_stream(client, fake_llm_clients):
    turn = {"n": 0}

    def agent_handler(**kwargs):
        if kwargs.get("stream"):
            from tests.conftest import FakeStream

            return FakeStream(["Final ", "synthesized ", "briefing."])
        turn["n"] += 1
        if turn["n"] == 1:
            content = "THOUGHT: Look up Luffy.\nACTION: lookup(Monkey D. Luffy)"
        else:
            content = "THOUGHT: Enough evidence.\nFINAL_ANSWER: Luffy is the captain of the Straw Hat Pirates."
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
        )

    fake_llm_clients.client._custom_handler = agent_handler

    resp = client.post(
        "/otakuai/agent",
        json={"question": "Who is Monkey D. Luffy?", "universe": "onepiece"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["persona"] == "otakuai"
    assert "Straw Hat" in data["answer"]
    assert any(s["type"] == "action" and s["tool"] == "lookup" for s in data["steps"])

    # Now test streaming agent
    turn["n"] = 0
    sresp = client.post(
        "/otakuai/agent/stream",
        json={"question": "Who is Monkey D. Luffy?", "universe": "onepiece"},
    )
    assert sresp.status_code == 200
    events = _parse_sse(sresp.text)
    types = [e["type"] for e in events]
    assert "thought" in types
    assert "action" in types
    assert "observation" in types
    assert "final_answer" in types
    assert "sources" in types
    assert types[-1] == "done"


def test_agent_stream_synthesized_answer_tokens(client, fake_llm_clients):
    """Exercise /agent/stream when run_agent hits max_searches and streams synthesis tokens."""
    from tests.conftest import FakeStream

    turn = {"n": 0}

    def synth_handler(**kwargs):
        if kwargs.get("stream"):
            return FakeStream(["Synthesized ", "streamed ", "answer."])
        turn["n"] += 1
        if turn["n"] == 1:
            content = "THOUGHT: Look up Luffy.\nACTION: lookup(Monkey D. Luffy)"
        else:
            content = "THOUGHT: Also search wiki.\nACTION: search_wiki(Straw Hat Pirates)"
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
        )

    fake_llm_clients.client._custom_handler = synth_handler

    sresp = client.post(
        "/otakuai/agent/stream",
        json={"question": "Who is Monkey D. Luffy?", "universe": "onepiece"},
    )
    assert sresp.status_code == 200
    assert sresp.headers["content-type"].startswith("text/event-stream")
    events = _parse_sse(sresp.text)
    types = [e["type"] for e in events]
    assert "action" in types
    assert "token" in types
    assert "final_answer" in types
    assert "sources" in types
    assert types[-1] == "done"
    streamed = "".join(e["token"] for e in events if e["type"] == "token")
    assert streamed == "Synthesized streamed answer."
    finals = [e for e in events if e["type"] == "final_answer"]
    assert finals[0]["content"] == "Synthesized streamed answer."


# ── Memory CRUD & Cross-Persona Isolation ─────────────────────────────────────


def test_memories_crud_and_cross_persona_isolation(client, fake_store):
    omni_id = fake_store.add_memory(
        persona="omniverse",
        user_id="user-42",
        universe="starwars",
        memory_type="preference",
        content="Prefers Star Wars Legends over Canon",
        importance=0.8,
        embedding=[0.1] * 8,
    )
    otaku_id = fake_store.add_memory(
        persona="otakuai",
        user_id="user-42",
        universe="onepiece",
        memory_type="preference",
        content="Favorite arc is Marineford",
        importance=0.9,
        embedding=[0.1] * 8,
    )

    # Omniverse sees ONLY omniverse memory
    r_omni = client.get("/omniverse/memories?user_id=user-42")
    assert r_omni.status_code == 200
    omni_mems = r_omni.json()["memories"]
    assert [m["id"] for m in omni_mems] == [omni_id]

    # OtakuAI sees ONLY otakuai memory
    r_otaku = client.get("/otakuai/memories?user_id=user-42")
    assert r_otaku.status_code == 200
    assert [m["id"] for m in r_otaku.json()["memories"]] == [otaku_id]

    # DarkArchive sees ZERO memories
    r_dark = client.get("/darkarchive/memories?user_id=user-42")
    assert r_dark.status_code == 200
    assert r_dark.json()["memories"] == []

    # Invalid UUID -> 422
    assert client.delete("/omniverse/memories/not-a-uuid?user_id=user-42").status_code == 422

    # Deleting omniverse memory via otakuai route -> 404 (isolation!)
    assert client.delete(f"/otakuai/memories/{omni_id}?user_id=user-42").status_code == 404

    # Deleting omniverse memory via omniverse route -> 200
    del_resp = client.delete(f"/omniverse/memories/{omni_id}?user_id=user-42")
    assert del_resp.status_code == 200
    assert del_resp.json()["ok"] is True

    # Clear remaining otakuai memories
    clr = client.delete("/otakuai/memories?user_id=user-42")
    assert clr.status_code == 200
    assert clr.json()["cleared"] == 1
    assert client.get("/otakuai/memories?user_id=user-42").json()["memories"] == []
