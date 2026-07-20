"""Tests for the ReAct agent (agent.py)."""

from unittest.mock import patch

import pytest

from agent import _parse, _max_searches, run_agent


# ── _parse ────────────────────────────────────────────────────────────────────

class TestParse:
    def test_extracts_thought(self):
        text = "THOUGHT: I need to look up Bundy\nACTION: lookup_subject\nINPUT: Ted Bundy"
        r = _parse(text)
        assert r.get("thought") == "I need to look up Bundy"

    def test_extracts_action(self):
        text = "THOUGHT: something\nACTION: lookup_subject\nINPUT: Ted Bundy"
        assert _parse(text).get("action") == "lookup_subject"

    def test_extracts_input_stops_at_first_line(self):
        text = "THOUGHT: t\nACTION: lookup_subject\nINPUT: Ted Bundy\nOBSERVATION: data"
        assert _parse(text).get("input") == "Ted Bundy"

    def test_extracts_final_answer(self):
        text = "THOUGHT: done\nFINAL_ANSWER: Bundy was convicted in 1979."
        r = _parse(text)
        assert r.get("final_answer") == "Bundy was convicted in 1979."

    def test_multiline_final_answer_captured_in_full(self):
        text = "THOUGHT: ready\nFINAL_ANSWER: Line one.\nLine two.\nLine three."
        fa = _parse(text).get("final_answer", "")
        assert "Line one." in fa
        assert "Line two." in fa

    def test_empty_string_returns_empty_dict(self):
        assert _parse("") == {}

    def test_missing_action_not_in_result(self):
        r = _parse("THOUGHT: just thinking")
        assert "action" not in r
        assert "final_answer" not in r

    def test_case_insensitive_keys(self):
        text = "thought: pondering\naction: search_archive\ninput: serial killers"
        r = _parse(text)
        assert r.get("thought") == "pondering"
        assert r.get("action") == "search_archive"

    def test_search_archive_action_recognized(self):
        text = "THOUGHT: t\nACTION: search_archive\nINPUT: cult recruitment tactics"
        assert _parse(text).get("action") == "search_archive"


# ── _max_searches ─────────────────────────────────────────────────────────────

class TestMaxSearches:
    def test_simple_lookup_returns_one(self):
        assert _max_searches("who is Ted Bundy?") == 1

    def test_compare_keyword_increases_count(self):
        assert _max_searches("compare Bundy vs Dahmer") > 1

    def test_versus_keyword_triggers_increase(self):
        assert _max_searches("Bundy versus Dahmer") > 1

    def test_rank_keyword_triggers_increase(self):
        assert _max_searches("rank the most prolific serial killers") > 1

    def test_more_subjects_means_more_searches(self):
        one   = _max_searches("who is Ted Bundy")
        three = _max_searches("compare Bundy, Dahmer and Gacy")
        assert three >= one

    def test_result_capped_at_four(self):
        # Even a very complex comparison should not exceed 4
        q = "compare Bundy, Dahmer, Gacy, Manson, and Ramirez — rank them all"
        assert _max_searches(q) <= 4

    def test_non_comparison_always_returns_one(self):
        for q in ("who was Jonestown?", "what is the Sinaloa Cartel?", "history of the Rwandan genocide"):
            assert _max_searches(q) == 1


# ── run_agent ─────────────────────────────────────────────────────────────────

def _fake_retrieve(query):
    return (["Relevant archive text about " + query + "."], ["Wikipedia/Source"])


class TestRunAgent:
    def _llm_returning(self, *responses):
        """Return a side-effect function that cycles through responses."""
        it = iter(responses)
        def fake(prompt, on_retry=None):
            try:
                return next(it)
            except StopIteration:
                return responses[-1]
        return fake

    def _fake_stream(self, tokens):
        """Return a _llm_stream-compatible generator function."""
        def gen(prompt, on_retry=None):
            yield from tokens
        return gen

    def test_yields_thought_before_action(self):
        llm_out = "THOUGHT: I must look this up\nACTION: lookup_subject\nINPUT: Ted Bundy"

        with (
            patch("agent._llm",        side_effect=self._llm_returning(llm_out)),
            patch("agent._llm_stream", side_effect=self._fake_stream(["answer"])),
            patch("agent.call_tool",   return_value={"text": "doc text", "sources": ["src"]}),
        ):
            events = list(run_agent("Who was Ted Bundy?",
                                    retrieve_fn=_fake_retrieve, lookup_fn=_fake_retrieve))

        types = [e["type"] for e in events]
        assert "thought" in types
        thought_idx = next(i for i, e in enumerate(events) if e["type"] == "thought")
        action_idx  = next((i for i, e in enumerate(events) if e["type"] == "action"), len(events))
        assert thought_idx < action_idx

    def test_yields_observation_after_tool_call(self):
        llm_out = "THOUGHT: look up\nACTION: lookup_subject\nINPUT: Ted Bundy"

        with (
            patch("agent._llm",        side_effect=self._llm_returning(llm_out)),
            patch("agent._llm_stream", side_effect=self._fake_stream(["synthesised answer"])),
            patch("agent.call_tool",   return_value={"text": "Bundy doc.", "sources": ["src"]}),
        ):
            events = list(run_agent("Who was Ted Bundy?",
                                    retrieve_fn=_fake_retrieve, lookup_fn=_fake_retrieve))

        types = [e["type"] for e in events]
        assert "action" in types
        assert "observation" in types

    def test_always_produces_final_answer(self):
        llm_out = "THOUGHT: check archive\nACTION: search_archive\nINPUT: serial killers"

        with (
            patch("agent._llm",        side_effect=self._llm_returning(llm_out)),
            patch("agent._llm_stream", side_effect=self._fake_stream(["The answer is X."])),
            patch("agent.call_tool",   return_value={"text": "doc", "sources": ["src"]}),
        ):
            events = list(run_agent("Who were the most prolific serial killers?",
                                    retrieve_fn=_fake_retrieve, lookup_fn=_fake_retrieve))

        types = [e["type"] for e in events]
        assert "final_answer" in types

    def test_final_answer_contains_synthesised_text(self):
        llm_out = "THOUGHT: search\nACTION: search_archive\nINPUT: genocide"

        with (
            patch("agent._llm",        side_effect=self._llm_returning(llm_out)),
            patch("agent._llm_stream", side_effect=self._fake_stream(["Synthesised", " content."])),
            patch("agent.call_tool",   return_value={"text": "doc", "sources": ["s"]}),
        ):
            events = list(run_agent("q?", retrieve_fn=_fake_retrieve, lookup_fn=_fake_retrieve))

        fa = next(e for e in events if e["type"] == "final_answer")
        assert "Synthesised" in fa["content"] or " content." in fa["content"]

    def test_tool_error_is_captured_in_observation(self):
        llm_out = "THOUGHT: look up\nACTION: lookup_subject\nINPUT: Someone"

        with (
            patch("agent._llm",        side_effect=self._llm_returning(llm_out)),
            patch("agent._llm_stream", side_effect=self._fake_stream(["fallback answer"])),
            patch("agent.call_tool",   side_effect=RuntimeError("tool exploded")),
        ):
            events = list(run_agent("q?", retrieve_fn=_fake_retrieve, lookup_fn=_fake_retrieve))

        obs_events = [e for e in events if e["type"] == "observation"]
        assert obs_events, "Expected at least one observation event"
        assert "Tool error" in obs_events[0]["content"]

    def test_max_steps_still_yields_final_answer(self):
        # LLM keeps searching without reaching FINAL_ANSWER → max_steps → synthesis
        llm_out = "THOUGHT: more info needed\nACTION: search_archive\nINPUT: query"

        with (
            patch("agent._llm",        side_effect=self._llm_returning(llm_out)),
            patch("agent._llm_stream", side_effect=self._fake_stream(["Max-step answer."])),
            patch("agent.call_tool",   return_value={"text": "doc", "sources": ["src"]}),
            patch("agent.MAX_STEPS",   2),
        ):
            events = list(run_agent("complex q?",
                                    retrieve_fn=_fake_retrieve, lookup_fn=_fake_retrieve))

        types = [e["type"] for e in events]
        assert "final_answer" in types

    def test_llm_failure_yields_error_event(self):
        with (
            patch("agent._llm", side_effect=RuntimeError("LLM unreachable")),
        ):
            events = list(run_agent("q?", retrieve_fn=_fake_retrieve, lookup_fn=_fake_retrieve))

        assert events[0]["type"] == "error"
        assert "LLM call failed" in events[0]["content"]

    def test_sources_appear_in_final_answer(self):
        llm_out = "THOUGHT: look\nACTION: lookup_subject\nINPUT: Bundy"

        with (
            patch("agent._llm",        side_effect=self._llm_returning(llm_out)),
            patch("agent._llm_stream", side_effect=self._fake_stream(["answer"])),
            patch("agent.call_tool",   return_value={"text": "doc", "sources": ["Wikipedia/Bundy"]}),
        ):
            events = list(run_agent("Who was Bundy?",
                                    retrieve_fn=_fake_retrieve, lookup_fn=_fake_retrieve))

        fa = next(e for e in events if e["type"] == "final_answer")
        assert "Wikipedia/Bundy" in fa["sources"]
