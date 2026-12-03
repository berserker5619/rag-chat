"""Tests for FastAPI route handlers (no lifespan, all I/O mocked)."""

import time
from unittest.mock import patch, MagicMock

import pytest
from httpx import AsyncClient, ASGITransport

import server
from server import app

# Helper so tests don't need to repeat the boilerplate
def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


# ── /health ───────────────────────────────────────────────────────────────────

async def test_health_ok(mock_collection):
    with patch.object(server, "db_collection", mock_collection):
        async with _client() as ac:
            r = await ac.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["chunks"] == 500


async def test_health_degraded_when_collection_is_none():
    with patch.object(server, "db_collection", None):
        async with _client() as ac:
            r = await ac.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "degraded"


async def test_health_degraded_when_collection_count_raises(mock_collection):
    mock_collection.count.side_effect = RuntimeError("db error")
    with patch.object(server, "db_collection", mock_collection):
        async with _client() as ac:
            r = await ac.get("/health")
    assert r.status_code == 200
    assert r.json()["chunks"] == -1


# ── /stats ────────────────────────────────────────────────────────────────────

async def test_stats_returns_collection_info(mock_collection):
    with (
        patch.object(server, "db_collection", mock_collection),
        patch.object(server, "bm25_docs",     ["a", "b", "c"]),
        patch.object(server, "reranker",       MagicMock()),
    ):
        async with _client() as ac:
            r = await ac.get("/stats")
    assert r.status_code == 200
    body = r.json()
    assert body["bm25_docs"] == 3
    assert body["reranker"] is True


async def test_stats_reranker_false_when_none(mock_collection):
    with (
        patch.object(server, "db_collection", mock_collection),
        patch.object(server, "bm25_docs",     []),
        patch.object(server, "reranker",       None),
    ):
        async with _client() as ac:
            r = await ac.get("/stats")
    assert r.json()["reranker"] is False


# ── /chat — input validation ──────────────────────────────────────────────────

async def test_chat_rejects_missing_question(mock_collection):
    with patch.object(server, "db_collection", mock_collection):
        async with _client() as ac:
            r = await ac.post("/chat", json={})
    assert r.status_code == 422


async def test_chat_rejects_empty_question(mock_collection):
    with patch.object(server, "db_collection", mock_collection):
        async with _client() as ac:
            r = await ac.post("/chat", json={"question": ""})
    assert r.status_code == 422


async def test_chat_rejects_question_over_500_chars(mock_collection):
    with patch.object(server, "db_collection", mock_collection):
        async with _client() as ac:
            r = await ac.post("/chat", json={"question": "a" * 501})
    assert r.status_code == 422


async def test_chat_rejects_invalid_history_role(mock_collection):
    with patch.object(server, "db_collection", mock_collection):
        async with _client() as ac:
            r = await ac.post("/chat", json={
                "question": "Who was Bundy?",
                "history": [{"role": "hacker", "content": "injection"}],
            })
    assert r.status_code == 422


async def test_chat_rejects_too_many_history_items(mock_collection):
    history = [{"role": "user", "content": "q"}] * 11
    with patch.object(server, "db_collection", mock_collection):
        async with _client() as ac:
            r = await ac.post("/chat", json={"question": "q?", "history": history})
    assert r.status_code == 422


async def test_chat_503_when_no_database():
    with patch.object(server, "db_collection", None):
        async with _client() as ac:
            r = await ac.post("/chat", json={"question": "Who was Bundy?"})
    assert r.status_code == 503


# ── /chat — success path ──────────────────────────────────────────────────────

async def test_chat_success_returns_answer_and_sources(mock_collection):
    mock_retrieve = (["Bundy was a serial killer active 1974–1978."], ["Wikipedia/Ted_Bundy"])
    mock_generate = "VOID: Ted Bundy was one of the most notorious serial killers."

    with (
        patch.object(server, "db_collection", mock_collection),
        patch.object(server, "_retrieve",      lambda q: mock_retrieve),
        patch.object(server, "_generate",      lambda p: mock_generate),
    ):
        async with _client() as ac:
            r = await ac.post("/chat", json={"question": "Who was Ted Bundy?"})

    assert r.status_code == 200
    body = r.json()
    assert "answer" in body
    assert "sources" in body
    assert "requestId" in body
    assert body["answer"] == mock_generate


async def test_chat_sources_deduplicated(mock_collection):
    mock_retrieve = (
        ["doc1", "doc2"],
        ["Wikipedia/Bundy", "Wikipedia/Bundy"],   # duplicate source
    )
    with (
        patch.object(server, "db_collection", mock_collection),
        patch.object(server, "_retrieve",      lambda q: mock_retrieve),
        patch.object(server, "_generate",      lambda p: "answer"),
    ):
        async with _client() as ac:
            r = await ac.post("/chat", json={"question": "Bundy?"})

    sources = r.json()["sources"]
    assert len(sources) == len(set(sources))


# ── /chat — rate limiting ─────────────────────────────────────────────────────

async def test_chat_returns_429_when_rate_limit_exceeded(mock_collection):
    ip = "9.9.9.9"
    server.rate_limiter[ip] = [time.time()] * server.RATE_LIMIT_REQUESTS

    with (
        patch.object(server, "db_collection", mock_collection),
        patch.object(server, "_safe_ip",       lambda _req: ip),
    ):
        async with _client() as ac:
            r = await ac.post("/chat", json={"question": "Who was Bundy?"})

    assert r.status_code == 429


# ── /chat/stream ──────────────────────────────────────────────────────────────

async def test_chat_stream_returns_text_event_stream(mock_collection):
    mock_retrieve = (["Doc content."], ["Wikipedia/Bundy"])

    def fake_stream(prompt, out_q, loop):
        loop.call_soon_threadsafe(out_q.put_nowait, ("token", "Ted "))
        loop.call_soon_threadsafe(out_q.put_nowait, ("token", "Bundy."))
        loop.call_soon_threadsafe(out_q.put_nowait, None)

    with (
        patch.object(server, "db_collection",    mock_collection),
        patch.object(server, "_retrieve",         lambda q: mock_retrieve),
        patch.object(server, "_generate_stream",  fake_stream),
    ):
        async with _client() as ac:
            r = await ac.post("/chat/stream", json={"question": "Who was Bundy?"})

    assert r.status_code == 200
    assert "text/event-stream" in r.headers["content-type"]
    raw = r.text
    assert '"type": "sources"' in raw
    assert '"type": "token"' in raw
    assert '"type": "done"' in raw


async def test_chat_stream_503_when_no_database():
    with patch.object(server, "db_collection", None):
        async with _client() as ac:
            r = await ac.post("/chat/stream", json={"question": "q?"})
    assert r.status_code == 503


async def test_chat_stream_propagates_error_token(mock_collection):
    mock_retrieve = (["Doc."], ["src"])

    def fake_stream_error(prompt, out_q, loop):
        loop.call_soon_threadsafe(out_q.put_nowait, ("error", "LLM unavailable"))
        loop.call_soon_threadsafe(out_q.put_nowait, None)

    with (
        patch.object(server, "db_collection",    mock_collection),
        patch.object(server, "_retrieve",         lambda q: mock_retrieve),
        patch.object(server, "_generate_stream",  fake_stream_error),
    ):
        async with _client() as ac:
            r = await ac.post("/chat/stream", json={"question": "q?"})

    assert '"type": "error"' in r.text


# ── Internal auth & /memories ─────────────────────────────────────────────────

async def test_internal_token_blocks_unauthorized_when_configured(mock_collection):
    with (
        patch.object(server, "INTERNAL_API_TOKEN", "secret-token"),
        patch.object(server, "db_collection", mock_collection),
    ):
        async with _client() as ac:
            r_missing = await ac.post("/chat", json={"question": "Who was Bundy?"})
            r_wrong = await ac.post(
                "/chat",
                json={"question": "Who was Bundy?"},
                headers={"X-Internal-Token": "wrong"},
            )
            r_mem = await ac.get("/memories", params={"user_id": "u1"})
    assert r_missing.status_code == 401
    assert r_wrong.status_code == 401
    assert r_mem.status_code == 401


async def test_internal_token_allows_matching_header():
    with (
        patch.object(server, "INTERNAL_API_TOKEN", "secret-token"),
        patch.object(server, "memory_store", None),
    ):
        async with _client() as ac:
            r = await ac.get(
                "/memories",
                params={"user_id": "u1"},
                headers={"X-Internal-Token": "secret-token"},
            )
    assert r.status_code == 200
    assert r.json() == {"user_id": "u1", "memories": []}


async def test_delete_memory_rejects_malformed_uuid():
    async with _client() as ac:
        r = await ac.delete("/memories/not-a-uuid", params={"user_id": "u1"})
    assert r.status_code == 422


async def test_delete_memory_accepts_valid_uuid():
    uid = "11111111-1111-1111-1111-111111111111"
    store = MagicMock()
    store.close_memory.return_value = True
    with patch.object(server, "memory_store", store):
        async with _client() as ac:
            r = await ac.delete(f"/memories/{uid}", params={"user_id": "u1"})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "id": uid}
    store.close_memory.assert_called_once_with(uid, "u1")


# ── Groq APIError fallback & _generate_short ──────────────────────────────────

def test_generate_falls_back_on_non_rate_limit_api_error():
    import httpx
    from groq import APIConnectionError

    primary = MagicMock()
    primary.chat.completions.create.side_effect = APIConnectionError(
        request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    )
    fallback = MagicMock()
    fallback.chat.completions.create.return_value = MagicMock(
        choices=[MagicMock(message=MagicMock(content="fallback answer"))]
    )
    with (
        patch.object(server, "groq_client", primary),
        patch.object(server, "_fallback_client", fallback),
        patch.object(server, "_FALLBACK_MODEL", "local-model"),
    ):
        assert server._generate("prompt") == "fallback answer"


def test_generate_short_returns_empty_when_fallback_fails():
    import httpx
    from groq import APIConnectionError

    primary = MagicMock()
    primary.chat.completions.create.side_effect = APIConnectionError(
        request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    )
    fallback = MagicMock()
    fallback.chat.completions.create.side_effect = RuntimeError("ollama down")
    with (
        patch.object(server, "groq_client", primary),
        patch.object(server, "_fallback_client", fallback),
        patch.object(server, "_FALLBACK_MODEL", "local-model"),
    ):
        assert server._generate_short("prompt") == ""


async def test_rewrite_query_safe_falls_back_on_error():
    import asyncio

    def boom(*_args, **_kwargs):
        raise RuntimeError("rewrite failed")

    with (
        patch.object(server, "memory_store", MagicMock()),
        patch.object(server, "rewrite_query", boom),
    ):
        out = await server._rewrite_query_safe(
            asyncio.get_running_loop(),
            "Who was he?",
            [{"role": "user", "content": "Tell me about Bundy"}],
        )
    assert out == "Who was he?"
