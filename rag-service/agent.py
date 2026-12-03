"""
Unified generic ReAct agent loop for the multi-persona RAG service.

Yields step dicts (`thought`, `action`, `observation`, `answer_token`, `final_answer`, `retry`)
so FastAPI SSE and Socket.IO stream reasoning live across all personas.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any, Callable, Generator

from personas.base import PersonaSpec
from personas.continuity import detect_continuities

log = logging.getLogger("rag-agent")

MAX_STEPS     = 12
MAX_OBS_CHARS = 1400

_LOOKUP_TOOLS  = {"lookup", "lookup_subject"}
_SEARCH_TOOLS  = {"search_wiki", "search_archive"}
_COMPARE_TOOLS = {"compare_continuities"}


def _split_continuity(text: str, allowed: tuple[str, ...] | None = None) -> tuple[str, str | None]:
    """Split optional `| <continuity>` suffix from a tool input string."""
    if "|" in text:
        head, tail = text.rsplit("|", 1)
        conts = detect_continuities(tail, allowed=allowed)
        return head.strip(), (conts[0] if conts else tail.strip().lower() or None)
    return text.strip(), None


def call_tool(
    spec: PersonaSpec,
    tool_name: str,
    tool_input: str,
    retrieve_fn: Callable[..., Any] | None = None,
    lookup_fn: Callable[..., Any] | None = None,
    compare_fn: Callable[..., Any] | None = None,
) -> dict:
    """
    Dispatch a ReAct tool call for the given `spec`.

    When `spec.has_continuity` is True, splits `| <continuity>` suffixes and passes
    `(clean_input, continuity)` to `lookup_fn` / `retrieve_fn`.
    """
    if tool_name not in spec.tools:
        valid = ", ".join(spec.tools.keys())
        return {
            "text"   : f"Unknown tool '{tool_name}'. Valid tools: {valid}",
            "sources": [],
        }

    if tool_name in _LOOKUP_TOOLS:
        if lookup_fn is None:
            return {"text": f"Tool '{tool_name}' not initialized.", "sources": []}
        if spec.has_continuity:
            clean, cont = _split_continuity(tool_input, allowed=spec.continuities or None)
            chunks, sources = lookup_fn(clean, cont)
        else:
            chunks, sources = lookup_fn(tool_input.strip())
        return {
            "text"   : "\n\n".join(chunks),
            "sources": list(dict.fromkeys(sources))[:4],
        }

    if tool_name in _SEARCH_TOOLS:
        if retrieve_fn is None:
            return {"text": f"Tool '{tool_name}' not initialized.", "sources": []}
        if spec.has_continuity:
            clean, cont = _split_continuity(tool_input, allowed=spec.continuities or None)
            chunks, sources = retrieve_fn(clean, cont)
        else:
            chunks, sources = retrieve_fn(tool_input.strip())
        return {
            "text"   : "\n\n".join(chunks),
            "sources": list(dict.fromkeys(sources))[:4],
        }

    if tool_name in _COMPARE_TOOLS:
        if compare_fn is None:
            return {"text": "Continuity comparison not initialized.", "sources": []}
        chunks, sources = compare_fn(tool_input.strip())
        return {
            "text"   : "\n\n".join(chunks),
            "sources": list(dict.fromkeys(sources))[:6],
        }

    valid = ", ".join(spec.tools.keys())
    return {
        "text"   : f"Unknown tool '{tool_name}'. Valid tools: {valid}",
        "sources": [],
    }


def _unpack_llm_clients(llm_clients: Any) -> tuple[Any, str, Any | None, str | None]:
    if llm_clients is None:
        raise ValueError("llm_clients must be provided to run_agent")
    if isinstance(llm_clients, dict):
        return (
            llm_clients["client"],
            llm_clients["chat_model"],
            llm_clients.get("fallback_client"),
            llm_clients.get("fallback_model"),
        )
    return (
        llm_clients.client,
        llm_clients.chat_model,
        llm_clients.fallback_client,
        llm_clients.fallback_model,
    )


def _groq_error_types() -> tuple[type[BaseException], type[BaseException]]:
    try:
        import groq as _groq
        return _groq.RateLimitError, _groq.APIError
    except ImportError:
        class _NeverRateLimit(Exception):
            pass

        class _NeverAPIError(Exception):
            pass

        return _NeverRateLimit, _NeverAPIError


def _sleep_cancelable(seconds: float, cancel_event: Any | None) -> bool:
    """Sleep up to `seconds`; return True if cancelled during the wait."""
    if cancel_event is not None:
        return bool(cancel_event.wait(seconds))
    time.sleep(seconds)
    return False


def _call_with_fallback(
    primary: Callable[[], Any],
    fallback: Callable[[], Any] | None,
    fallback_model: str | None = None,
    retries: int = 1,
    wait: float = 5.0,
    cancel_event: Any | None = None,
) -> Generator[dict, None, Any]:
    """
    Generator wrapper around an LLM call with Groq RateLimitError retry + APIError fallback.
    Yields `{"type": "retry", ...}` events before sleeping, and returns the API response.
    """
    RateLimitError, APIError = _groq_error_types()

    for attempt in range(retries + 1):
        if cancel_event is not None and cancel_event.is_set():
            return None
        try:
            return primary()
        except RateLimitError:
            if attempt < retries:
                log.warning(f"Groq rate-limited — retrying in {wait:.0f}s")
                yield {
                    "type"   : "retry",
                    "wait"   : int(wait),
                    "message": f"Rate limited — retrying in {int(wait)}s",
                }
                if _sleep_cancelable(wait, cancel_event):
                    return None
                continue
            if fallback is not None:
                log.warning(f"Groq rate limit persisted — falling back to local model ({fallback_model})")
                return fallback()
            raise
        except APIError as e:
            if fallback is not None:
                log.warning(f"Groq API error ({e}) — falling back to local model ({fallback_model})")
                return fallback()
            raise
    return None


def _llm_call(
    prompt: str,
    llm_clients: Any,
    max_tokens: int = 2048,
    cancel_event: Any | None = None,
) -> Generator[dict, None, str]:
    client, chat_model, fallback_client, fallback_model = _unpack_llm_clients(llm_clients)
    messages = [{"role": "user", "content": prompt}]

    def primary():
        return client.chat.completions.create(
            model=chat_model,
            messages=messages,
            temperature=0.2,
            top_p=0.9,
            max_tokens=max_tokens,
            stop=["OBSERVATION:"],
        )

    def fallback():
        if fallback_client is None:
            raise RuntimeError("Fallback client not configured")
        return fallback_client.chat.completions.create(
            model=str(fallback_model),
            messages=messages,
            temperature=0.2,
            top_p=0.9,
            max_tokens=max_tokens,
            stop=["OBSERVATION:"],
        )

    resp = yield from _call_with_fallback(
        primary,
        fallback if fallback_client is not None else None,
        fallback_model=fallback_model,
        cancel_event=cancel_event,
    )
    if resp is None:
        return ""
    return (resp.choices[0].message.content or "").strip()


def _llm_stream(
    prompt: str,
    llm_clients: Any,
    max_tokens: int = 2048,
    cancel_event: Any | None = None,
) -> Generator[dict, None, list[str]]:
    """Yield `retry` and `answer_token` events, returning the list of streamed tokens."""
    client, chat_model, fallback_client, fallback_model = _unpack_llm_clients(llm_clients)
    messages = [{"role": "user", "content": prompt}]

    def primary():
        return client.chat.completions.create(
            model=chat_model,
            messages=messages,
            temperature=0.2,
            top_p=0.9,
            max_tokens=max_tokens,
            stream=True,
        )

    def fallback():
        if fallback_client is None:
            raise RuntimeError("Fallback client not configured")
        return fallback_client.chat.completions.create(
            model=str(fallback_model),
            messages=messages,
            temperature=0.2,
            top_p=0.9,
            max_tokens=max_tokens,
            stream=True,
        )

    stream = yield from _call_with_fallback(
        primary,
        fallback if fallback_client is not None else None,
        fallback_model=fallback_model,
        cancel_event=cancel_event,
    )
    tokens: list[str] = []
    if stream is not None:
        try:
            for chunk in stream:
                if cancel_event is not None and cancel_event.is_set():
                    break
                if not chunk.choices:
                    continue
                token = chunk.choices[0].delta.content
                if token:
                    tokens.append(token)
                    yield {"type": "answer_token", "token": token}
        finally:
            close_fn = getattr(stream, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:
                    pass
    return tokens


def _parse(text: str) -> dict:
    """
    Parse a ReAct turn into `thought`, `final_answer`, or `tool` + `input`.

    Accepts both:
      - `ACTION: tool_name(input)`
      - `ACTION: tool_name\nINPUT: input`
    """
    result: dict = {}
    thought = re.search(r"THOUGHT\s*:\s*(.+?)(?=ACTION\s*:|FINAL_ANSWER\s*:|$)", text, re.S | re.I)
    if thought:
        result["thought"] = thought.group(1).strip()

    final = re.search(r"FINAL_ANSWER\s*:\s*(.+)", text, re.S | re.I)
    if final:
        result["final_answer"] = final.group(1).strip()
        return result

    action_paren = re.search(r"ACTION\s*:\s*(\w+)\s*\(([^\n]+)\)", text, re.I)
    if action_paren:
        result["tool"]  = action_paren.group(1).strip()
        result["input"] = action_paren.group(2).strip().strip("'\"")
        return result

    action_line = re.search(
        r"ACTION\s*:\s*(\w+)\s*\n\s*INPUT\s*:\s*(.+?)(?=OBSERVATION\s*:|THOUGHT\s*:|$)",
        text,
        re.S | re.I,
    )
    if action_line:
        result["tool"]  = action_line.group(1).strip()
        result["input"] = action_line.group(2).strip().strip("'\"")

    return result


def run_agent(
    spec: PersonaSpec,
    question: str,
    history: list | None = None,
    universe: str = "all",
    retrieve_fn: Callable[..., Any] | None = None,
    lookup_fn: Callable[..., Any] | None = None,
    compare_fn: Callable[..., Any] | None = None,
    llm_clients: Any = None,
    cancel_event: Any | None = None,
) -> Generator[dict, None, None]:
    """Generator yielding ReAct steps and streamed final answer tokens for `spec`."""
    history = history or []
    scratchpad: list[dict] = []
    all_sources: list[str] = []
    seen_calls: set[tuple[str, str]] = set()
    searches = 0
    nudges = 0
    max_searches = spec.max_searches(question, universe)

    for _ in range(MAX_STEPS):
        if cancel_event is not None and cancel_event.is_set():
            return
        if searches >= max_searches:
            break

        prompt = spec.build_agent_prompt(question, history, scratchpad, universe=universe)
        raw = yield from _llm_call(
            prompt,
            llm_clients=llm_clients,
            max_tokens=spec.max_tokens,
            cancel_event=cancel_event,
        )
        if cancel_event is not None and cancel_event.is_set():
            return

        parsed = _parse(raw)

        if "thought" in parsed:
            step = {"type": "thought", "content": parsed["thought"]}
            scratchpad.append(step)
            yield step

        if "final_answer" in parsed:
            if searches > 0:
                yield {
                    "type"   : "final_answer",
                    "content": parsed["final_answer"],
                    "sources": list(dict.fromkeys(all_sources))[:6],
                }
                return
            if nudges < 2:
                nudges += 1
                scratchpad.append(
                    {
                        "type"   : "observation",
                        "content": "System: You must call at least one tool before giving FINAL_ANSWER.",
                    }
                )
                continue
            break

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

        if cancel_event is not None and cancel_event.is_set():
            return

        try:
            obs = call_tool(
                spec,
                tool_name,
                tool_input,
                retrieve_fn=retrieve_fn,
                lookup_fn=lookup_fn,
                compare_fn=compare_fn,
            )
        except Exception as e:
            log.error("Tool '%s' failed for input %r: %s", tool_name, tool_input, e)
            obs = {"text": f"Tool error: {e}", "sources": []}
        searches += 1
        all_sources.extend(obs.get("sources", []))

        obs_text = (obs.get("text") or "No results found.")[:MAX_OBS_CHARS]
        obs_step = {"type": "observation", "content": obs_text}
        scratchpad.append(obs_step)
        yield obs_step

    if cancel_event is not None and cancel_event.is_set():
        return

    # Stream final synthesis grounded in all collected observations
    synth_prompt = spec.build_synthesis_prompt(question, history, scratchpad, universe=universe)
    tokens = yield from _llm_stream(
        synth_prompt,
        llm_clients=llm_clients,
        max_tokens=spec.max_tokens,
        cancel_event=cancel_event,
    )

    if cancel_event is not None and cancel_event.is_set():
        return

    yield {
        "type"   : "final_answer",
        "content": "".join(tokens).strip() or "No answer produced.",
        "sources": list(dict.fromkeys(all_sources))[:6],
    }
