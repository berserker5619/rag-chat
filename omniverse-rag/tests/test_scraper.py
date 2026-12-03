"""Unit tests for Omniverse Fandom scraper wikitext parsing, continuity tagging, and chunking."""

from scrape_wiki import (
    _chunk_words,
    _clean_wikitext,
    _detect_wikitext_continuity,
    _is_junk_title,
    _unwrap_database_templates,
)


def test_unwrap_database_templates_extracts_marvel_and_dc_prose_with_nested_links():
    raw = """{{Marvel Database:Character Template
| Image = Spider-Man.png
| NameRef = <ref>Amazing Fantasy #15</ref>
| RealName = Peter Benjamin Parker
| HistoryText = Bitten by a [[Radioactive Spider (Earth-616)|radioactive spider]], Peter became {{Quote|With great power|Uncle Ben}} Spider-Man in [[New York City|NYC]].
| Powers = Wall-crawling, spider-sense, and superhuman agility across [[Manhattan|New York]].
| StoryTitle1 = If This Be My Destiny
| Synopsis1 = Spider-Man lifts the heavy machinery to save Aunt May's life.
}}"""
    unwrapped = _unwrap_database_templates(raw)
    assert "Peter Benjamin Parker" in unwrapped
    assert "Spider-Man in [[New York City|NYC]]" in unwrapped
    assert "Wall-crawling, spider-sense" in unwrapped
    assert "If This Be My Destiny" in unwrapped
    assert "lifts the heavy machinery" in unwrapped
    assert "Spider-Man.png" not in unwrapped
    assert "NameRef" not in unwrapped

    cleaned = _clean_wikitext(raw)
    assert "radioactive spider" in cleaned
    assert "NYC" in cleaned
    assert "{{" not in cleaned
    assert "<ref>" not in cleaned


def test_clean_wikitext_strips_refs_templates_files_and_categories():
    raw = """{{Top|leg}}
'''Luke Skywalker'''<ref name="rotj">Return of the Jedi</ref> was a [[Jedi Master|Jedi]].
[[File:Luke.jpg|thumb|Luke]]
[[Category:Legends characters]]
== Biography ==
He fought [[Darth Vader]] on the second Death Star."""
    cleaned = _clean_wikitext(raw)
    assert "Luke Skywalker was a Jedi." in cleaned
    assert "He fought Darth Vader" in cleaned
    assert "File:" not in cleaned
    assert "Category:" not in cleaned
    assert "Return of the Jedi" not in cleaned


def test_detect_wikitext_continuity_starwars_marvel_dc():
    # Star Wars templates & categories
    assert _detect_wikitext_continuity("Thrawn", "{{Top|leg|canon=Thrawn}}\nText", "starwars") == "legends"
    assert _detect_wikitext_continuity("Thrawn", "{{Top|canon}}\nText", "starwars") == "canon"
    assert _detect_wikitext_continuity("Luke/Legends", "Plain text", "starwars") == "legends"

    # Marvel
    assert _detect_wikitext_continuity("Tony Stark (Earth-199999)", "Text", "marvel") == "mcu"
    assert _detect_wikitext_continuity("Miles Morales (Earth-1610)", "Text", "marvel") == "ultimate"
    assert _detect_wikitext_continuity("Peter Parker (Earth-616)", "Text", "marvel") == "earth-616"

    # DC
    assert _detect_wikitext_continuity("Bruce Wayne (Prime Earth)", "Text", "dc") == "prime-earth"
    assert _detect_wikitext_continuity("Bruce Wayne (New Earth)", "Text", "dc") == "prime-earth"
    assert _detect_wikitext_continuity("Superman (Injustice)", "Text", "dc") == "elseworlds"
    assert _detect_wikitext_continuity("Darkseid (DC Extended Universe)", "Text", "dc") == "elseworlds"
    assert _detect_wikitext_continuity("Jay Garrick (Earth-Two)", "Text", "dc") == "elseworlds"


def test_is_junk_title_filters_galleries_and_disambiguations():
    assert _is_junk_title("Batman (Prime Earth)/Gallery") is True
    assert _is_junk_title("Luke Skywalker/Quotes") is True
    assert _is_junk_title("Spider-Man/Appearances") is True
    assert _is_junk_title("Thrawn (disambiguation)") is True
    assert _is_junk_title("List of Star Wars planets") is True
    assert _is_junk_title("Grand Admiral Thrawn") is False
    assert _is_junk_title("Batman (Prime Earth)") is False


def test_chunk_words_skips_short_stubs_and_overlaps_long_text():
    assert _chunk_words("Stub", "Too short to index.") == []

    medium = " ".join(f"word{i}" for i in range(60))
    single = _chunk_words("Hero", medium, size=100, overlap=20)
    assert len(single) == 1
    assert single[0].startswith("Hero: ")

    long_text = " ".join(f"w{i}" for i in range(250))
    chunks = _chunk_words("Epic", long_text, size=100, overlap=20)
    assert len(chunks) >= 3
    assert all(c.startswith("Epic: ") for c in chunks)
