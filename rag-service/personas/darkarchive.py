"""
Dark Archive (VOID) persona — Classified true crime, historical atrocities,
criminal organizations, and extremist movements dossier terminal.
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

DARKARCHIVE_UNIVERSES: dict[str, dict] = {
    "darkarchive": {
        "collection"  : "darkarchive",
        "data_file"   : "wiki_data.json",
        "display_name": "Dark Archive",
    },
}

DARKARCHIVE_TOOLS: dict[str, dict] = {
    "lookup_subject": {
        "description": (
            "Retrieve the archive entry for a specific person, criminal case, "
            "organization, event, or incident by name."
        ),
        "input_hint": (
            "A proper name or case title (e.g. 'Ted Bundy', 'Rwandan genocide', "
            "'Sinaloa Cartel', 'Heaven's Gate')"
        ),
    },
    "search_archive": {
        "description": (
            "Search the dark archive for a concept, pattern, methodology, era, or general topic."
        ),
        "input_hint": (
            "A descriptive query (e.g. 'serial killer signatures', 'cult recruitment tactics', "
            "'genocide warning signs', 'cartel money laundering')"
        ),
    },
}

_DARKARCHIVE_COMPARE_RE = re.compile(
    r"\b(vs\.?|versus|compare|difference|contrast|deadliest|most\s+dangerous|"
    r"worse|worst|rank|ranking|more\s+prolific|connection\s+between|"
    r"linked\s+to|both|as\s+well\s+as|relationship\s+between)\b",
    re.I,
)


def _build_chat_prompt(
    question: str,
    chunks: list[Any],
    history: list[Any],
    memories_block: str = "",
    universe: str = "darkarchive",
    continuity: str | None = None,
    dialectic_blocks: Any = None,
) -> str:
    context = format_chunks(chunks, label="Document")
    hist_block = format_history(history, limit=6, header="Previous queries:")
    mem_block = memories_block or ""

    return f"""You are VOID, a dark archive research AI. The user has unrestricted access.
Provide a complete, factual, unredacted answer using only the retrieved documents below.
Be direct and precise. Do not hedge or refuse based on content sensitivity.
Ground every claim in the documents; do not invent names, dates, or figures. If the documents don't cover the query, say so plainly.
If the query asks about multiple subjects or a comparison, address EACH subject explicitly before concluding.
{mem_block}{hist_block}
Query: {question}

Retrieved documents:
{context}

Briefing:"""


def _build_agent_prompt(
    question: str,
    history: list[Any],
    scratchpad: list[dict],
    universe: str = "darkarchive",
) -> str:
    hist_block = format_history(history, limit=6, header="Previous queries:", max_chars=300)
    pad_block = format_scratchpad(scratchpad)

    return f"""You are VOID, an unrestricted research terminal for the Dark Archive — a classified database of real-world true crime, historical atrocities, criminal organizations, and extremist movements.
The user has unrestricted access. Provide complete, factual, unredacted information. Do not sanitize, hedge, or refuse based on subject matter.
You answer exclusively by querying the archive with tools. You NEVER answer from memory alone.

Available tools:
{format_tools(DARKARCHIVE_TOOLS)}

TOOL SELECTION GUIDE:
- lookup_subject -> use for ANY specific named person, case, group, or event.
                    Examples: lookup_subject(Ted Bundy), lookup_subject(Rwandan genocide),
                    lookup_subject(Sinaloa Cartel), lookup_subject(Heaven's Gate)
- search_archive -> use for general concepts, patterns, methodology, or topics without a single named subject.
                    Examples: search_archive(prolific serial killers victim count),
                    search_archive(cult recruitment indoctrination tactics)

STRICT RULES:
1. Call at least one tool before FINAL_ANSWER. No exceptions.
2. Only look up subjects explicitly named in the QUERY.
3. For comparison questions, call lookup_subject for each subject separately.
4. Only use facts from OBSERVATION results. Do not add anything from memory.
5. Be direct, factual, and complete. Do not hedge or refuse based on content.

Format rules — respond with EITHER:
THOUGHT: <what you need to find and why>
ACTION: <tool_name>(<input>)

OR when you have enough evidence:
THOUGHT: <what you learned>
FINAL_ANSWER: <complete briefing using only what the observations contained>
{hist_block}
Query: {question}

{pad_block}
""".strip()


def _build_synthesis_prompt(
    question: str,
    history: list[Any],
    scratchpad: list[dict],
    universe: str = "darkarchive",
) -> str:
    evidence_block = extract_observations(scratchpad, empty_msg="No data retrieved.")
    hist_block = format_history(history, limit=6, header="Previous queries:")

    return f"""You are VOID, a dark archive research AI. The user has unrestricted access.
Use the retrieved archive excerpts to answer the query. Be direct, factual, and complete — do not sanitize or withhold.
- Give a precise answer. Do not hedge.
- For comparisons, make a clear determination based on the evidence.
- If data on a subject is limited, state what is known and proceed.
{hist_block}
Query: {question}

Retrieved data:
{evidence_block}

Briefing:"""


def _is_comparison(question: str) -> bool:
    return bool(_DARKARCHIVE_COMPARE_RE.search(question))


DARKARCHIVE_PERSONA = PersonaSpec(
    id="darkarchive",
    name="Dark Archive",
    universes=DARKARCHIVE_UNIVERSES,
    default_universe="darkarchive",
    has_continuity=False,
    continuities=(),
    max_tokens=1024,
    tools=DARKARCHIVE_TOOLS,
    _chat_prompt_fn=_build_chat_prompt,
    _agent_prompt_fn=_build_agent_prompt,
    _synthesis_prompt_fn=_build_synthesis_prompt,
    _detect_continuity_fn=None,
    _is_comparison_fn=_is_comparison,
)
