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
    # Deleting again -> 404
    assert client.delete(f"/memories/{mid}?user_id=user-42").status_code == 404


def test_rewrite_query_falls_back_on_error_or_empty():
    hist = [{"role": "user", "content": "Who is Batman?"}]
    assert rewrite_query("What is his car?", hist, lambda _p, _m: (_ for _ in ()).throw(RuntimeError("boom"))) == "What is his car?"
    assert rewrite_query("What is his car?", hist, lambda _p, _m: "   ") == "What is his car?"


def test_reconciler_noop_markdown_fences_and_trivia_skip(fake_pg_store):
    embed_fn = lambda _t: [0.1] * 4
    # Plain trivia -> [] -> zero writes
    ops_empty = extract_and_reconcile(
        fake_pg_store, "u2", "marvel",
        "When was Iron Man released?", "2008.",
        llm_fn=lambda _p, _m: "[]",
        embed_fn=embed_fn,
    )
    assert ops_empty == []

    # Fenced JSON + unknown memory_type normalized to 'fact'
    ops_add = extract_and_reconcile(
        fake_pg_store, "u2", "marvel",
        "I love Spider-Man", "Great!",
        llm_fn=lambda _p, _m: '```json\n[{"memory_type": "weird", "content": "Loves Spider-Man", "importance": 0.8}]\n```',
        embed_fn=embed_fn,
    )
    assert ops_add[0]["action"] == "ADD"
    assert fake_pg_store.list_memories("u2")[0]["memory_type"] == "fact"

    # NOOP leaves memory count unchanged
    calls = iter([
        json.dumps([{"memory_type": "fact", "content": "Likes Spider-Man", "importance": 0.8}]),
        json.dumps({"action": "NOOP", "target_id": None, "content": None}),
    ])
    ops_noop = extract_and_reconcile(
        fake_pg_store, "u2", "marvel",
        "Spider-Man is awesome", "Agreed!",
        llm_fn=lambda _p, _m: next(calls),
        embed_fn=embed_fn,
    )
    assert ops_noop[0]["action"] == "NOOP"
    assert len(fake_pg_store.list_memories("u2")) == 1


def test_recall_memories_universe_isolation_and_clear_endpoint(monkeypatch, fake_pg_store):
    monkeypatch.setattr(server, "store", fake_pg_store)
    fake_pg_store.add_memory("u3", "starwars", "preference", "Prefers Legends", 0.9, [0.1])
    fake_pg_store.add_memory("u3", "marvel", "preference", "Prefers Earth-616", 0.9, [0.1])
    fake_pg_store.add_memory("u3", "all", "preference", "Likes short answers", 0.8, [0.1])

    sw_mems = recall_memories(fake_pg_store, "u3", [0.1], universe="starwars")
    contents = {m["content"] for m in sw_mems}
    assert "Prefers Legends" in contents
    assert "Likes short answers" in contents
    assert "Prefers Earth-616" not in contents

    # DELETE /memories?user_id=u3&universe=marvel clears only marvel
    r = client.delete("/memories?user_id=u3&universe=marvel")
    assert r.status_code == 200
    assert r.json()["cleared"] == 1
    assert len(fake_pg_store.list_memories("u3")) == 2
