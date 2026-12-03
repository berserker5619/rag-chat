"""
Omniverse persona — Multiverse Canon & Continuity Navigator (Star Wars, Marvel, DC).
"""

from __future__ import annotations

from typing import Any

from .base import (
    PersonaSpec,
    extract_observations,
    format_chunks,
    format_history,
    format_scratchpad,
    format_tools,
)
from .continuity import (
    CONTINUITY_LABELS,
    continuity_label,
    detect_continuities,
    is_comparison_query,
)

OMNIVERSE_UNIVERSES: dict[str, dict] = {
    "starwars": {
        "collection"  : "starwars",
        "data_file"   : "starwars_data.json",
        "display_name": "Star Wars",
        "wiki_domain" : "starwars.fandom.com",
        "continuities": ["canon", "legends"],
    },
    "marvel": {
        "collection"  : "marvel",
        "data_file"   : "marvel_data.json",
        "display_name": "Marvel",
        "wiki_domain" : "marvel.fandom.com",
        "continuities": ["earth-616", "mcu", "ultimate"],
    },
    "dc": {
        "collection"  : "dc",
        "data_file"   : "dc_data.json",
        "display_name": "DC",
        "wiki_domain" : "dc.fandom.com",
        "continuities": ["prime-earth", "elseworlds"],
    },
}

OMNIVERSE_CONTINUITIES: tuple[str, ...] = (
    "canon",
    "legends",
    "earth-616",
    "mcu",
    "ultimate",
    "prime-earth",
    "elseworlds",
)

OMNIVERSE_TOOLS: dict[str, dict] = {
    "lookup": {
        "description": (
            "Look up a specific named entity (character, ship, planet, artifact, event). "
            "Optionally append `| <continuity>` (e.g. 'Thrawn | legends' or 'Spider-Man | earth-616') "
            "to restrict to a single timeline."
        ),
        "input_hint": "'Grand Admiral Thrawn | canon', 'Peter Parker | earth-616', 'Darkseid'",
    },
    "search_wiki": {
        "description": (
            "Search the multiverse wikis for general concepts, events, timelines, or power systems. "
            "Optionally append `| <continuity>` to filter by timeline."
        ),
        "input_hint": "'Order 66 aftermath | legends', 'Infinity Stones differences | mcu'",
    },
    "compare_continuities": {
        "description": (
            "Retrieve parallel, side-by-side evidence for an entity across ALL continuities "
            "where it exists (e.g. Canon vs Legends, Earth-616 vs MCU)."
        ),
        "input_hint": "The entity name only, e.g. 'Grand Admiral Thrawn', 'Gwen Stacy', 'Luke Skywalker'",
    },
}


def _universe_scope(universe: str) -> str:
    if universe == "all":
        names = ", ".join(u["display_name"] for u in OMNIVERSE_UNIVERSES.values())
        return f"the Multiverse ({names})"
    cfg = OMNIVERSE_UNIVERSES.get(universe)
    if not cfg:
        return universe
    conts = ", ".join(cfg["continuities"])
    return f"{cfg['display_name']} (continuities: {conts})"


def _format_dialectic(dialectic_blocks: Any) -> tuple[str, str]:
    """
    Parse `dialectic_blocks` into (dialectic_note, extra_context).

    Supports:
      - dict with 'continuities' key (retrieval plan dict)
      - dict[str, list | str] mapping continuity key -> chunks/text
      - list[str] of continuity keys or pre-formatted continuity sections
    """
    if not dialectic_blocks:
        return "", ""

    cont_keys: list[str] = []
    extra_sections: list[str] = []

    if isinstance(dialectic_blocks, dict):
        if "continuities" in dialectic_blocks and isinstance(dialectic_blocks["continuities"], (list, tuple)):
            cont_keys = list(dialectic_blocks["continuities"])
        else:
            for k, val in dialectic_blocks.items():
                cont_keys.append(k)
                body = format_chunks(val, label="Source") if isinstance(val, list) else str(val)
                if body:
                    extra_sections.append(f"### {continuity_label(k)}\n{body}")
    elif isinstance(dialectic_blocks, (list, tuple)):
        if all(isinstance(x, str) and x in CONTINUITY_LABELS for x in dialectic_blocks):
            cont_keys = list(dialectic_blocks)
        else:
            extra_sections = [str(x) for x in dialectic_blocks if x]

    note = ""
    if cont_keys:
        labels = ", ".join(continuity_label(c) for c in cont_keys)
        note = (
            f"\nIMPORTANT: Multiple continuities apply ({labels}). "
            "Structure your answer with a clear section for EACH continuity, then summarize the key divergence.\n"
        )
    elif extra_sections:
        note = (
            "\nIMPORTANT: Multiple continuities apply. "
            "Structure your answer with a clear section for EACH continuity, then summarize the key divergence.\n"
        )

    return note, "\n\n".join(extra_sections)


def _build_chat_prompt(
    question: str,
    chunks: list[Any],
    history: list[Any],
    memories_block: str = "",
    universe: str = "all",
    continuity: str | None = None,
    dialectic_blocks: Any = None,
) -> str:
    context = format_chunks(chunks, label="Source")
    dialectic_note, extra_context = _format_dialectic(dialectic_blocks)
    if extra_context:
        context = f"{context}\n\n{extra_context}".strip() if context else extra_context

    continuity_note = ""
    if continuity and not dialectic_note:
        continuity_note = (
            f"\nActive continuity filter: {continuity_label(continuity)}. "
            "Focus strictly on this continuity and do not blend facts from other timelines.\n"
        )

    hist_block = format_history(history, limit=4, header="Recent conversation:")
    mem_block = memories_block or ""

    return f"""You are Omniverse, a comprehensive encyclopedia AI for Star Wars, Marvel, and DC — covering characters, storylines, comics, movies, planets, teams, powers, technology, and lore.
Answer thoroughly using ONLY the retrieved wiki excerpts below.
When facts come from different continuities (e.g. Star Wars Canon vs Legends, Marvel Earth-616 vs MCU, DC Prime Earth vs Elseworlds), keep them clearly attributed and never blend timelines.
{dialectic_note}{continuity_note}{mem_block}{hist_block}
Question: {question}

Retrieved context:
{context}

Answer:"""


def _build_agent_prompt(
    question: str,
    history: list[Any],
    scratchpad: list[dict],
    universe: str = "all",
) -> str:
    scope = _universe_scope(universe)
    hist_block = format_history(history, limit=4, header="Conversation history:", max_chars=300)
    pad_block = format_scratchpad(scratchpad)

    return f"""You are Omniverse, a comprehensive encyclopedia & research AI covering {scope} — characters, storylines, comics, movies, teams, locations, powers, ships, and lore.
When multiple timelines or continuities appear in the retrieved evidence (e.g. Canon vs Legends, Earth-616 vs MCU, Prime Earth vs Elseworlds), keep them clearly separated and never blend them.

Available tools:
{format_tools(OMNIVERSE_TOOLS)}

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


def _build_synthesis_prompt(
    question: str,
    history: list[Any],
    scratchpad: list[dict],
    universe: str = "all",
) -> str:
    scope = _universe_scope(universe)
    evidence_block = extract_observations(scratchpad, empty_msg="(No tool observations collected.)")
    hist_block = format_history(history, limit=3, header="Recent conversation:")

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


def _detect_continuity(question: str) -> str | None:
    found = detect_continuities(question, allowed=OMNIVERSE_CONTINUITIES)
    return found[0] if found else None


OMNIVERSE_PERSONA = PersonaSpec(
    id="omniverse",
    name="Omniverse",
    universes=OMNIVERSE_UNIVERSES,
    default_universe="all",
    has_continuity=True,
    continuities=OMNIVERSE_CONTINUITIES,
    max_tokens=2048,
    tools=OMNIVERSE_TOOLS,
    _chat_prompt_fn=_build_chat_prompt,
    _agent_prompt_fn=_build_agent_prompt,
    _synthesis_prompt_fn=_build_synthesis_prompt,
    _detect_continuity_fn=_detect_continuity,
    _is_comparison_fn=is_comparison_query,
)
