"""Unit & route tests for the 3-tier pgvector Context Memory Engine."""

import json
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from fastapi.testclient import TestClient

import server
from memory import (
    extract_and_reconcile,
    recall_memories,
    rewrite_query,
    score_memory,
)
from tests.conftest import make_completion

client = TestClient(server.app)


def test_rewrite_query_skips_turn_1_and_rewrites_followup():
    called = []
    assert rewrite_query("Who is Thrawn?", [], lambda p, t: called.append(p) or "x") == "Who is Thrawn?"
    assert called == []

    history = [
        {"role": "user", "content": "Who is Grand Admiral Thrawn?"},
        {"role": "assistant", "content": "Thrawn is a Chiss military strategist."},
    ]
    rewritten = rewrite_query(
        "How did he die in Legends?",
        history,
        lambda p, t: "How did Grand Admiral Thrawn die in Star Wars Legends?",
    )
    assert "Thrawn" in rewritten and "Legends" in rewritten


def test_composite_score_balances_similarity_recency_and_importance():
    now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    fresh_imp = score_memory(0.75, now - timedelta(hours=2), importance=0.95, now=now)
    stale_low = score_memory(0.75, now - timedelta(days=90), importance=0.2, now=now)
    assert fresh_imp > stale_low + 0.25


def test_reconciler_add_update_delete_noop(fake_pg_store):
    embed_fn = lambda _t: [0.1] * 4

    # 1. First memory -> fast-path ADD (no existing memories)
    ops1 = extract_and_reconcile(
        fake_pg_store, "u1", "starwars",
        "I haven't watched Ahsoka yet, no spoilers please!", "Got it!",
        llm_fn=lambda _p, _m: json.dumps([
            {"memory_type": "spoiler_boundary", "content": "No Ahsoka spoilers", "importance": 0.9}
        ]),
        embed_fn=embed_fn,
    )
    assert len(ops1) == 1 and ops1[0]["action"] == "ADD"
    mem_id = ops1[0]["id"]

    # 2. User finishes Ahsoka -> UPDATE closes old memory & inserts new one
    calls = iter([
        json.dumps([{"memory_type": "fact", "content": "Finished watching Ahsoka", "importance": 0.7}]),
        json.dumps({"action": "UPDATE", "target_id": mem_id, "content": "Has finished Ahsoka (spoilers ok)"}),
    ])
    ops2 = extract_and_reconcile(
        fake_pg_store, "u1", "starwars",
        "I just finished watching Ahsoka!", "Awesome!",
        llm_fn=lambda _p, _m: next(calls),
        embed_fn=embed_fn,
    )
    assert ops2[0]["action"] == "UPDATE"
    assert ops2[0]["closed_id"] == mem_id
    active = fake_pg_store.list_memories("u1")
    assert len(active) == 1
    assert "spoilers ok" in active[0]["content"]

    # 3. DELETE closes the active memory via bi-temporal valid_until
    new_id = active[0]["id"]
    calls_del = iter([
        json.dumps([{"memory_type": "fact", "content": "Forget Ahsoka preference", "importance": 0.5}]),
        json.dumps({"action": "DELETE", "target_id": new_id, "content": None}),
    ])
    ops3 = extract_and_reconcile(
        fake_pg_store, "u1", "starwars",
        "Forget what I said about Ahsoka", "Done",
        llm_fn=lambda _p, _m: next(calls_del),
        embed_fn=embed_fn,
    )
    assert ops3[0]["action"] == "DELETE"
    assert fake_pg_store.list_memories("u1") == []
    # Bi-temporal history preserved when include_inactive=True
    assert len(fake_pg_store.list_memories("u1", include_inactive=True)) == 2


def test_memories_crud_and_chat_injection(monkeypatch, fake_pg_store):
    monkeypatch.setattr(server, "store", fake_pg_store)
    monkeypatch.setattr(server, "reranker", None)
    mid = fake_pg_store.add_memory("user-42", "starwars", "preference", "Prefers Legends over Canon", 0.9, [0.1])

    # GET /memories
    r = client.get("/memories?user_id=user-42")
    assert r.status_code == 200
    assert len(r.json()["memories"]) == 1

    # /chat with user_id recalls memory & bumps access_count
    with patch("server.ollama.embeddings", return_value={"embedding": [0.1, 0.2]}), \
         patch.object(server.groq_client.chat.completions, "create",
                      return_value=make_completion("In Legends, Thrawn fell at Bilbringi.")), \
         patch.object(server, "_schedule_memory_update"):
        r2 = client.post("/chat", json={
            "question": "Who is Grand Admiral Thrawn?",
            "universe": "starwars",
            "user_id" : "user-42",
        })
    assert r2.status_code == 200
    assert r2.json()["memories_used"] == 1

    # DELETE /memories/{id}
    r3 = client.delete(f"/memories/{mid}?user_id=user-42")
    assert r3.status_code == 200
    assert client.get("/memories?user_id=user-42").json()["memories"] == []
