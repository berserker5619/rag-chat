"""
End-to-end tests for persona-scoped memory recall, query rewrite timeout fallback,
and background memory reconciliation through `server.py`.
"""

from __future__ import annotations

import json
import time
from types import SimpleNamespace


def test_chat_recalls_only_persona_scoped_memories(client, fake_store, fake_llm_clients):
    fake_store.add_memory(
        persona="omniverse",
        user_id="u-mem",
        universe="starwars",
        memory_type="preference",
        content="User loves Grand Admiral Thrawn Legends novels",
        importance=0.9,
        embedding=[0.1] * 8,
    )
    fake_store.add_memory(
        persona="otakuai",
        user_id="u-mem",
        universe="onepiece",
        memory_type="preference",
        content="User hates spoilers for Egghead arc",
        importance=0.9,
        embedding=[0.1] * 8,
    )

    captured_prompts: list[str] = []

    def capture_handler(**kwargs):
        msg = kwargs["messages"][0]["content"]
        captured_prompts.append(msg)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="Grounded answer."))]
        )

    fake_llm_clients.client._custom_handler = capture_handler

    resp = client.post(
        "/omniverse/chat",
        json={
            "question": "Tell me about Grand Admiral Thrawn",
            "universe": "starwars",
            "user_id": "u-mem",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["memories_used"] == 1

    # Main generation prompt must contain the omniverse memory and NOT the otakuai memory
    assert any("Grand Admiral Thrawn Legends novels" in p for p in captured_prompts)
    assert not any("Egghead arc" in p for p in captured_prompts)


def test_query_rewrite_timeout_falls_back_to_original_question(client, monkeypatch):
    import server

    monkeypatch.setattr(server, "REWRITE_TIMEOUT", 0.05)

    def slow_rewrite(question, history, llm_fn):
        time.sleep(0.3)
        return "Rewritten query that arrived too late"

    monkeypatch.setattr(server, "rewrite_query", slow_rewrite)

    resp = client.post(
        "/otakuai/chat",
        json={
            "question": "What is Gear 5?",
            "universe": "onepiece",
            "history": [{"role": "user", "content": "Tell me about Luffy"}],
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    # Fell back to original question, so rewritten_query is None
    assert data["rewritten_query"] is None


def test_background_memory_reconciliation_scoped_to_persona(
    client, fake_store, fake_llm_clients, monkeypatch
):
    import server

    def llm_handler(**kwargs):
        prompt = kwargs["messages"][0]["content"]
        # Memory extraction prompt asks for JSON array of candidate facts
        if "JSON" in prompt or "extract" in prompt.lower() or "memor" in prompt.lower():
            if "reconcil" in prompt.lower() or "ADD" in prompt:
                payload = json.dumps(
                    [
                        {
                            "op": "ADD",
                            "memory_type": "preference",
                            "content": "User prefers Dark Archive cult cases",
                            "importance": 0.8,
                        }
                    ]
                )
            else:
                payload = json.dumps(
                    [
                        {
                            "memory_type": "preference",
                            "content": "User prefers Dark Archive cult cases",
                            "importance": 0.8,
                        }
                    ]
                )
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=payload))]
            )
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="Heaven's Gate was founded in 1974.")
                )
            ]
        )

    fake_llm_clients.client._custom_handler = llm_handler

    # Run background reconciliation synchronously for deterministic verification
    submitted = []
    orig_submit = server.memory_executor.submit

    def tracking_submit(fn, *args, **kwargs):
        fut = orig_submit(fn, *args, **kwargs)
        submitted.append(fut)
        return fut

    monkeypatch.setattr(server.memory_executor, "submit", tracking_submit)

    resp = client.post(
        "/darkarchive/chat",
        json={
            "question": "I really prefer cult cases — tell me about Heaven's Gate",
            "universe": "darkarchive",
            "user_id": "u-reconcile",
        },
    )
    assert resp.status_code == 200
    assert len(submitted) == 1
    submitted[0].result(timeout=5.0)

    dark_mems = fake_store.list_memories(persona="darkarchive", user_id="u-reconcile")
    assert len(dark_mems) >= 1
    assert any("cult" in m["content"].lower() for m in dark_mems)

    # Strictly isolated from other personas
    assert fake_store.list_memories(persona="omniverse", user_id="u-reconcile") == []
    assert fake_store.list_memories(persona="otakuai", user_id="u-reconcile") == []
