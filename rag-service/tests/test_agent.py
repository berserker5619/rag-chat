"""
Tests for the unified ReAct agent (`agent.py`) across personas.
"""

from __future__ import annotations

import threading
from types import SimpleNamespace

import groq
import httpx

from agent import _llm_stream, _parse, call_tool, run_agent
from personas import get_persona
from rag_core import LLMClients
from tests.conftest import FakeLLMClient, FakeStream


def test_call_tool_continuity_splitting_for_omniverse():
    spec = get_persona("omniverse")
    seen: list[tuple[str, str | None]] = []

    def lookup_fn(name: str, continuity: str | None = None):
        seen.append((name, continuity))
        return [f"Info on {name} ({continuity})"], [name]

    res = call_tool(spec, "lookup", "Grand Admiral Thrawn | legends", lookup_fn=lookup_fn)
    assert seen == [("Grand Admiral Thrawn", "legends")]
    assert "legends" in res["text"]
    assert res["sources"] == ["Grand Admiral Thrawn"]


def test_run_agent_otakuai_and_darkarchive():
    for persona_id, tool_name, subject in (
        ("otakuai", "lookup", "Naruto Uzumaki"),
        ("darkarchive", "lookup_subject", "Heaven's Gate"),
    ):
        spec = get_persona(persona_id)
        turns = {"n": 0}

        def handler(**kwargs):
            turns["n"] += 1
            if turns["n"] == 1:
                txt = f"THOUGHT: Look up subject.\nACTION: {tool_name}({subject})"
            else:
                txt = f"THOUGHT: Done.\nFINAL_ANSWER: Verified details on {subject}."
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=txt))]
            )

        clients = LLMClients(
            client=FakeLLMClient(handler=handler),
            chat_model="fake-model",
            fallback_client=None,
            fallback_model=None,
        )
        events = list(
            run_agent(
                spec,
                f"Tell me about {subject}",
                lookup_fn=lambda q: ([f"Archive entry for {q}"], [q]),
                llm_clients=clients,
            )
        )
        assert any(e["type"] == "action" and e["tool"] == tool_name for e in events)
        finals = [e for e in events if e["type"] == "final_answer"]
        assert len(finals) == 1
        assert subject in finals[0]["content"]
        assert finals[0]["sources"] == [subject]


def test_run_agent_respects_cancel_event():
    spec = get_persona("omniverse")
    cancel = threading.Event()
    cancel.set()

    clients = LLMClients(
        client=FakeLLMClient(response_text="Should never be called"),
        chat_model="fake-model",
        fallback_client=None,
        fallback_model=None,
    )
    events = list(run_agent(spec, "Who is Thrawn?", llm_clients=clients, cancel_event=cancel))
    assert events == []
    assert clients.client.completions.calls == []


def test_run_agent_falls_back_to_ollama_on_groq_api_error():
    spec = get_persona("omniverse")

    def broken_primary(**kwargs):
        req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        raise groq.APIError("Groq failure", request=req, body=None)

    def fallback_handler(**kwargs):
        if kwargs.get("stream"):
            return FakeStream(["Ollama ", "synthesis ", "complete."])
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content="THOUGHT: Compare timelines.\nACTION: compare_continuities(Thrawn)"
                    )
                )
            ]
        )

    clients = LLMClients(
        client=FakeLLMClient(handler=broken_primary),
        chat_model="fake-groq",
        fallback_client=FakeLLMClient(handler=fallback_handler),
        fallback_model="fake-ollama",
    )
    events = list(
        run_agent(
            spec,
            "Compare Thrawn",
            compare_fn=lambda e: (["Canon vs Legends facts"], ["Grand Admiral Thrawn"]),
            llm_clients=clients,
        )
    )
    assert any(e["type"] == "action" and e["tool"] == "compare_continuities" for e in events)
    assert any(e["type"] == "answer_token" for e in events)
    finals = [e for e in events if e["type"] == "final_answer"]
    assert len(finals) == 1
    assert finals[0]["content"] == "Ollama synthesis complete."


def test_parse_parenthesized_tool_inputs():
    parsed = _parse("THOUGHT: Look up Spider-Man.\nACTION: lookup(Peter Parker (Earth-616) | earth-616)")
    assert parsed["tool"] == "lookup"
    assert parsed["input"] == "Peter Parker (Earth-616) | earth-616"

    parsed2 = _parse("ACTION: lookup(Batman (Bruce Wayne) | prime-earth)")
    assert parsed2["tool"] == "lookup"
    assert parsed2["input"] == "Batman (Bruce Wayne) | prime-earth"


def test_run_agent_nudges_premature_final_answer():
    spec = get_persona("otakuai")
    prompts_seen: list[str] = []
    turns = {"n": 0}

    def handler(**kwargs):
        prompts_seen.append(kwargs["messages"][0]["content"])
        turns["n"] += 1
        if turns["n"] == 1:
            txt = "THOUGHT: I know this.\nFINAL_ANSWER: Premature answer from memory."
        elif turns["n"] == 2:
            txt = "THOUGHT: Let me verify with a tool.\nACTION: lookup(Monkey D. Luffy)"
        else:
            txt = "THOUGHT: Verified.\nFINAL_ANSWER: Grounded answer about Luffy."
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=txt))]
        )

    clients = LLMClients(
        client=FakeLLMClient(handler=handler),
        chat_model="fake-model",
        fallback_client=None,
        fallback_model=None,
    )
    events = list(
        run_agent(
            spec,
            "Who is Luffy?",
            lookup_fn=lambda q: (["Luffy is the Straw Hat captain."], ["Monkey D. Luffy"]),
            llm_clients=clients,
        )
    )
    assert turns["n"] == 3
    assert "System: You must call at least one tool before giving FINAL_ANSWER." in prompts_seen[1]
    assert any(e["type"] == "action" and e["tool"] == "lookup" for e in events)
    finals = [e for e in events if e["type"] == "final_answer"]
    assert len(finals) == 1
    assert finals[0]["content"] == "Grounded answer about Luffy."


def test_run_agent_premature_final_answer_nudge_cap():
    spec = get_persona("otakuai")
    turns = {"n": 0}

    def handler(**kwargs):
        if kwargs.get("stream"):
            return FakeStream(["Fallback ", "synthesis."])
        turns["n"] += 1
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="THOUGHT: Stubborn.\nFINAL_ANSWER: Still premature.")
                )
            ]
        )

    clients = LLMClients(
        client=FakeLLMClient(handler=handler),
        chat_model="fake-model",
        fallback_client=None,
        fallback_model=None,
    )
    events = list(run_agent(spec, "Who is Luffy?", llm_clients=clients))
    # 1 initial + 2 nudges = 3 non-stream calls before breaking to synthesis
    assert turns["n"] == 3
    finals = [e for e in events if e["type"] == "final_answer"]
    assert len(finals) == 1
    assert finals[0]["content"] == "Fallback synthesis."


def test_run_agent_recovers_from_tool_exception():
    spec = get_persona("darkarchive")
    turns = {"n": 0}

    def handler(**kwargs):
        turns["n"] += 1
        if turns["n"] == 1:
            txt = "THOUGHT: Query archive.\nACTION: lookup_subject(Heaven's Gate)"
        else:
            txt = "THOUGHT: Tool failed.\nFINAL_ANSWER: Archive lookup encountered an error."
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=txt))]
        )

    def broken_lookup(name: str):
        raise RuntimeError("db connection reset")

    clients = LLMClients(
        client=FakeLLMClient(handler=handler),
        chat_model="fake-model",
        fallback_client=None,
        fallback_model=None,
    )
    events = list(
        run_agent(
            spec,
            "What was Heaven's Gate?",
            lookup_fn=broken_lookup,
            llm_clients=clients,
        )
    )
    obs_events = [e for e in events if e["type"] == "observation"]
    assert len(obs_events) == 1
    assert "Tool error: db connection reset" in obs_events[0]["content"]
    finals = [e for e in events if e["type"] == "final_answer"]
    assert len(finals) == 1


def test_run_agent_forwards_spec_max_tokens():
    for persona_id, expected_max_tokens, tool_name in (
        ("darkarchive", 1024, "lookup_subject"),
        ("omniverse", 2048, "lookup"),
    ):
        spec = get_persona(persona_id)
        turns = {"n": 0}

        def handler(**kwargs):
            if kwargs.get("stream"):
                return FakeStream(["Done."])
            turns["n"] += 1
            if turns["n"] == 1:
                txt = f"THOUGHT: Lookup.\nACTION: {tool_name}(Target)"
            else:
                txt = "THOUGHT: Done.\nFINAL_ANSWER: Complete."
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=txt))]
            )

        fake_client = FakeLLMClient(handler=handler)
        clients = LLMClients(
            client=fake_client,
            chat_model="fake-model",
            fallback_client=None,
            fallback_model=None,
        )
        list(
            run_agent(
                spec,
                "Tell me about Target",
                lookup_fn=(lambda q, c=None: (["Fact"], ["Target"])) if spec.has_continuity else (lambda q: (["Fact"], ["Target"])),
                llm_clients=clients,
            )
        )
        assert len(fake_client.completions.calls) >= 1
        for call in fake_client.completions.calls:
            assert call["max_tokens"] == expected_max_tokens


def test_run_agent_otakuai_allows_six_searches_cross_universe():
    spec = get_persona("otakuai")
    subjects = ["Haki", "Chakra", "Reiatsu", "Titan", "Kagune", "Death Note", "Extra"]
    turns = {"n": 0}

    def handler(**kwargs):
        if kwargs.get("stream"):
            return FakeStream(["Ranked ", "all ", "six."])
        idx = turns["n"]
        turns["n"] += 1
        subj = subjects[idx]
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=f"THOUGHT: Check {subj}.\nACTION: lookup({subj})")
                )
            ]
        )

    clients = LLMClients(
        client=FakeLLMClient(handler=handler),
        chat_model="fake-model",
        fallback_client=None,
        fallback_model=None,
    )
    events = list(
        run_agent(
            spec,
            "Compare power systems across all anime universes",
            universe="all",
            lookup_fn=lambda q: ([f"Details on {q}"], [q]),
            llm_clients=clients,
        )
    )
    actions = [e for e in events if e["type"] == "action"]
    assert len(actions) == 6
    assert [a["input"] for a in actions] == subjects[:6]
    finals = [e for e in events if e["type"] == "final_answer"]
    assert len(finals) == 1
    assert finals[0]["content"] == "Ranked all six."


def test_llm_stream_closes_stream_and_skips_empty_choices():
    class ChunkStream:
        def __init__(self) -> None:
            self.closed = False

        def __iter__(self):
            yield SimpleNamespace(choices=[])
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="Hello "))])
            yield SimpleNamespace(choices=[])
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="world"))])

        def close(self) -> None:
            self.closed = True

    stream_obj = ChunkStream()
    clients = LLMClients(
        client=FakeLLMClient(handler=lambda **kwargs: stream_obj),
        chat_model="fake-model",
        fallback_client=None,
        fallback_model=None,
    )
    gen = _llm_stream("prompt", llm_clients=clients)
    emitted = list(gen)
    assert [e["token"] for e in emitted if e["type"] == "answer_token"] == ["Hello ", "world"]
    assert stream_obj.closed is True
