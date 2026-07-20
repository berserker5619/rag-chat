"""Tests for the tool invocation layer (tools.py)."""

import pytest
import tools
from tools import call_tool, init_tools, TOOLS


# ── TOOLS registry ────────────────────────────────────────────────────────────

class TestToolsRegistry:
    def test_lookup_subject_registered(self):
        assert "lookup_subject" in TOOLS

    def test_search_archive_registered(self):
        assert "search_archive" in TOOLS

    def test_each_tool_has_description(self):
        for name, info in TOOLS.items():
            assert "description" in info, f"{name} missing description"
            assert len(info["description"]) > 5

    def test_each_tool_has_input_hint(self):
        for name, info in TOOLS.items():
            assert "input_hint" in info, f"{name} missing input_hint"


# ── init_tools / call_tool ────────────────────────────────────────────────────

class TestCallTool:
    def setup_method(self):
        self.retrieve_calls = []
        self.lookup_calls   = []

        def fake_retrieve(query):
            self.retrieve_calls.append(query)
            return ([f"retrieved: {query}"] * 6, [f"src-r"] * 6)

        def fake_lookup(name):
            self.lookup_calls.append(name)
            return ([f"looked up: {name}"] * 6, [f"src-l"] * 6)

        init_tools(fake_retrieve, fake_lookup)

    def test_search_archive_calls_retrieve(self):
        call_tool("search_archive", "serial killers")
        assert "serial killers" in self.retrieve_calls

    def test_lookup_subject_calls_lookup(self):
        call_tool("lookup_subject", "Ted Bundy")
        assert "Ted Bundy" in self.lookup_calls

    def test_search_archive_does_not_call_lookup(self):
        call_tool("search_archive", "cartel methods")
        assert not self.lookup_calls

    def test_lookup_subject_does_not_call_retrieve(self):
        call_tool("lookup_subject", "Sinaloa Cartel")
        assert not self.retrieve_calls

    def test_result_is_dict_with_text_and_sources(self):
        result = call_tool("search_archive", "query")
        assert "text" in result
        assert "sources" in result

    def test_text_is_string(self):
        result = call_tool("lookup_subject", "Bundy")
        assert isinstance(result["text"], str)

    def test_chunks_capped_at_four(self):
        # fake_retrieve returns 6 docs — call_tool should pass through at most 4
        result = call_tool("search_archive", "query")
        chunks = result["text"].split("\n\n")
        assert len(chunks) <= 4

    def test_sources_capped_at_four(self):
        result = call_tool("lookup_subject", "Dahmer")
        assert len(result["sources"]) <= 4

    def test_unknown_tool_raises_value_error(self):
        with pytest.raises(ValueError, match="Unknown tool"):
            call_tool("hack_database", "malicious input")

    def test_inline_retrieve_fn_overrides_global(self):
        custom_calls = []

        def custom_retrieve(q):
            custom_calls.append(q)
            return (["custom doc"], ["custom src"])

        call_tool("search_archive", "q", retrieve_fn=custom_retrieve)
        assert custom_calls == ["q"]
        assert not self.retrieve_calls  # global was not called

    def test_inline_lookup_fn_overrides_global(self):
        custom_calls = []

        def custom_lookup(n):
            custom_calls.append(n)
            return (["custom doc"], ["custom src"])

        call_tool("lookup_subject", "Manson", lookup_fn=custom_lookup)
        assert custom_calls == ["Manson"]
        assert not self.lookup_calls
