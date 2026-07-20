"""Tests for pure helper functions in server.py (no network, no DB)."""

import time
from unittest.mock import patch, MagicMock

import httpx
import pytest

import server
from server import tokenize, _rrf, build_prompt, _groq_error_to_http, _check_rate, _bm25_search


# ── tokenize ──────────────────────────────────────────────────────────────────

class TestTokenize:
    def test_basic_words(self):
        assert tokenize("hello world") == ["hello", "world"]

    def test_lowercases(self):
        assert tokenize("Ted BUNDY") == ["ted", "bundy"]

    def test_strips_punctuation(self):
        result = tokenize("who was Ted Bundy?")
        assert "bundy" in result
        assert "?" not in result

    def test_empty_string_returns_empty_list(self):
        assert tokenize("") == []

    def test_digits_are_kept(self):
        result = tokenize("case 1983")
        assert "1983" in result

    def test_hyphen_splits_words(self):
        result = tokenize("well-known killer")
        assert "well" in result
        assert "known" in result


# ── _rrf ─────────────────────────────────────────────────────────────────────

class TestRRF:
    def test_single_list_preserves_order(self):
        docs = ["a", "b", "c"]
        srcs = ["s1", "s2", "s3"]
        result = _rrf([(docs, srcs)])
        texts = [d for d, _ in result]
        assert texts == ["a", "b", "c"]

    def test_doc_in_both_lists_ranked_highest(self):
        v_docs = ["alpha", "beta"]
        v_srcs = ["s1", "s2"]
        b_docs = ["alpha", "gamma"]
        b_srcs = ["s1", "s3"]
        result = _rrf([(v_docs, v_srcs), (b_docs, b_srcs)])
        assert result[0][0] == "alpha"

    def test_deduplicates_identical_docs(self):
        docs = ["exact duplicate text"]
        result = _rrf([(docs, ["s1"]), (docs, ["s1"])])
        texts = [d for d, _ in result]
        assert texts.count("exact duplicate text") == 1

    def test_empty_input_returns_empty(self):
        assert _rrf([]) == []
        assert _rrf([([], [])]) == []

    def test_preserves_source_alongside_doc(self):
        result = _rrf([( ["docA"], ["srcA"] )])
        assert result[0] == ("docA", "srcA")


# ── build_prompt ──────────────────────────────────────────────────────────────

class TestBuildPrompt:
    def test_contains_question(self):
        p = build_prompt("who was Bundy?", ["doc"], ["src"], [])
        assert "who was Bundy?" in p

    def test_contains_document_text(self):
        p = build_prompt("q?", ["serial killer content"], ["Wikipedia"], [])
        assert "serial killer content" in p

    def test_contains_source_label(self):
        p = build_prompt("q?", ["text"], ["Wikipedia/Ted_Bundy"], [])
        assert "Wikipedia/Ted_Bundy" in p

    def test_empty_history_omits_previous_queries_header(self):
        p = build_prompt("q?", ["doc"], ["src"], [])
        assert "Previous queries" not in p

    def test_history_is_included(self):
        history = [{"role": "user", "content": "previous question"}]
        p = build_prompt("q?", ["doc"], ["src"], history)
        assert "previous question" in p

    def test_history_only_last_three_turns(self):
        history = [{"role": "user", "content": f"q{i}"} for i in range(6)]
        p = build_prompt("q?", ["doc"], ["src"], history)
        assert "q5" in p
        assert "q0" not in p

    def test_multiple_chunks_all_appear(self):
        p = build_prompt("q?", ["chunk_alpha", "chunk_beta"], ["s1", "s2"], [])
        assert "chunk_alpha" in p
        assert "chunk_beta" in p


# ── _groq_error_to_http ───────────────────────────────────────────────────────

class TestGroqErrorMapping:
    def _request(self):
        return httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")

    def _response(self, status_code: int):
        return httpx.Response(status_code, request=self._request())

    def test_rate_limit_maps_to_503(self):
        from groq import RateLimitError
        exc = RateLimitError("rate limited", response=self._response(429), body={})
        assert _groq_error_to_http(exc).status_code == 503

    def test_timeout_maps_to_504(self):
        from groq import APITimeoutError
        exc = APITimeoutError(request=self._request())
        assert _groq_error_to_http(exc).status_code == 504

    def test_connection_error_maps_to_503(self):
        from groq import APIConnectionError
        exc = APIConnectionError(request=self._request())
        assert _groq_error_to_http(exc).status_code == 503

    def test_api_status_error_maps_to_502(self):
        from groq import APIStatusError
        exc = APIStatusError("server error", response=self._response(500), body={})
        assert _groq_error_to_http(exc).status_code == 502

    def test_generic_exception_maps_to_500(self):
        assert _groq_error_to_http(ValueError("unexpected")).status_code == 500


# ── _check_rate ───────────────────────────────────────────────────────────────

class TestCheckRate:
    def test_first_request_is_allowed(self):
        assert _check_rate("1.2.3.4") is True

    def test_allows_requests_up_to_limit(self):
        for _ in range(server.RATE_LIMIT_REQUESTS):
            assert _check_rate("10.0.0.1") is True

    def test_blocks_request_over_limit(self):
        for _ in range(server.RATE_LIMIT_REQUESTS):
            _check_rate("10.0.0.2")
        assert _check_rate("10.0.0.2") is False

    def test_different_ips_have_independent_limits(self):
        for _ in range(server.RATE_LIMIT_REQUESTS):
            _check_rate("10.0.0.3")
        assert _check_rate("10.0.0.4") is True

    def test_expired_timestamps_are_not_counted(self):
        old_ts = time.time() - server.RATE_LIMIT_WINDOW - 1
        server.rate_limiter["10.0.0.5"] = [old_ts] * server.RATE_LIMIT_REQUESTS
        assert _check_rate("10.0.0.5") is True


# ── _bm25_search ──────────────────────────────────────────────────────────────

class TestBm25Search:
    def test_returns_empty_when_index_is_none(self):
        with patch.object(server, "bm25_index", None):
            docs, srcs = _bm25_search("Ted Bundy")
        assert docs == [] and srcs == []

    def test_returns_top_n_docs_with_positive_score(self, mock_bm25):
        with (
            patch.object(server, "bm25_index",   mock_bm25),
            patch.object(server, "bm25_docs",    ["doc0", "doc1", "doc2"]),
            patch.object(server, "bm25_sources", ["s0", "s1", "s2"]),
        ):
            mock_bm25.get_scores.return_value = [0.9, 0.5, 0.0]
            docs, srcs = _bm25_search("query", n=2)
        assert "doc0" in docs
        assert "doc2" not in docs  # score 0.0 excluded

    def test_excludes_zero_score_documents(self, mock_bm25):
        with (
            patch.object(server, "bm25_index",   mock_bm25),
            patch.object(server, "bm25_docs",    ["relevant", "irrelevant"]),
            patch.object(server, "bm25_sources", ["s0", "s1"]),
        ):
            mock_bm25.get_scores.return_value = [0.5, 0.0]
            docs, _ = _bm25_search("query")
        assert "irrelevant" not in docs
