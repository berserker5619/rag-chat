"""
Omniverse continuity-aware ReAct agent loop.

Yields step dicts (`thought`, `action`, `observation`, `answer_token`, `final_answer`, `retry`)
so FastAPI SSE and Socket.IO stream reasoning live.
"""

import os
import re
import sys
import time
import logging
from dotenv import load_dotenv
load_dotenv()

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "rag-core"))
from rag_core import build_llm_clients  # noqa: E402

from config import (
    CHAT_MODEL, GROQ_API_KEY,
    LLM_BACKEND, OLLAMA_BASE_URL, OLLAMA_CHAT_MODEL,
)
from continuity import is_comparison_query
from tools import call_tool
from agent_prompt import build_agent_prompt, build_synthesis_prompt

_llm = build_llm_clients(
    backend=LLM_BACKEND, groq_api_key=GROQ_API_KEY, chat_model=CHAT_MODEL,
    ollama_base_url=OLLAMA_BASE_URL, ollama_chat_model=OLLAMA_CHAT_MODEL,
)
groq_client      = _llm.client
CHAT_MODEL       = _llm.chat_model
_fallback_client = _llm.fallback_client
_FALLBACK_MODEL  = _llm.fallback_model

log = logging.getLogger("omniverse-agent")

MAX_STEPS     = 12
MAX_OBS_CHARS = 1400


def _max_searches(question: str) -> int:
    if is_comparison_query(question):
        return 4
    return 2


def _with_fallback(primary, fallback, on_retry=None, retries: int = 1, wait: float = 5.0):
    import groq as _groq
    for attempt in range(retries + 1):
        try:
            return primary()
        except _groq.RateLimitError:
            if attempt < retries:
                log.warning(f"Groq rate-limited — retrying in {wait:.0f}s")
                if on_retry:
                    on_retry(int(wait))
                time.sleep(wait)
                continue
            if fallback is not None:
                log.warning(f"Groq rate limit persisted — falling back to local model ({_FALLBACK_MODEL})")
                return fallback()
            raise
        except _groq.APIError as e:
            if fallback is not None:
                log.warning(f"Groq API error ({e}) — falling back to local model ({_FALLBACK_MODEL})")
                return fallback()
            raise


def _llm_call(prompt: str, on_retry=None) -> str:
    messages = [{"role": "user", "content": prompt}]

    def primary():
        return groq_client.chat.completions.create(
            model=CHAT_MODEL, messages=messages,
            temperature=0.2, top_p=0.9, max_tokens=2048, stop=["OBSERVATION:"],
        )

    def fallback():
        if _fallback_client is None:
            raise RuntimeError("Fallback client not configured")
        return _fallback_client.chat.completions.create(
            model=str(_FALLBACK_MODEL), messages=messages,
            temperature=0.2, top_p=0.9, max_tokens=2048, stop=["OBSERVATION:"],
        )

    resp = _with_fallback(primary, fallback if _fallback_client else None, on_retry=on_retry)
    if resp is None:
        return ""
    return (resp.choices[0].message.content or "").strip()


def _llm_stream(prompt: str, on_retry=None):
    messages = [{"role": "user", "content": prompt}]

    def primary():
        return groq_client.chat.completions.create(
            model=CHAT_MODEL, messages=messages,
            temperature=0.2, top_p=0.9, max_tokens=2048, stream=True,
        )

    def fallback():
        if _fallback_client is None:
            raise RuntimeError("Fallback client not configured")
        return _fallback_client.chat.completions.create(
            model=str(_FALLBACK_MODEL), messages=messages,
            temperature=0.2, top_p=0.9, max_tokens=2048, stream=True,
        )

    stream = _with_fallback(primary, fallback if _fallback_client else None, on_retry=on_retry)
    if stream is not None:
        for chunk in stream:
            token = chunk.choices[0].delta.content
            if token:
                yield token


def _parse(text: str) -> dict:
    result: dict = {}
    thought = re.search(r"THOUGHT\s*:\s*(.+?)(?=ACTION\s*:|FINAL_ANSWER\s*:|$)", text, re.S | re.I)
    if thought:
        result["thought"] = thought.group(1).strip()

    final = re.search(r"FINAL_ANSWER\s*:\s*(.+)", text, re.S | re.I)
    if final:
        result["final_answer"] = final.group(1).strip()
        return result

    action = re.search(r"ACTION\s*:\s*(\w+)\s*\((.+?)\)", text, re.S | re.I)
    if action:
        result["tool"]  = action.group(1).strip()
        result["input"] = action.group(2).strip().strip("'\"")
    return result


def run_agent(question: str, history: list | None = None, universe: str = "all",
              retrieve_fn=None, lookup_fn=None, compare_fn=None):
    """Generator yielding ReAct steps and streamed final answer tokens."""
    history = history or []
    scratchpad: list[dict] = []
    all_sources: list[str] = []
    seen_calls: set[tuple[str, str]] = set()
    searches = 0
    max_searches = _max_searches(question)

    for _ in range(MAX_STEPS):
        if searches >= max_searches:
            break

        prompt = build_agent_prompt(question, history, scratchpad, universe=universe)
        raw = _llm_call(prompt)
        parsed = _parse(raw)

        if "thought" in parsed:
            step = {"type": "thought", "content": parsed["thought"]}
            scratchpad.append(step)
            yield step

        if "final_answer" in parsed and searches > 0:
            yield {
                "type"   : "final_answer",
                "content": parsed["final_answer"],
                "sources": list(dict.fromkeys(all_sources))[:6],
            }
            return

        if "tool" not in parsed:
            break

        tool_name  = parsed["tool"]
        tool_input = parsed["input"]
        call_key   = (tool_name, tool_input.lower())
        if call_key in seen_calls:
            break
        seen_calls.add(call_key)

        act_step = {"type": "action", "tool": tool_name, "input": tool_input}
        scratchpad.append(act_step)
        yield act_step

        obs = call_tool(
            tool_name, tool_input,
            retrieve_fn=retrieve_fn, lookup_fn=lookup_fn, compare_fn=compare_fn,
        )
        searches += 1
        all_sources.extend(obs.get("sources", []))

        obs_text = (obs.get("text") or "No results found.")[:MAX_OBS_CHARS]
        obs_step = {"type": "observation", "content": obs_text}
        scratchpad.append(obs_step)
        yield obs_step

    # Stream final synthesis grounded in all collected observations
    synth_prompt = build_synthesis_prompt(question, history, scratchpad, universe=universe)
    tokens: list[str] = []
    for tok in _llm_stream(synth_prompt):
        tokens.append(tok)
        yield {"type": "answer_token", "token": tok}

    yield {
        "type"   : "final_answer",
        "content": "".join(tokens).strip() or "No answer produced.",
        "sources": list(dict.fromkeys(all_sources))[:6],
    }
