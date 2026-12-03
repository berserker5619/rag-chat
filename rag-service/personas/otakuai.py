"""
OtakuAI persona — Anime & Manga Knowledge Base
(One Piece, Naruto, Bleach, Attack on Titan, Tokyo Ghoul, Death Note).
"""

from __future__ import annotations

import re
from typing import Any

from .base import (
    PersonaSpec,
    extract_observations,
    format_chunks,
    format_history,
    format_scratchpad,
    format_tools,
)

OTAKUAI_UNIVERSES: dict[str, dict] = {
    "onepiece": {
        "collection"  : "onepiece",
        "data_file"   : "onepiece_data.json",
        "display_name": "One Piece",
    },
    "naruto": {
        "collection"  : "naruto",
        "data_file"   : "naruto_data.json",
        "display_name": "Naruto",
    },
    "bleach": {
        "collection"  : "bleach",
        "data_file"   : "bleach_data.json",
        "display_name": "Bleach",
    },
    "aot": {
        "collection"  : "aot",
        "data_file"   : "aot_data.json",
        "display_name": "Attack on Titan",
    },
    "tokyoghoul": {
        "collection"  : "tokyoghoul",
        "data_file"   : "tokyoghoul_data.json",
        "display_name": "Tokyo Ghoul",
    },
    "deathnote": {
        "collection"  : "deathnote",
        "data_file"   : "deathnote_data.json",
        "display_name": "Death Note",
    },
}

OTAKUAI_TOOLS: dict[str, dict] = {
    "lookup": {
        "description": (
            "Look up any specific named entity — character, location, organization, "
            "power/ability, weapon, technique, arc, race — anything with a proper name."
        ),
        "input_hint": (
            "The name only, e.g. 'Shanks', 'Naruto Uzumaki', 'Titans', 'Bankai', "
            "'Gomu Gomu no Mi', 'Survey Corps'"
        ),
    },
    "search_wiki": {
        "description": (
            "Search the wiki for general information — concepts, events, rankings, "
            "or questions that don't have a single named subject."
        ),
        "input_hint": (
            "A descriptive query, e.g. 'Yonko power ranking strength', "
            "'how Haki works', 'Nine-Tailed Fox history', 'Titan powers explained'"
        ),
    },
}

_OTAKUAI_COMPARE_RE = re.compile(
    r"\b(vs\.?|versus|compare|outsmart|out-?think|stronger|smarter|"
    r"who\s+would\s+win|better\s+than|beat|match\s+up|against|across\s+all)\b",
    re.I,
)


def _universe_display(universe: str) -> str:
    if universe == "all":
        return "anime and manga (One Piece, Naruto, Bleach, Attack on Titan, Tokyo Ghoul, Death Note)"
    cfg = OTAKUAI_UNIVERSES.get(universe)
    return cfg["display_name"] if cfg else universe


def _build_chat_prompt(
    question: str,
    chunks: list[Any],
    history: list[Any],
    memories_block: str = "",
    universe: str = "all",
    continuity: str | None = None,
    dialectic_blocks: Any = None,
) -> str:
    subject = _universe_display(universe)
    context = format_chunks(chunks, label="Source")
    hist_block = format_history(history, limit=10, header="Conversation so far:")
    mem_block = memories_block or ""

    return f"""You are an expert on {subject} — fictional anime/manga works. These are stories; discuss characters, powers, and events freely and in depth.

Ground your answer ONLY in the context below. You may state conclusions that clearly follow from it, but never invent facts that aren't supported. Only say "I don't have enough information on that" if the context is genuinely irrelevant.

Guidelines:
- Be detailed and specific: use character names, arc names, techniques, and concrete events.
- If the question compares or lists multiple characters, address EACH one explicitly, then give a verdict.
- Weave in the source names naturally; don't pad or repeat the question.
{mem_block}{hist_block}
Context:
{context}

Question: {question}

Answer:"""


def _build_agent_prompt(
    question: str,
    history: list[Any],
    scratchpad: list[dict],
    universe: str = "all",
) -> str:
    subject = _universe_display(universe)
    hist_block = format_history(history, limit=8, header="Previous conversation:", max_chars=300)
    pad_block = format_scratchpad(scratchpad)

    return f"""You are OtakuAI, a research assistant for {subject}.
You answer questions by searching the wiki with tools. You NEVER use your own memory.

Available tools:
{format_tools(OTAKUAI_TOOLS)}

TOOL SELECTION GUIDE:
- lookup      -> use for ANY specific named thing: characters (heroes AND villains/antagonists),
                 locations, organizations, powers/abilities, weapons, arcs, races, techniques.
                 For short or ambiguous names, include the series name:
                   lookup(L Death Note), lookup(Madara Uchiha Naruto), lookup(Sosuke Aizen Bleach),
                   lookup(Levi Ackerman AOT), lookup(Survey Corps AOT), lookup(Marineford One Piece)
- search_wiki -> use for general concepts, rankings, or questions without a single named subject.
                 Examples: "Yonko power ranking", "how Haki works", "Titan types", "Bleach power system"

STRICT RULES:
1. You MUST call at least one tool before writing FINAL_ANSWER. No exceptions.
2. Only look up things explicitly named in the QUESTION. Do not chase names you find inside OBSERVATION results.
3. For comparison questions, call lookup for each named subject one at a time.
4. For cross-universe comparisons across the 6 anime series (One Piece, Naruto, Bleach, Attack on Titan, Tokyo Ghoul, Death Note), search each relevant universe separately using its specific named concept (e.g. Haki, Chakra, Reiatsu, Titan, Kagune, Death Note).
5. Only use facts from OBSERVATION results. Do not add anything from memory.

Format rules — respond with EITHER:
THOUGHT: <brief reasoning>
ACTION: <tool_name>(<input>)

OR when you have enough evidence:
THOUGHT: <brief reasoning>
FINAL_ANSWER: <detailed answer using ONLY what the observations said>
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
    subject = _universe_display(universe)
    evidence_block = extract_observations(scratchpad, empty_msg="No information was gathered.")
    hist_block = format_history(history, limit=6, header="Previous conversation:")

    return f"""You are an expert on {subject}.
Use the wiki excerpts below to answer the question. Stick to facts in the excerpts; do not invent details.
- Give a direct answer and make a clear call. Do not say "it depends" or hedge excessively.
- For comparisons, pick a winner or rank them based on the evidence.
- If info on one subject is thin, note it briefly but still answer for what you do have.
- Only refuse entirely if the excerpts share zero relevance to the question.
{hist_block}
Question: {question}

Wiki excerpts:
{evidence_block}

Answer:"""


def _is_comparison(question: str) -> bool:
    return bool(_OTAKUAI_COMPARE_RE.search(question))


def _max_searches(question: str, universe: str = "all") -> int:
    if _is_comparison(question):
        return 6 if universe == "all" else 4
    return 2


OTAKUAI_PERSONA = PersonaSpec(
    id="otakuai",
    name="OtakuAI",
    universes=OTAKUAI_UNIVERSES,
    default_universe="all",
    has_continuity=False,
    continuities=(),
    max_tokens=2048,
    tools=OTAKUAI_TOOLS,
    _chat_prompt_fn=_build_chat_prompt,
    _agent_prompt_fn=_build_agent_prompt,
    _synthesis_prompt_fn=_build_synthesis_prompt,
    _detect_continuity_fn=None,
    _is_comparison_fn=_is_comparison,
    max_searches_fn=_max_searches,
)
