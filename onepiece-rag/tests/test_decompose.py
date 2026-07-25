"""Multi-entity query decomposition and universe-hint stripping (new logic)."""

from server import _extract_entities, _decompose, _strip_universe_hint


# ── _extract_entities ─────────────────────────────────────────────────────────

class TestExtractEntities:
    def test_pulls_multiword_proper_nouns(self):
        ents = _extract_entities("How would Light Yagami beat Monkey D. Luffy?")
        assert "Light Yagami" in ents
        assert "Monkey D. Luffy" in ents

    def test_drops_leading_question_word(self):
        # "Who" is a stopword and must not be glued onto the entity.
        ents = _extract_entities("Who is Madara Uchiha")
        assert "Madara Uchiha" in ents
        assert "Who Madara Uchiha" not in ents

    def test_ignores_short_tokens(self):
        # Single-letter "L" is below the length floor and dropped.
        ents = _extract_entities("Compare L and Shikamaru")
        assert "Shikamaru" in ents
        assert "L" not in ents

    def test_caps_at_four_entities(self):
        ents = _extract_entities("Aaa Bbb Ccc Ddd Eee Fff")
        assert len(ents) <= 4

    def test_no_duplicates(self):
        ents = _extract_entities("Luffy vs Luffy")
        assert ents.count("Luffy") == 1


# ── _decompose ────────────────────────────────────────────────────────────────

class TestDecompose:
    def test_non_comparison_stays_single(self):
        assert _decompose("Who is Monkey D. Luffy?") == ["Who is Monkey D. Luffy?"]

    def test_comparison_splits_into_entities(self):
        subqs = _decompose("Compare Luffy and Naruto Uzumaki")
        assert subqs[0] == "Compare Luffy and Naruto Uzumaki"      # original kept first
        assert "Luffy" in subqs and "Naruto Uzumaki" in subqs

    def test_vs_triggers_decomposition(self):
        subqs = _decompose("Zoro vs Sanji")
        assert len(subqs) > 1
        assert "Zoro" in subqs and "Sanji" in subqs

    def test_comparison_word_but_single_entity_stays_single(self):
        # "compare" present but only one proper noun → not worth splitting.
        assert _decompose("Compare Luffy to himself") == ["Compare Luffy to himself"]

    def test_original_query_always_first(self):
        subqs = _decompose("Who is stronger, Itachi or Madara Uchiha?")
        assert subqs[0].startswith("Who is stronger")


# ── _strip_universe_hint ──────────────────────────────────────────────────────

class TestStripUniverseHint:
    def test_no_hint_returns_name_and_none(self):
        assert _strip_universe_hint("Roronoa Zoro") == ("Roronoa Zoro", None)

    def test_death_note_hint_scopes_and_strips(self):
        name, key = _strip_universe_hint("L Death Note")
        assert key == "deathnote"
        assert "death note" not in name.lower()

    def test_aot_alias_maps_to_key(self):
        _, key = _strip_universe_hint("Eren AOT")
        assert key == "aot"

    def test_attack_on_titan_phrase_maps_to_aot(self):
        _, key = _strip_universe_hint("Levi Attack on Titan")
        assert key == "aot"
