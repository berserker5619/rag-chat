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


def test_health_ok_and_stats_when_store_connected(monkeypatch, fake_pg_store):
    monkeypatch.setattr(server, "store", fake_pg_store)
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["chunks"] == 2
    assert body["universes"] == ["starwars"]

    rs = client.get("/stats")
    assert rs.status_code == 200
    assert rs.json()["total_chunks"] == 2


def test_health_deep_checks_llm(monkeypatch, fake_pg_store):
    monkeypatch.setattr(server, "store", fake_pg_store)
    with patch.object(server.groq_client.chat.completions, "create", return_value=make_completion("pong")):
        r = client.get("/health/deep")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["llm"] is True

    with patch.object(server.groq_client.chat.completions, "create", side_effect=RuntimeError("down")):
        r2 = client.get("/health/deep")
    assert r2.status_code == 200
    assert r2.json()["status"] == "degraded"
    assert r2.json()["llm"] is False


def test_chat_validation_rate_limit_and_503(monkeypatch, fake_pg_store):
    monkeypatch.setattr(server, "store", fake_pg_store)
    # Blank / too short -> 422
    assert client.post("/chat", json={"question": "   "}).status_code == 422
    assert client.post("/chat", json={"question": "a"}).status_code == 422
    assert client.post("/chat", json={"question": "Who is Luke?", "universe": "invalid"}).status_code == 422

    # History > 10 truncated cleanly instead of 422
    long_hist = [{"role": "user", "content": f"msg {i}"} for i in range(15)]
    req_model = server.ChatRequest(question="Who is Luke?", history=long_hist)
    assert len(req_model.history) == server.MAX_HISTORY_LENGTH

    # Rate limit -> 429
    monkeypatch.setattr(server, "check_rate_limit", lambda _ip: False)
    assert client.post("/chat", json={"question": "Who is Luke?"}).status_code == 429

    # Disconnected store -> 503
    monkeypatch.setattr(server, "check_rate_limit", lambda _ip: True)
    monkeypatch.setattr(server, "store", None)
    assert client.post("/chat", json={"question": "Who is Luke?"}).status_code == 503


def test_chat_stream_emits_sources_tokens_and_done(monkeypatch, fake_pg_store):
    monkeypatch.setattr(server, "store", fake_pg_store)
    monkeypatch.setattr(server, "reranker", None)

    from unittest.mock import MagicMock
    def _fake_stream(_prompt):
        for tok in ["Thrawn ", "was ", "exiled."]:
            c = MagicMock()
            c.choices = [MagicMock(delta=MagicMock(content=tok))]
            yield c

    with patch("server.ollama.embeddings", return_value={"embedding": [0.1, 0.2]}), \
         patch.object(server, "_generate_stream", side_effect=_fake_stream):
        r = client.post("/chat/stream", json={"question": "Who is Thrawn?", "universe": "starwars"})

    assert r.status_code == 200
    frames = [line for line in r.text.splitlines() if line.startswith("data: ")]
    types = [__import__("json").loads(f[6:])["type"] for f in frames]
    assert types[0] == "sources"
    assert types.count("token") == 3
    assert types[-1] == "done"


def test_agent_and_agent_stream_endpoints(monkeypatch, fake_pg_store):
    monkeypatch.setattr(server, "store", fake_pg_store)

    def _fake_run_agent(*args, **kwargs):
        yield {"type": "thought", "content": "Checking Thrawn"}
        yield {"type": "action", "tool": "lookup", "input": "Thrawn"}
        yield {"type": "observation", "content": "Found Thrawn"}
        yield {"type": "answer_token", "token": "Thrawn "}
        yield {"type": "final_answer", "content": "Thrawn is a strategist.", "sources": ["Thrawn"]}

    with patch.object(server, "run_agent", side_effect=_fake_run_agent):
        r = client.post("/agent", json={"question": "Who is Thrawn?", "universe": "starwars"})
        assert r.status_code == 200
        assert r.json()["answer"] == "Thrawn is a strategist."
        assert len(r.json()["steps"]) == 5

        rs = client.post("/agent/stream", json={"question": "Who is Thrawn?", "universe": "starwars"})
        assert rs.status_code == 200
        frames = [__import__("json").loads(l[6:]) for l in rs.text.splitlines() if l.startswith("data: ")]
        types = [f["type"] for f in frames]
        assert "thought" in types and "token" in types and "final_answer" in types and types[-1] == "done"


def test_server_rerank_orders_by_cross_encoder_score(monkeypatch):
    from unittest.mock import MagicMock
    fake_ce = MagicMock()
    fake_ce.predict.return_value = [0.2, 0.95, 0.5]
    monkeypatch.setattr(server, "reranker", fake_ce)

    docs, srcs = server._rerank("q", ["d0", "d1", "d2"], ["s0", "s1", "s2"], top_k=2)
    assert docs == ["d1", "d2"]
    assert srcs == ["s1", "s2"]


def test_server_with_fallback_on_api_error():
    import groq
    from unittest.mock import MagicMock
    err = groq.NotFoundError("gone", response=MagicMock(status_code=404), body=None)
    res = server._with_fallback(lambda: (_ for _ in ()).throw(err), lambda: "ollama-fallback")
    assert res == "ollama-fallback"
