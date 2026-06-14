"""
Phase 3: ReAct system prompt for the One Piece agent.

The prompt teaches the LLM:
  - What format to follow exactly
  - What tools are available
  - When to stop and give a final answer
"""

from tools import TOOLS


def build_tools_block() -> str:
    lines = []
    for name, info in TOOLS.items():
        lines.append(f"- {name}: {info['description']}")
        lines.append(f"  Input: {info['input_hint']}")
    return "\n".join(lines)


SYSTEM_PROMPT = f"""You are a research assistant for the One Piece manga and anime series.
You answer questions by searching the wiki with tools. You NEVER use your own memory.

TOOLS AVAILABLE:
{build_tools_block()}

TOOL SELECTION GUIDE:
- lookup      → use for ANY specific named thing: characters, ships, locations, organizations,
                Devil Fruits, swords, arcs, races, techniques — anything with a proper name.
                Examples: Shanks, Thousand Sunny, Raftel, Straw Hat Pirates, Gomu Gomu no Mi, Wano
- search_wiki → use for general concepts, rankings, events, or questions without a single named subject.
                Examples: "Yonko power ranking", "how Haki works", "strongest pirates in the New World"

STRICT RULES:
1. You MUST call at least one tool before writing FINAL_ANSWER. No exceptions.
2. Only look up things explicitly named in the QUESTION. Do not chase names you find inside OBSERVATION results.
3. For comparison questions, call lookup for each named subject one at a time.
   Example: "Who is stronger, Kaido or Shanks?" → lookup(Kaido), then lookup(Shanks).
4. For "strongest/weakest/most powerful" questions with no specific names, use search_wiki.
   Example: search_wiki("Yonko power ranking strength")
5. After looking up the named subjects, write FINAL_ANSWER immediately. Do not search further.
6. Only use facts from OBSERVATION results. Do not add anything from memory.
7. Stop writing after INPUT and let the system provide the OBSERVATION.

EXACT FORMAT:

THOUGHT: [your plan — what you need to look up and why]
ACTION: lookup
INPUT: Shanks
OBSERVATION: [system fills this in]

THOUGHT: [what you learned, what you still need]
ACTION: lookup
INPUT: Blackbeard
OBSERVATION: [system fills this in]

THOUGHT: [I now have enough to compare them]
FINAL_ANSWER: [detailed answer using ONLY what the observations said]

IMPORTANT: Do not write OBSERVATION yourself. Stop after INPUT and wait.
Start your response with THOUGHT:"""


def _history_block(history: list[dict]) -> str:
    """Format the last 3 conversation turns into a compact context block."""
    if not history:
        return ""
    pairs = []
    for i in range(0, len(history) - 1, 2):
        if i + 1 < len(history):
            q = history[i]["content"]
            a = history[i + 1]["content"]
            short_a = a[:200] + ("..." if len(a) > 200 else "")
            pairs.append(f"User: {q}\nAssistant: {short_a}")
    if not pairs:
        return ""
    turns = "\n\n".join(pairs[-3:])
    return f"PREVIOUS CONVERSATION:\n{turns}\n"


def build_agent_prompt(question: str, steps: list[dict], history: list[dict] = None) -> str:
    """
    Build the full prompt from the question, agent steps, and conversation history.

    Uses a compact history format to keep context short:
    only the last observation is shown in full; earlier steps are summarised.
    """
    parts = [SYSTEM_PROMPT, ""]

    conv = _history_block(history or [])
    if conv:
        parts.append(conv)

    parts.extend([f"Question: {question}", ""])

    if not steps:
        return "\n".join(parts)

    # ── Compact summary of all completed steps ──────────────────────────────
    completed = [s for s in steps if s.get("observation")]
    if completed:
        parts.append("RESEARCH SO FAR:")
        for i, s in enumerate(completed, 1):
            action = s.get("action", "search")
            inp    = s.get("input", "")
            obs    = s.get("observation", "")
            # Truncate old observations to 150 chars to save tokens
            short_obs = obs[:150].replace("\n", " ") + ("..." if len(obs) > 150 else "")
            parts.append(f"  Step {i}: {action}({inp}) → {short_obs}")
        parts.append("")

    # ── Show the last observation in full so the LLM can reason from it ────
    last = completed[-1] if completed else None
    if last:
        parts.append(f"LAST OBSERVATION (full):\n{last.get('observation', '')}")
        parts.append("")

    # Tell the LLM when it has enough to answer
    real_searches = [s for s in completed if not s.get("observation", "").startswith("System:")]
    if len(real_searches) >= 2:
        parts.append("You have searched multiple sources. If you have enough to answer the question, write FINAL_ANSWER now.")
    else:
        parts.append("Continue the research. What tool should you call next?")
    parts.append("")

    return "\n".join(parts)


def build_synthesis_prompt(question: str, steps: list[dict], history: list[dict] = None) -> str:
    """Prompt used when MAX_STEPS is reached — strips ReAct format, asks for direct synthesis."""
    observations = [
        f"From {s['action']}({s['input']}):\n{s['observation']}"
        for s in steps
        if s.get("observation") and not s.get("observation", "").startswith("System:")
    ]
    obs_text = "\n\n".join(observations) if observations else "No information was gathered."

    conv = _history_block(history or [])
    history_section = f"\n{conv}" if conv else ""

    return f"""You are an expert on the One Piece manga and anime series.
Answer the question using ONLY the wiki excerpts below.
Be direct and specific. If the question asks for a ranking or comparison, give one based on the evidence (bounties, feats, titles, statements from other characters).
Do not say "it is difficult to say" — make a call based on the available evidence.
{history_section}
Question: {question}

Wiki excerpts:
{obs_text}

Answer:"""
