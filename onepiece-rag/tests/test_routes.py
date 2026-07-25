"""FastAPI route handlers — no lifespan, all retrieval/generation mocked."""

from unittest.mock import patch

from httpx import AsyncClient, ASGITransport

import server
from server import app


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


# ── /health ───────────────────────────────────────────────────────────────────

async def test_health_reports_totals(mock_universe):
    with patch.object(server, "universes", {"onepiece": mock_universe}):
        async with _client() as ac:
            r = await ac.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["chunks"] == 2
    assert body["bm25_docs"] == 2
    assert body["chat_model"]


async def test_health_sums_multiple_universes(mock_universe):
    with patch.object(server, "universes",
                      {"onepiece": mock_universe, "naruto": mock_universe}):
        async with _client() as ac:
            r = await ac.get("/health")
    assert r.json()["chunks"] == 4


# ── /chat validation ──────────────────────────────────────────────────────────

async def test_chat_rejects_missing_question():
    async with _client() as ac:
        r = await ac.post("/chat", json={})
    assert r.status_code == 422


async def test_chat_rejects_empty_question():
    async with _client() as ac:
        r = await ac.post("/chat", json={"question": ""})
    assert r.status_code == 422


async def test_chat_rejects_too_long_question():
    async with _client() as ac:
        r = await ac.post("/chat", json={"question": "a" * 501})
    assert r.status_code == 422


async def test_chat_rejects_invalid_universe():
    async with _client() as ac:
        r = await ac.post("/chat", json={"question": "Who is Luffy?", "universe": "narnia"})
    assert r.status_code == 422


async def test_chat_rejects_invalid_history_role():
    async with _client() as ac:
        r = await ac.post("/chat", json={
            "question": "Who is Luffy?",
            "history": [{"role": "hacker", "content": "x"}],
        })
    assert r.status_code == 422


# ── /chat success ─────────────────────────────────────────────────────────────

async def test_chat_success_returns_answer_and_sources():
    retrieve = lambda q, u: (["Luffy is the captain."], ["Monkey D. Luffy"])
    generate = lambda p: {"response": "Luffy leads the Straw Hat Pirates."}
    with (
        patch.object(server, "_retrieve_decomposed", retrieve),
        patch.object(server, "_generate", generate),
    ):
        async with _client() as ac:
            r = await ac.post("/chat", json={"question": "Who is Luffy?", "universe": "onepiece"})
    assert r.status_code == 200
    body = r.json()
    assert body["answer"] == "Luffy leads the Straw Hat Pirates."
    assert body["sources"] == ["Monkey D. Luffy"]
    assert body["request_id"]


async def test_chat_deduplicates_sources():
    retrieve = lambda q, u: (["d1", "d2"], ["Monkey D. Luffy", "Monkey D. Luffy"])
    generate = lambda p: {"response": "answer"}
    with (
        patch.object(server, "_retrieve_decomposed", retrieve),
        patch.object(server, "_generate", generate),
    ):
        async with _client() as ac:
            r = await ac.post("/chat", json={"question": "Luffy?"})
    sources = r.json()["sources"]
    assert len(sources) == len(set(sources))


# ── /chat rate limiting ───────────────────────────────────────────────────────

async def test_chat_returns_429_when_rate_limited():
    with patch.object(server, "check_rate_limit", lambda ip: False):
        async with _client() as ac:
            r = await ac.post("/chat", json={"question": "Who is Luffy?"})
    assert r.status_code == 429
