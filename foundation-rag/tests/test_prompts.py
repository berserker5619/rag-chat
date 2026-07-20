"""Tests for prompt-building utilities in agent_prompt.py."""

from agent_prompt import build_agent_prompt, build_synthesis_prompt, SYSTEM_PROMPT


# ── SYSTEM_PROMPT sanity checks ───────────────────────────────────────────────

class TestSystemPrompt:
    def test_is_a_non_empty_string(self):
        assert isinstance(SYSTEM_PROMPT, str)
        assert len(SYSTEM_PROMPT) > 100

    def test_mentions_both_tools(self):
        assert "lookup_subject" in SYSTEM_PROMPT
        assert "search_archive" in SYSTEM_PROMPT

    def test_instructs_react_format(self):
        assert "THOUGHT" in SYSTEM_PROMPT
        assert "ACTION" in SYSTEM_PROMPT
        assert "FINAL_ANSWER" in SYSTEM_PROMPT


# ── build_agent_prompt ────────────────────────────────────────────────────────

class TestBuildAgentPrompt:
    def test_returns_string(self):
        result = build_agent_prompt("who is Bundy?", steps=[], history=None, searches_remaining=0)
        assert isinstance(result, str)

    def test_contains_question(self):
        result = build_agent_prompt("Who is Jeffrey Dahmer?", steps=[], searches_remaining=0)
        assert "Jeffrey Dahmer" in result

    def test_empty_steps_no_archive_section(self):
        result = build_agent_prompt("q?", steps=[], searches_remaining=0)
        assert "ARCHIVE QUERIES SO FAR" not in result

    def test_steps_with_observations_adds_archive_section(self):
        steps = [{"action": "lookup_subject", "input": "Bundy",
                  "observation": "Bundy was active 1974-1978."}]
        result = build_agent_prompt("q?", steps=steps, searches_remaining=0)
        assert "ARCHIVE QUERIES SO FAR" in result

    def test_searches_remaining_prompts_more_queries(self):
        # The searches_remaining block only renders when there are completed steps
        steps = [{"action": "lookup_subject", "input": "A", "observation": "obs A"}]
        result = build_agent_prompt("q?", steps=steps, searches_remaining=2)
        assert "2 more time" in result

    def test_searches_remaining_zero_with_enough_data_prompts_final_answer(self):
        steps = [
            {"action": "lookup_subject", "input": "A", "observation": "obs A"},
            {"action": "lookup_subject", "input": "B", "observation": "obs B"},
        ]
        result = build_agent_prompt("q?", steps=steps, searches_remaining=0)
        assert "FINAL_ANSWER" in result

    def test_history_included_in_prompt(self):
        history = [
            {"role": "user",      "content": "previous question"},
            {"role": "assistant", "content": "previous answer that was very detailed"},
        ]
        result = build_agent_prompt("q?", steps=[], history=history, searches_remaining=0)
        assert "previous question" in result

    def test_empty_history_no_previous_queries_header(self):
        result = build_agent_prompt("q?", steps=[], history=[], searches_remaining=0)
        assert "PREVIOUS QUERIES" not in result


# ── build_synthesis_prompt ────────────────────────────────────────────────────

class TestBuildSynthesisPrompt:
    def test_returns_string(self):
        result = build_synthesis_prompt("q?", steps=[])
        assert isinstance(result, str)

    def test_contains_question(self):
        result = build_synthesis_prompt("Who was Charles Manson?", steps=[])
        assert "Charles Manson" in result

    def test_includes_observations_from_steps(self):
        steps = [{"action": "lookup_subject", "input": "Manson",
                  "observation": "Manson led the Family cult."}]
        result = build_synthesis_prompt("q?", steps=steps)
        assert "Manson led the Family cult." in result

    def test_excludes_system_observations(self):
        steps = [
            {"action": "lookup_subject", "input": "A", "observation": "real data"},
            {"action": "lookup_subject", "input": "B",
             "observation": "System: You must query more."},
        ]
        result = build_synthesis_prompt("q?", steps=steps)
        assert "real data" in result
        assert "System: You must query more." not in result

    def test_no_observations_uses_fallback_text(self):
        result = build_synthesis_prompt("q?", steps=[])
        assert "No data retrieved." in result

    def test_history_included_when_provided(self):
        history = [
            {"role": "user",      "content": "prior q"},
            {"role": "assistant", "content": "prior answer text here"},
        ]
        result = build_synthesis_prompt("q?", steps=[], history=history)
        assert "prior q" in result
