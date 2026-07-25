"""
Dark Archive ReAct agent — VOID deep-scan mode.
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
log = logging.getLogger("foundation-agent")

MAX_STEPS     = 12
MAX_OBS_CHARS = 1400

COMPARISON_KEYWORDS = {
    "compare", "versus", "vs", "difference", "contrast", "both", "between",
    "stronger", "strongest", "most dangerous", "most powerful", "deadliest",
    "who wins", "which is worse", "rank", "ranking", "scariest", "lethal",
    "worse", "worst", "more violent", "higher body count", "more prolific",
}


def _max_searches(question: str) -> int:
    lower = question.lower()
    if any(kw in lower for kw in COMPARISON_KEYWORDS):
        subject_count = lower.count(',') + lower.count(' and ') + lower.count(' or ') + 1
        return min(subject_count + 1, 4)
    return 1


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
        result["input"] = inp.group(1).strip().split('\n')[0].strip()

    final = re.search(r"FINAL_ANSWER\s*:\s*(.+)", text, re.S | re.I)
    if final:
        result["final_answer"] = final.group(1).strip()

    return result


def run_agent(question: str, history: list = None,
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
    search_limit    = _max_searches(question)
    _retry_events: list = []

    def _on_retry(wait: int):
        _retry_events.append({"type": "status", "content": f"Rate limited — retrying in {wait}s…"})

    for step_num in range(1, MAX_STEPS + 1):
        searches_remaining = max(0, search_limit - tool_calls_made)
        prompt = build_agent_prompt(question, steps, history,
                                    searches_remaining=searches_remaining)
        log.info(f"Agent step {step_num}/{MAX_STEPS}")

        try:
            raw = _llm(prompt, on_retry=_on_retry)
        except Exception as e:
            yield {"type": "error", "content": f"LLM call failed: {e}"}
            return

        for evt in _retry_events:
            yield evt
        _retry_events.clear()

        log.info(f"LLM output:\n{raw}")
        parsed = _parse(raw)

        if not parsed:
            yield {"type": "error", "content": "Could not parse LLM output"}
            return

        if "final_answer" in parsed and tool_calls_made < search_limit:
            log.warning(f"Premature FINAL_ANSWER — forcing more searches")
            steps.append({
                "thought"    : parsed.get("thought", ""),
                "observation": f"System: You must query the database at least {search_limit - tool_calls_made} more time(s) before answering.",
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
                log.info("Thought-only loop after sufficient searches — jumping to synthesis")
                break
            steps.append({"thought": thought, "observation": "System: You must choose an ACTION or give a FINAL_ANSWER."})
            continue

        already_called = [(s["action"], s["input"]) for s in steps if s.get("action")]
        if (action, inp) in already_called:
            log.warning(f"Repeated tool call: {action}({inp}) — redirecting")
            searched = ", ".join(f"{a}({i})" for a, i in already_called)
            steps.append({
                "thought"    : parsed.get("thought", ""),
                "action"     : action,
                "input"      : inp,
                "observation": f"System: Already queried {inp}. Queries so far: {searched}. Search for something different or give FINAL_ANSWER.",
            })
            continue

        yield {"type": "action", "tool": action, "input": inp}
        tool_calls_made += 1

        try:
            result      = call_tool(action, inp, retrieve_fn=retrieve_fn, lookup_fn=lookup_fn)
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
        prompt = build_synthesis_prompt(question, steps, history)
        answer = ""
        for token in _llm_stream(prompt, on_retry=_on_retry):
            answer += token
            yield {"type": "answer_token", "token": token}
        for evt in _retry_events:
            yield evt
        _retry_events.clear()
    except Exception:
        answer = "Synthesis failed — insufficient data retrieved."

    yield {
        "type"   : "final_answer",
        "content": answer,
        "sources": list(dict.fromkeys(all_sources))[:5],
        "steps"  : MAX_STEPS,
        "warning": "max_steps_reached",
    }
