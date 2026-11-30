"""Route and retrieval integration tests for PGStore-backed omniverse-rag."""

from unittest.mock import patch
from fastapi.testclient import TestClient

import server
from tests.conftest import make_completion


client = TestClient(server.app)


def test_health_degraded_when_no_store(monkeypatch):
    monkeypatch.setattr(server, "store", None)
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "degraded"
    assert body["storage"] == "postgresql+pgvector"


def test_continuities_endpoint_reports_collisions(monkeypatch, fake_pg_store):
    monkeypatch.setattr(server, "store", fake_pg_store)
    r = client.get("/continuities?universe=starwars")
    assert r.status_code == 200
    body = r.json()
    assert body["stats"]["colliding_entities"] == 1
    assert body["colliding_entities"][0]["entity"] == "Grand Admiral Thrawn"


def test_chat_uses_dialectic_plan_for_colliding_entity(monkeypatch, fake_pg_store):
    monkeypatch.setattr(server, "store", fake_pg_store)
    monkeypatch.setattr(server, "reranker", None)

    with patch("server.ollama.embeddings", return_value={"embedding": [0.1, 0.2]}), \
         patch.object(server.groq_client.chat.completions, "create",
                      return_value=make_completion("Canon: Peridea. Legends: Bilbringi.")):
        r = client.post("/chat", json={
            "question": "What happened to Grand Admiral Thrawn?",
            "universe": "starwars",
        })

    assert r.status_code == 200
    body = r.json()
    assert body["retrieval_plan"]["mode"] == "dialectic"
    assert set(body["retrieval_plan"]["continuities"]) == {"canon", "legends"}
    assert "Peridea" in body["answer"]


def test_chat_filters_single_continuity_when_specified(monkeypatch, fake_pg_store):
    monkeypatch.setattr(server, "store", fake_pg_store)
    monkeypatch.setattr(server, "reranker", None)

    with patch("server.ollama.embeddings", return_value={"embedding": [0.1, 0.2]}), \
         patch.object(server.groq_client.chat.completions, "create",
                      return_value=make_completion("Rukh assassinated Thrawn at Bilbringi.")):
        r = client.post("/chat", json={
            "question"  : "How did Thrawn die?",
            "universe"  : "starwars",
            "continuity": "legends",
        })

    assert r.status_code == 200
    body = r.json()
    assert body["retrieval_plan"]["mode"] == "filtered"
    assert body["retrieval_plan"]["continuities"] == ["legends"]
    assert all("Legends" in s for s in body["sources"])
