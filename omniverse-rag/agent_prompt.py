"""Prompt builders for the Omniverse continuity-aware ReAct agent."""

from tools import TOOLS
from config import SUPPORTED_UNIVERSES


def _format_tools() -> str:
    lines = []
    for name, info in TOOLS.items():
        lines.append(f"  - {name}: {info['description']}\n    Example input: {info['input_hint']}")
    return "\n".join(lines)


def _universe_scope(universe: str) -> str:
    if universe == "all":
        names = ", ".join(u["display_name"] for u in SUPPORTED_UNIVERSES.values())
        return f"the Multiverse ({names})"
    cfg = SUPPORTED_UNIVERSES.get(universe)
    if not cfg:
        return universe
    conts = ", ".join(cfg["continuities"])
    return f"{cfg['display_name']} (continuities: {conts})"


def build_agent_prompt(question: str, history: list, scratchpad: list[dict],
                       universe: str = "all") -> str:
    scope = _universe_scope(universe)
    hist_block = ""
    if history:
        recent = "\n".join(f"{m['role']}: {m['content']}" for m in history[-4:])
        hist_block = f"\nConversation history:\n{recent}\n"

    pad_lines = []
    for step in scratchpad:
        t = step.get("type")
        if t == "thought":
            pad_lines.append(f"THOUGHT: {step['content']}")
        elif t == "action":
            pad_lines.append(f"ACTION: {step['tool']}({step['input']})")
        elif t == "observation":
            pad_lines.append(f"OBSERVATION: {step['content']}")
    pad_block = "\n".join(pad_lines)

    return f"""You are Omniverse, a comprehensive encyclopedia & research AI covering {scope} — characters, storylines, comics, movies, teams, locations, powers, ships, and lore.
When multiple timelines or continuities appear in the retrieved evidence (e.g. Canon vs Legends, Earth-616 vs MCU, Prime Earth vs Elseworlds), keep them clearly separated and never blend them.

Available tools:
{_format_tools()}

Format rules — respond with EITHER:
THOUGHT: <brief reasoning>
ACTION: <tool_name>(<input>)

OR when you have enough evidence:
THOUGHT: <brief reasoning>
FINAL_ANSWER: <complete, well-structured answer with explicit continuity labels>
{hist_block}
Question: {question}

{pad_block}
""".strip()


def build_synthesis_prompt(question: str, history: list, scratchpad: list[dict],
                           universe: str = "all") -> str:
    scope = _universe_scope(universe)
    evidence = []
    for step in scratchpad:
        if step.get("type") == "observation":
            evidence.append(step["content"])
    evidence_block = "\n\n---\n\n".join(evidence) if evidence else "(No tool observations collected.)"

    hist_block = ""
    if history:
        recent = "\n".join(f"{m['role']}: {m['content']}" for m in history[-3:])
        hist_block = f"\nRecent conversation:\n{recent}\n"

    return f"""You are Omniverse, a multiverse canon & continuity research AI covering {scope}.
Synthesize a clear, grounded answer to the user's question using ONLY the retrieved evidence below.

Rules:
- Keep continuities strictly separated (e.g., use clear headings or bullets like **Star Wars Canon** vs **Star Wars Legends**, or **Earth-616** vs **MCU**).
- Highlight key divergences or retcons when multiple realities appear in the evidence.
- Ground every claim in the evidence. If a continuity has no retrieved evidence, say so plainly.
{hist_block}
Question: {question}

Retrieved Evidence:
{evidence_block}

Answer:"""
