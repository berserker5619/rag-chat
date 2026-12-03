"""Groq -> local Ollama fallback wiring in server.py and agent.py."""

import httpx
import pytest
from groq import RateLimitError

import server
import agent


def _rate_limit_error():
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    return RateLimitError("rate limited", response=httpx.Response(429, request=req), body={})


def _raise_rate_limit():
    raise _rate_limit_error()


# ── server._with_fallback ─────────────────────────────────────────────────────

class TestServerFallback:
    def test_primary_success_skips_fallback(self):
        called = {"fallback": False}
        def fallback():
            called["fallback"] = True
            return "LOCAL"
        assert server._with_fallback(lambda: "GROQ", fallback) == "GROQ"
        assert called["fallback"] is False

    def test_rate_limit_routes_to_fallback(self):
        out = server._with_fallback(_raise_rate_limit, lambda: "LOCAL", retries=0)
        assert out == "LOCAL"

    def test_no_fallback_reraises(self):
        with pytest.raises(RateLimitError):
            server._with_fallback(_raise_rate_limit, None, retries=0)

    def test_retries_before_falling_back(self):
        attempts = {"n": 0}
        def primary():
            attempts["n"] += 1
            raise _rate_limit_error()
        out = server._with_fallback(primary, lambda: "LOCAL", retries=1, wait=0)
        assert out == "LOCAL"
        assert attempts["n"] == 2   # initial try + one retry, then fallback

    def test_non_rate_limit_api_error_routes_to_fallback(self):
        from groq import APIConnectionError

        def primary():
            req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
            raise APIConnectionError(request=req)

        assert server._with_fallback(primary, lambda: "LOCAL", retries=1, wait=0) == "LOCAL"

    def test_non_rate_limit_api_error_without_fallback_reraises(self):
        from groq import APIConnectionError

        def primary():
            req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
            raise APIConnectionError(request=req)

        with pytest.raises(APIConnectionError):
            server._with_fallback(primary, None, retries=0)


# ── agent._with_fallback ──────────────────────────────────────────────────────

class TestAgentFallback:
    def test_rate_limit_routes_to_fallback(self):
        out = agent._with_fallback(_raise_rate_limit, lambda: "LOCAL", retries=0)
        assert out == "LOCAL"

    def test_on_retry_callback_fires(self):
        events = []
        def primary():
            raise _rate_limit_error()
        agent._with_fallback(primary, lambda: "LOCAL",
                             on_retry=lambda w: events.append(w), retries=1, wait=0)
        assert len(events) == 1        # notified once on the retry

    def test_no_fallback_reraises(self):
        with pytest.raises(RateLimitError):
            agent._with_fallback(_raise_rate_limit, None, retries=0)


# ── startup wiring: a local fallback client exists when Groq is primary ───────

class TestFallbackWiring:
    def test_server_has_fallback_client_configured(self):
        # Tests import with the default (Groq) backend, so a standby must exist.
        assert server._fallback_client is not None
        assert server._FALLBACK_MODEL

    def test_agent_has_fallback_client_configured(self):
        assert agent._fallback_client is not None
        assert agent._FALLBACK_MODEL
