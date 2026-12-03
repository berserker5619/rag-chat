"""Unit tests for Omniverse ReAct agent loop, prompt builders, and fallback logic."""

from unittest.mock import MagicMock, patch
import groq
import pytest

import agent
from agent_prompt import build_agent_prompt, build_synthesis_prompt


def _fake_stream(tokens: list[str]):
    chunks = []
    for t in tokens:
        c = MagicMock()
        c.choices = [MagicMock(delta=MagicMock(content=t))]
        chunks.append(c)
    return iter(chunks)


def test_parse_thought_action_and_final_answer():
    parsed = agent._parse(
        "THOUGHT: Check Thrawn in Legends.\nACTION: lookup('Grand Admiral Thrawn | legends')"
    )
    assert parsed["thought"] == "Check Thrawn in Legends."
    assert parsed["tool"] == "lookup"
    assert parsed["input"] == "Grand Admiral Thrawn | legends"

    parsed_cmp = agent._parse(
        "THOUGHT: Compare realities.\nACTION: compare_continuities(Gwen Stacy)"
    )
    assert parsed_cmp["tool"] == "compare_continuities"
    assert parsed_cmp["input"] == "Gwen Stacy"

    parsed_final = agent._parse(
        "THOUGHT: I have all facts.\nFINAL_ANSWER: Canon: Peridea. Legends: Bilbringi."
    )
    assert parsed_final["final_answer"] == "Canon: Peridea. Legends: Bilbringi."


def test_max_searches_scales_for_comparisons():
    assert agent._max_searches("Compare Thrawn in Canon vs Legends") == 4
    assert agent._max_searches("Who would win: Darkseid or Thanos?") == 4
    assert agent._max_searches("Who is Darth Vader?") == 2


def test_agent_prompt_and_synthesis_prompt_include_scope_and_scratchpad():
    scratchpad = [
        {"type": "thought", "content": "Look up Thrawn"},
        {"type": "action", "tool": "compare_continuities", "input": "Thrawn"},
        {"type": "observation", "content": "Canon: Peridea. Legends: Bilbringi."},
    ]
    history = [{"role": "user", "content": "Tell me about Star Wars"}]

    ap = build_agent_prompt("How did Thrawn die?", history, scratchpad, universe="starwars")
    assert "Star Wars" in ap and "canon, legends" in ap
    assert "ACTION: compare_continuities(Thrawn)" in ap
    assert "OBSERVATION: Canon: Peridea." in ap

    sp = build_synthesis_prompt("How did Thrawn die?", history, scratchpad, universe="all")
    assert "Multiverse" in sp
    assert "Canon: Peridea. Legends: Bilbringi." in sp


def test_run_agent_executes_tools_deduplicates_and_streams_synthesis():
    llm_calls = iter([
        "THOUGHT: Compare Thrawn across timelines.\nACTION: compare_continuities(Grand Admiral Thrawn)",
        # Repeated identical call should break out of loop and synthesize
        "THOUGHT: Check again.\nACTION: compare_continuities(Grand Admiral Thrawn)",
    ])

    def fake_compare(entity):
        return (
            ["### Star Wars Canon\nExiled to Peridea.", "### Star Wars Legends\nKilled by Rukh."],
            ["[Star Wars Canon] Thrawn", "[Star Wars Legends] Thrawn/Legends"],
        )

    with patch.object(agent, "_llm_call", side_effect=lambda _p: next(llm_calls)), \
         patch.object(agent, "_llm_stream", return_value=iter(["Canon: ", "Peridea."])):
        events = list(agent.run_agent(
            "How did Grand Admiral Thrawn die?",
            universe="starwars",
            compare_fn=fake_compare,
        ))

    types = [e["type"] for e in events]
    assert "thought" in types
    assert types.count("action") == 1  # duplicate call stopped
    assert "observation" in types
    assert types.count("answer_token") == 2
    final = events[-1]
    assert final["type"] == "final_answer"
    assert final["content"] == "Canon: Peridea."
    assert len(final["sources"]) == 2


def test_run_agent_returns_direct_final_answer_after_search():
    llm_calls = iter([
        "THOUGHT: Look up Vader.\nACTION: lookup(Darth Vader)",
        "THOUGHT: Ready.\nFINAL_ANSWER: Darth Vader was Anakin Skywalker.",
    ])
    with patch.object(agent, "_llm_call", side_effect=lambda _p: next(llm_calls)):
        events = list(agent.run_agent(
            "Who is Darth Vader?",
            lookup_fn=lambda n, c=None: (["Anakin Skywalker became Darth Vader."], ["Darth Vader"]),
        ))
    assert events[-1]["type"] == "final_answer"
    assert "Anakin Skywalker" in events[-1]["content"]


def test_agent_with_fallback_handles_rate_limit_and_api_error():
    req = MagicMock()
    resp = MagicMock(status_code=429)
    rl_err = groq.RateLimitError("rate limited", response=resp, body=None)

    attempts = {"n": 0}
    def flaky():
        attempts["n"] += 1
        raise rl_err

    out = agent._with_fallback(flaky, lambda: "local-ok", retries=1, wait=0.0)
    assert out == "local-ok"
    assert attempts["n"] == 2

    nf_err = groq.NotFoundError("model retired", response=MagicMock(status_code=404), body=None)
    out2 = agent._with_fallback(lambda: (_ for _ in ()).throw(nf_err), lambda: "fallback-404")
    assert out2 == "fallback-404"

    with pytest.raises(groq.NotFoundError):
        agent._with_fallback(lambda: (_ for _ in ()).throw(nf_err), None)
