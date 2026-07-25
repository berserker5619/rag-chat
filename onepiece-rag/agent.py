"""
OtakuAI ReAct agent core loop — universe-aware.

Each iteration yields a step dict so callers can stream progress live.
"""

import re
import logging
from dotenv import load_dotenv
load_dotenv()
from groq import Groq

from config import (
    CHAT_MODEL, GROQ_API_KEY,
    LLM_BACKEND, OLLAMA_BASE_URL, OLLAMA_CHAT_MODEL,
)
from tools import call_tool
from agent_prompt import build_agent_prompt, build_synthesis_prompt

# Drop-in OpenAI-compatible client when running the chat model locally (Ollama).
from openai import OpenAI
if LLM_BACKEND == "ollama":
    groq_client = OpenAI(base_url=OLLAMA_BASE_URL, api_key="ollama")
    CHAT_MODEL   = OLLAMA_CHAT_MODEL
    _fallback_client = None          # already local — nothing to fall back to
    _FALLBACK_MODEL  = None
else:
    groq_client = Groq(api_key=GROQ_API_KEY)
    # Local model that serves agent steps when Groq rate-limits (429).
    _fallback_client = OpenAI(base_url=OLLAMA_BASE_URL, api_key="ollama")
    _FALLBACK_MODEL  = OLLAMA_CHAT_MODEL

log = logging.getLogger("agent")

MAX_STEPS     = 16
MAX_OBS_CHARS = 1200

COMPARISON_KEYWORDS = {
    "compare", "versus", "vs", "difference", "contrast", "both", "between",
    "stronger", "strongest", "weakest", "powerful", "who wins", "who would win",
    "who will win", "better", "rank", "ranking", "among", "which", "who is the",
    "battle", "fight", "win", "wits", "smarter", "outsmart", "outthink", "outwit",
    "intelligence", "clever", "genius"
}

CROSS_UNIVERSE_KEYWORDS = {
    "across all", "all anime", "all series", "all universes", "all shows",
    "every anime", "each universe", "all of them", "all the", "each series",
}

def _max_searches(question: str, universe: str = "all") -> int:
    lower = question.lower()
    is_comparison = any(kw in lower for kw in COMPARISON_KEYWORDS)
    # Cross-universe comparisons need one search per universe (6 total)
    if universe == "all" and is_comparison and any(kw in lower for kw in CROSS_UNIVERSE_KEYWORDS):
        return 6
    if not is_comparison:
        return 1
    subject_count = lower.count(',') + lower.count(' and ') + lower.count(' or ') + 1
    if subject_count >= 3:
        return 4
    return 2


def _with_fallback(primary, fallback, on_retry=None, retries: int = 1, wait: float = 5.0):
    """Try Groq; retry once on 429, then fall back to the local model."""
    import groq as _groq, time as _time
    for attempt in range(retries + 1):
        try:
            return primary()
        except _groq.RateLimitError:
            if attempt < retries:
                log.warning(f"Groq rate-limited — retrying in {wait:.0f}s")
                if on_retry:
                    on_retry(int(wait))
                _time.sleep(wait)
                continue
            if fallback is not None:
                log.warning(f"Groq rate limit persisted — falling back to local model ({_FALLBACK_MODEL})")
                return fallback()
            raise


def _llm(prompt: str, on_retry=None) -> str:
    messages = [{"role": "user", "content": prompt}]
    def primary():
        return groq_client.chat.completions.create(
            model=CHAT_MODEL, messages=messages,
            temperature=0.2, top_p=0.9, max_tokens=2048, stop=["OBSERVATION:"])
    def fallback():
        return _fallback_client.chat.completions.create(
            model=_FALLBACK_MODEL, messages=messages,
            temperature=0.2, top_p=0.9, max_tokens=2048, stop=["OBSERVATION:"])
    response = _with_fallback(primary, fallback if _fallback_client else None, on_retry=on_retry)
    return response.choices[0].message.content.strip()


def _llm_stream(prompt: str, on_retry=None):
    """Yields text tokens from a streaming completion (Groq, or local on rate limit)."""
    messages = [{"role": "user", "content": prompt}]
    def primary():
        return groq_client.chat.completions.create(
            model=CHAT_MODEL, messages=messages,
            temperature=0.2, top_p=0.9, max_tokens=2048, stream=True)
    def fallback():
        return _fallback_client.chat.completions.create(
            model=_FALLBACK_MODEL, messages=messages,
            temperature=0.2, top_p=0.9, max_tokens=2048, stream=True)
    stream = _with_fallback(primary, fallback if _fallback_client else None, on_retry=on_retry)
    for chunk in stream:
        token = chunk.choices[0].delta.content
        if token:
            yield token


def _parse(text: str) -> dict:
    result = {}

    thought = re.search(r"THOUGHT\s*:\s*(.+?)(?=ACTION\s*:|FINAL_ANSWER\s*:|$)", text, re.S | re.I)
    if thought:
        result["thought"] = thought.group(1).strip()

    action = re.search(r"ACTION\s*:\s*(\w+)", text, re.I)
    if action:
        result["action"] = action.group(1).strip()

    inp = re.search(r"INPUT\s*:\s*(.+?)(?=OBSERVATION\s*:|THOUGHT\s*:|FINAL_ANSWER\s*:|$)", text, re.S | re.I)
    if inp:
        # Take only the first line — LLM sometimes appends commentary on subsequent lines
        result["input"] = inp.group(1).strip().split('\n')[0].strip()

    final = re.search(r"FINAL_ANSWER\s*:\s*(.+)", text, re.S | re.I)
    if final:
        result["final_answer"] = final.group(1).strip()

    return result


def run_agent(question: str, history: list = None,
              universe: str = "all",
              retrieve_fn=None, lookup_fn=None):
    """
    Generator. Yields one dict per step:

      {"type": "thought",      "content": "..."}
      {"type": "action",       "tool": "...", "input": "..."}
      {"type": "observation",  "content": "...", "sources": [...]}
      {"type": "final_answer", "content": "...", "sources": [...], "steps": N}
      {"type": "error",        "content": "..."}
    """
    steps           = []
    all_sources     = []
    history         = history or []
    tool_calls_made = 0
    search_limit    = _max_searches(question, universe)
    _retry_events: list = []

    def _on_retry(wait: int):
        _retry_events.append({"type": "status", "content": f"Groq rate limited — retrying in {wait}s…"})

    for step_num in range(1, MAX_STEPS + 1):
        searches_remaining = max(0, search_limit - tool_calls_made)
        prompt = build_agent_prompt(question, steps, history, universe=universe,
                                    searches_remaining=searches_remaining)
        log.info(f"Agent step {step_num}/{MAX_STEPS} [universe={universe}]")

        try:
            raw = _llm(prompt, on_retry=_on_retry)
        except Exception as e:
            yield {"type": "error", "content": f"LLM call failed: {e}"}
            return

        for evt in _retry_events:
            yield evt
        _retry_events.clear()

        log.info(f"LLM raw output:\n{raw}")
        parsed = _parse(raw)

        if not parsed:
            yield {"type": "error", "content": "Could not parse LLM output"}
            return

        if "final_answer" in parsed and tool_calls_made < search_limit:
            log.warning(f"LLM answered after {tool_calls_made}/{search_limit} searches — forcing more")
            steps.append({
                "thought"    : parsed.get("thought", ""),
                "observation": f"System: You have only searched {tool_calls_made} time(s). You must search {search_limit - tool_calls_made} more time(s) before answering.",
            })
            continue

        if "final_answer" in parsed:
            thought = parsed.get("thought", "")
            if thought:
                yield {"type": "thought", "content": thought}
            yield {
                "type"   : "final_answer",
                "content": parsed["final_answer"],
                "sources": list(dict.fromkeys(all_sources))[:5],
                "steps"  : step_num,
            }
            return

        thought = parsed.get("thought", "")
        action  = parsed.get("action", "")
        inp     = parsed.get("input", "")

        if thought:
            yield {"type": "thought", "content": thought}

        if not action:
            real_searches = [s for s in steps if s.get("action") and not s.get("observation", "").startswith("System:")]
            if len(real_searches) >= search_limit:
                log.info(f"Thought-only loop after {len(real_searches)} searches — jumping to synthesis")
                break
            log.warning("No ACTION found, nudging LLM")
            steps.append({"thought": thought, "observation": "System: You must choose an ACTION or give a FINAL_ANSWER."})
            continue

        already_called = [(s["action"], s["input"]) for s in steps if s.get("action")]
        if (action, inp) in already_called:
            log.warning(f"Repeated tool call: {action}({inp}) — injecting redirect")
            searched = ", ".join(f"{a}({i})" for a, i in already_called)
            steps.append({
                "thought"    : parsed.get("thought", ""),
                "action"     : action,
                "input"      : inp,
                "observation": (
                    f"System: You already searched for '{inp}' using {action}. "
                    f"Tools called so far: {searched}. "
                    f"Search for something different or give FINAL_ANSWER."
                ),
            })
            continue

        yield {"type": "action", "tool": action, "input": inp}
        tool_calls_made += 1

        try:
            result      = call_tool(action, inp,
                                    retrieve_fn=retrieve_fn,
                                    lookup_fn=lookup_fn)
            obs_text    = result["text"][:MAX_OBS_CHARS]
            obs_sources = result.get("sources", [])
            all_sources.extend(obs_sources)
        except Exception as e:
            obs_text    = f"Tool error: {e}"
            obs_sources = []

        yield {"type": "observation", "content": obs_text, "sources": obs_sources}

        steps.append({
            "thought"    : thought,
            "action"     : action,
            "input"      : inp,
            "observation": obs_text,
        })

        if tool_calls_made >= search_limit:
            log.info(f"Search limit reached ({search_limit}), going to synthesis")
            break

    log.warning(f"Agent hit max steps ({MAX_STEPS}), forcing synthesis")

    try:
        prompt  = build_synthesis_prompt(question, steps, history, universe=universe)
        answer  = ""
        for token in _llm_stream(prompt, on_retry=_on_retry):
            answer += token
            yield {"type": "answer_token", "token": token}
        for evt in _retry_events:
            yield evt
        _retry_events.clear()
    except Exception:
        answer = "I was unable to complete the search within the step limit."

    yield {
        "type"   : "final_answer",
        "content": answer,
        "sources": list(dict.fromkeys(all_sources))[:5],
        "steps"  : MAX_STEPS,
        "warning": "max_steps_reached",
    }
