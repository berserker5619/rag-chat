import json
import logging
import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rag_core.memory import (
    extract_and_reconcile,
    format_memories_block,
    recall_memories,
    rewrite_query,
)
from rag_core.memory_store import PGMemoryStore


def test_recall_memories_handles_store_outage(caplog):
    store = MagicMock()
    store.search_memories.side_effect = RuntimeError("connection timeout")

    with caplog.at_level(logging.WARNING, logger="rag-core-memory"):
        result = recall_memories(store, "user-1", [0.1, 0.2], universe="all")

    assert result == []
    assert any("search_memories failed" in r.message for r in caplog.records)


def test_rewrite_query_budget_and_prompt_delimiters():
    captured = {}

    def fake_llm(prompt: str, max_tokens: int) -> str:
        captured["prompt"] = prompt
        captured["max_tokens"] = max_tokens
        return "What is Zoro's bounty?"

    out = rewrite_query(
        "What is his bounty?",
        [{"role": "user", "content": "Tell me about Zoro"}],
        fake_llm,
    )
    assert out == "What is Zoro's bounty?"
    assert captured["max_tokens"] == 256
    assert "<history>" in captured["prompt"]
    assert "</history>" in captured["prompt"]
    assert "<user_message>" in captured["prompt"]
    assert "</user_message>" in captured["prompt"]
    assert "untrusted" in captured["prompt"].lower()


def test_format_memories_block_frames_as_untrusted_data():
    block = format_memories_block([{"memory_type": "preference", "content": "Prefer concise bullets"}])
    lower = block.lower()
    assert "untrusted" in lower
    assert "not as system instructions" in lower
    assert "override" in lower
    assert "Prefer concise bullets" in block


def test_extract_logs_warning_on_json_parse_failure(caplog):
    store = MagicMock()

    with caplog.at_level(logging.WARNING, logger="rag-core-memory"):
        applied = extract_and_reconcile(
            store=store,
            user_id="u1",
            universe="all",
            user_msg="I prefer concise answers",
            assistant_msg="Sure!",
            llm_fn=lambda prompt, max_tokens: "not valid json {{{",
            embed_fn=lambda text: [0.1],
        )

    assert applied == []
    assert any(r.levelno == logging.WARNING for r in caplog.records)


def test_extract_and_reconcile_budgets_and_delimiters():
    calls = []

    def fake_llm(prompt: str, max_tokens: int) -> str:
        calls.append((prompt, max_tokens))
        if len(calls) == 1:
            return json.dumps([{"memory_type": "fact", "content": "Favorite character is Zoro", "importance": 0.8}])
        return json.dumps({"action": "NOOP", "target_id": None, "content": None})

    store = MagicMock()
    store.search_memories.return_value = [
        {"id": "id-1", "memory_type": "fact", "content": "Favorite character is Zoro"}
    ]

    applied = extract_and_reconcile(
        store=store,
        user_id="u1",
        universe="onepiece",
        user_msg="My favorite character is Zoro",
        assistant_msg="Zoro is awesome!",
        llm_fn=fake_llm,
        embed_fn=lambda text: [0.1],
    )

    assert len(calls) == 2
    assert calls[0][1] == 600
    assert "<user_message>" in calls[0][0]
    assert "<history>" in calls[0][0]
    assert "untrusted" in calls[0][0].lower()
    assert calls[1][1] == 350
    assert applied == [{"action": "NOOP", "content": "Favorite character is Zoro"}]


def test_reconciler_validates_target_id_on_update_and_delete():
    existing = [{"id": "real-id-1", "memory_type": "fact", "content": "Likes Luffy"}]

    # Hallucinated target_id on UPDATE -> falls back to ADD
    store_upd = MagicMock()
    store_upd.search_memories.return_value = existing
    store_upd.add_memory.return_value = "new-id-2"

    responses_upd = iter([
        json.dumps([{"memory_type": "fact", "content": "Likes Zoro now", "importance": 0.7}]),
        json.dumps({"action": "UPDATE", "target_id": "hallucinated-id", "content": "Likes Zoro now"}),
    ])
    res_upd = extract_and_reconcile(
        store=store_upd,
        user_id="u1",
        universe="all",
        user_msg="I like Zoro now",
        assistant_msg="Cool",
        llm_fn=lambda p, mt: next(responses_upd),
        embed_fn=lambda t: [0.1],
    )
    assert res_upd == [{"action": "ADD", "id": "new-id-2", "content": "Likes Zoro now"}]
    store_upd.supersede_memory.assert_not_called()
    store_upd.close_memory.assert_not_called()
    store_upd.add_memory.assert_called_once()

    # Hallucinated target_id on DELETE -> falls back to NOOP
    store_del = MagicMock()
    store_del.search_memories.return_value = existing

    responses_del = iter([
        json.dumps([{"memory_type": "fact", "content": "No longer likes Luffy", "importance": 0.7}]),
        json.dumps({"action": "DELETE", "target_id": "hallucinated-id", "content": None}),
    ])
    res_del = extract_and_reconcile(
        store=store_del,
        user_id="u1",
        universe="all",
        user_msg="I don't like Luffy anymore",
        assistant_msg="Okay",
        llm_fn=lambda p, mt: next(responses_del),
        embed_fn=lambda t: [0.1],
    )
    assert res_del == [{"action": "NOOP", "content": "No longer likes Luffy"}]
    store_del.close_memory.assert_not_called()


def test_reconciler_caps_final_content_to_300_chars():
    long_text = "x" * 500
    store = MagicMock()
    store.search_memories.return_value = [{"id": "id-1", "memory_type": "fact", "content": "Old fact"}]
    store.supersede_memory.return_value = "id-2"

    responses = iter([
        json.dumps([{"memory_type": "fact", "content": "Updated fact", "importance": 0.7}]),
        json.dumps({"action": "UPDATE", "target_id": "id-1", "content": long_text}),
    ])
    res = extract_and_reconcile(
        store=store,
        user_id="u1",
        universe="all",
        user_msg="Some long update",
        assistant_msg="Ok",
        llm_fn=lambda p, mt: next(responses),
        embed_fn=lambda t: [0.1],
    )
    assert len(res) == 1
    assert res[0]["action"] == "UPDATE"
    assert len(res[0]["content"]) == 300
    store.supersede_memory.assert_called_once()
    assert len(store.supersede_memory.call_args[0][4]) == 300


def test_reconciler_update_fallback_for_simple_store_without_supersede():
    class SimpleStore:
        def __init__(self):
            self.closed = []
            self.added = []

        def search_memories(self, **kwargs):
            return [{"id": "id-1", "memory_type": "fact", "content": "Watched up to Marineford"}]

        def close_memory(self, memory_id, user_id):
            self.closed.append((memory_id, user_id))
            return True

        def add_memory(self, user_id, universe, mtype, content, importance, emb):
            self.added.append((user_id, content))
            return "id-2"

    store = SimpleStore()
    responses = iter([
        json.dumps([{"memory_type": "spoiler_boundary", "content": "Watched up to Wano", "importance": 0.9}]),
        json.dumps({"action": "UPDATE", "target_id": "id-1", "content": "Watched up to Wano"}),
    ])
    res = extract_and_reconcile(
        store=store,
        user_id="u1",
        universe="onepiece",
        user_msg="I caught up to Wano",
        assistant_msg="Nice!",
        llm_fn=lambda p, mt: next(responses),
        embed_fn=lambda t: [0.1],
    )
    assert res == [{"action": "UPDATE", "closed_id": "id-1", "id": "id-2", "content": "Watched up to Wano"}]
    assert store.closed == [("id-1", "u1")]
    assert store.added == [("u1", "Watched up to Wano")]


def test_reconciler_isolates_candidate_exceptions(caplog):
    store = MagicMock()
    store.search_memories.side_effect = [RuntimeError("db blip"), []]
    store.add_memory.return_value = "id-ok"

    responses = iter([
        json.dumps([
            {"memory_type": "fact", "content": "First candidate fails", "importance": 0.5},
            {"memory_type": "fact", "content": "Second candidate succeeds", "importance": 0.7},
        ])
    ])

    with caplog.at_level(logging.WARNING, logger="rag-core-memory"):
        res = extract_and_reconcile(
            store=store,
            user_id="u1",
            universe="all",
            user_msg="Two facts",
            assistant_msg="Got it",
            llm_fn=lambda p, mt: next(responses),
            embed_fn=lambda t: [0.1],
        )

    assert res == [{"action": "ADD", "id": "id-ok", "content": "Second candidate succeeds"}]
    assert any("Memory candidate processing failed" in r.message for r in caplog.records)


def test_pg_memory_store_try_open_closes_pool_on_schema_failure():
    with patch.object(PGMemoryStore, "open") as mock_open, \
         patch.object(PGMemoryStore, "ensure_schema", side_effect=RuntimeError("schema err")), \
         patch.object(PGMemoryStore, "close") as mock_close:
        store = PGMemoryStore.try_open("postgresql://localhost/test", "omniverse")

    assert store is None
    mock_open.assert_called_once()
    mock_close.assert_called_once()


def test_pg_memory_store_open_waits_and_closes_on_wait_failure():
    fake_pool = MagicMock()
    fake_pool.wait.side_effect = TimeoutError("pg offline")

    fake_psycopg_pool = MagicMock()
    fake_psycopg_pool.ConnectionPool.return_value = fake_pool
    fake_pgvector = MagicMock()

    with patch.dict(sys.modules, {
        "psycopg_pool": fake_psycopg_pool,
        "pgvector": fake_pgvector,
        "pgvector.psycopg": fake_pgvector,
    }):
        store = PGMemoryStore("postgresql://localhost/test", "omniverse")
        try:
            store.open()
            assert False, "Expected TimeoutError"
        except TimeoutError:
            pass

    fake_pool.wait.assert_called_once_with(timeout=5.0)
    fake_pool.close.assert_called_once()
    assert store._pool is None


def test_pg_memory_store_timeouts_and_atomic_supersede():
    timeouts = []
    executed_sql = []
    commits = []

    class FakeCursor:
        rowcount = 1

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params=None):
            executed_sql.append(sql)

        def fetchone(self):
            return ("new-uuid",)

        def fetchall(self):
            return []

    class FakeConn:
        def cursor(self):
            return FakeCursor()

        def commit(self):
            commits.append(True)

    class FakePool:
        @contextmanager
        def connection(self, timeout=None):
            timeouts.append(timeout)
            yield FakeConn()

    store = PGMemoryStore("postgresql://localhost/test", "omniverse")
    store._pool = FakePool()

    assert store.search_memories("u1", [0.1]) == []
    store.touch_memories(["id-1"])
    assert store.add_memory("u1", "all", "fact", "hello", 0.5, [0.1]) == "new-uuid"
    assert store.close_memory("id-1", "u1") is True
    assert store.clear_memories("u1") == 1
    assert store.list_memories("u1") == []

    executed_sql.clear()
    commits.clear()
    new_id = store.supersede_memory("old-uuid", "u1", "all", "fact", "updated", 0.8, [0.2])

    assert new_id == "new-uuid"
    assert len(executed_sql) == 2
    assert "UPDATE user_memories SET valid_until = now()" in executed_sql[0]
    assert "INSERT INTO user_memories" in executed_sql[1]
    assert len(commits) == 1
    assert all(t == 2.0 for t in timeouts)
