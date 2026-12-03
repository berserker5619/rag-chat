"""
Tests for the unified ReAct agent (`agent.py`) across personas.
"""

from __future__ import annotations

import threading
from types import SimpleNamespace

import groq
import httpx

from agent import call_tool, run_agent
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
