"""
Unit tests for PersonaSpec registry, continuity detection, and prompt builders.
"""

from __future__ import annotations

import pytest

from personas import PERSONAS, get_persona


def test_persona_registry_contents():
    assert set(PERSONAS.keys()) == {"omniverse", "otakuai", "darkarchive"}
    assert get_persona("OMNIVERSE").id == "omniverse"
    assert get_persona("otakuai").id == "otakuai"
    assert get_persona("darkarchive").id == "darkarchive"
    with pytest.raises(KeyError):
        get_persona("nonexistent")


def test_omniverse_continuity_and_comparison():
    spec = get_persona("omniverse")
    assert spec.has_continuity is True
    assert "canon" in spec.continuities
    assert "legends" in spec.continuities
    assert spec.detect_continuity("Tell me about Luke in Legends") == "legends"
    assert spec.detect_continuity("How does Spider-Man work in Earth-616?") == "earth-616"
    assert spec.detect_continuity("Tell me about Tatooine") is None
    assert spec.is_comparison("Compare Thrawn in Canon vs Legends") is True
    assert spec.is_comparison("Who built the Death Star?") is False
    assert {"all", "starwars", "marvel", "dc"} == spec.valid_universes()


def test_otakuai_and_darkarchive_specs():
    otaku = get_persona("otakuai")
    assert otaku.has_continuity is False
    assert otaku.detect_continuity("Legends") is None
    assert otaku.is_comparison("Naruto vs Luffy who would win") is True
    assert "onepiece" in otaku.valid_universes()
    assert "all" in otaku.valid_universes()

    dark = get_persona("darkarchive")
    assert dark.has_continuity is False
    assert dark.detect_continuity("Canon") is None
    assert dark.is_comparison("Compare Sinaloa Cartel vs Medellin Cartel") is True
    assert dark.valid_universes() == {"darkarchive"}


def test_prompt_builders_all_personas():
    chunks = [("Sample evidence text.", "Sample Source")]
    history = [{"role": "user", "content": "Earlier question"}]
    scratchpad = [
        {"type": "thought", "content": "Need facts"},
        {"type": "action", "tool": "lookup", "input": "Target"},
        {"type": "observation", "content": "Observed fact."},
    ]

    # Omniverse dialectic + continuity prompt
    omni = get_persona("omniverse")
    chat_p = omni.build_chat_prompt(
        question="Compare Thrawn",
        chunks=chunks,
        history=history,
        memories_block="\nUser Memory:\n- Likes Legends\n",
        universe="starwars",
        dialectic_blocks={"continuities": ["canon", "legends"]},
    )
    assert "Omniverse" in chat_p
    assert "Star Wars Canon" in chat_p
    assert "Star Wars Legends" in chat_p
    assert "Likes Legends" in chat_p
    assert "compare_continuities" in omni.build_agent_prompt("Compare Thrawn", history, scratchpad)
    assert "Observed fact." in omni.build_synthesis_prompt("Compare Thrawn", history, scratchpad)

    # OtakuAI
    otaku = get_persona("otakuai")
    otaku_chat = otaku.build_chat_prompt("Who is Luffy?", chunks, history, universe="onepiece")
    assert "One Piece" in otaku_chat
    assert "Sample evidence text." in otaku_chat
    assert "OtakuAI" in otaku.build_agent_prompt("Who is Luffy?", history, scratchpad, universe="onepiece")
    assert "Observed fact." in otaku.build_synthesis_prompt("Who is Luffy?", history, scratchpad)

    # Dark Archive
    dark = get_persona("darkarchive")
    dark_chat = dark.build_chat_prompt("What was Heaven's Gate?", chunks, history, universe="darkarchive")
    assert "VOID" in dark_chat
    assert "Document: Sample Source" in dark_chat
    assert "lookup_subject" in dark.build_agent_prompt("Heaven's Gate", history, scratchpad)
    assert "Observed fact." in dark.build_synthesis_prompt("Heaven's Gate", history, scratchpad)


def test_use_groq_flag_resolution():
    from config import resolve_llm_backend

    assert resolve_llm_backend({"USE_GROQ": "true"}) == "groq"
    assert resolve_llm_backend({"USE_GROQ": "TRUE"}) == "groq"
    assert resolve_llm_backend({"USE_GROQ": "1"}) == "groq"
    assert resolve_llm_backend({"USE_GROQ": "false"}) == "ollama"
    assert resolve_llm_backend({"USE_GROQ": "0"}) == "ollama"
    assert resolve_llm_backend({"USE_GROQ": ""}) == "ollama"
    assert resolve_llm_backend({"USE_GROQ": "false", "LLM_BACKEND": "groq"}) == "ollama"
    assert resolve_llm_backend({"LLM_BACKEND": "ollama"}) == "ollama"
    assert resolve_llm_backend({}) == "groq"
