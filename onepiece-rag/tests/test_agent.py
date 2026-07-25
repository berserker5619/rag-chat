"""ReAct agent pure logic: response parsing and search budgeting."""

from agent import _parse, _max_searches


# ── _parse ────────────────────────────────────────────────────────────────────

class TestParse:
    def test_thought_only(self):
        out = _parse("THOUGHT: I should look up Luffy first.")
        assert out["thought"] == "I should look up Luffy first."
        assert "action" not in out

    def test_action_and_input(self):
        out = _parse("THOUGHT: look him up\nACTION: lookup\nINPUT: Monkey D. Luffy")
        assert out["action"] == "lookup"
        assert out["input"] == "Monkey D. Luffy"

    def test_final_answer(self):
        out = _parse("FINAL_ANSWER: Luffy is the captain of the Straw Hats.")
        assert out["final_answer"] == "Luffy is the captain of the Straw Hats."

    def test_input_takes_only_first_line(self):
        out = _parse("ACTION: search_wiki\nINPUT: Will of D\nsome trailing commentary")
        assert out["input"] == "Will of D"

    def test_case_insensitive_labels(self):
        out = _parse("thought: hmm\naction: lookup\ninput: Zoro")
        assert out["action"] == "lookup"
        assert out["input"] == "Zoro"

    def test_empty_text_returns_empty_dict(self):
        assert _parse("") == {}


# ── _max_searches ─────────────────────────────────────────────────────────────

class TestMaxSearches:
    def test_simple_question_gets_one(self):
        assert _max_searches("Who is Luffy?", "onepiece") == 1

    def test_two_subject_comparison_gets_two(self):
        assert _max_searches("Compare Luffy and Zoro", "all") == 2

    def test_three_subject_comparison_gets_four(self):
        assert _max_searches("Compare Luffy, Zoro and Naruto", "all") == 4

    def test_cross_universe_comparison_gets_six(self):
        assert _max_searches("Compare power systems across all universes", "all") == 6

    def test_cross_universe_keyword_ignored_when_not_all(self):
        # Scoped to a single universe: never fan out to 6.
        assert _max_searches("Compare power across all series", "onepiece") <= 4
