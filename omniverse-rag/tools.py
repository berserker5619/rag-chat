"""
Tool definitions for the Omniverse ReAct agent.

Three tools:
  - lookup(name)               — look up a specific character/event/faction (optional `| continuity`)
  - search_wiki(query)         — general multiverse search (optional `| continuity`)
  - compare_continuities(name) — parallel side-by-side lookup across every continuity where `name` exists
"""

from typing import Any, Callable
from continuity import detect_continuities

_retrieve_fn: Callable[..., Any] | None = None
_lookup_fn: Callable[..., Any] | None   = None
_compare_fn: Callable[..., Any] | None  = None


def init_tools(retrieve_fn, lookup_fn, compare_fn=None):
    global _retrieve_fn, _lookup_fn, _compare_fn
    _retrieve_fn = retrieve_fn
    _lookup_fn   = lookup_fn
    _compare_fn  = compare_fn


TOOLS = {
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


def _split_continuity(text: str) -> tuple[str, str | None]:
    if "|" in text:
        head, tail = text.rsplit("|", 1)
        conts = detect_continuities(tail)
        return head.strip(), (conts[0] if conts else tail.strip().lower() or None)
    return text.strip(), None


def lookup(name: str, retrieve_fn=None, lookup_fn=None) -> dict:
    fn = lookup_fn or _lookup_fn
    if fn is None:
        return {"text": "Lookup tool not initialized.", "sources": []}
    clean, cont = _split_continuity(name)
    chunks, sources = fn(clean, cont)
    return {
        "text"   : "\n\n".join(chunks),
        "sources": list(dict.fromkeys(sources))[:4],
    }


def search_wiki(query: str, retrieve_fn=None, lookup_fn=None) -> dict:
    fn = retrieve_fn or _retrieve_fn
    if fn is None:
        return {"text": "Search tool not initialized.", "sources": []}
    clean, cont = _split_continuity(query)
    chunks, sources = fn(clean, cont)
    return {
        "text"   : "\n\n".join(chunks),
        "sources": list(dict.fromkeys(sources))[:4],
    }


def compare_continuities(entity: str, compare_fn=None) -> dict:
    fn = compare_fn or _compare_fn
    if fn is None:
        return {"text": "Continuity comparison not initialized.", "sources": []}
    chunks, sources = fn(entity.strip())
    return {
        "text"   : "\n\n".join(chunks),
        "sources": list(dict.fromkeys(sources))[:6],
    }


def call_tool(name: str, input_text: str,
              retrieve_fn=None, lookup_fn=None, compare_fn=None) -> dict:
    if name == "lookup":
        return lookup(input_text, retrieve_fn=retrieve_fn, lookup_fn=lookup_fn)
    if name == "search_wiki":
        return search_wiki(input_text, retrieve_fn=retrieve_fn, lookup_fn=lookup_fn)
    if name == "compare_continuities":
        return compare_continuities(input_text, compare_fn=compare_fn)

    valid = ", ".join(TOOLS.keys())
    return {
        "text"   : f"Unknown tool '{name}'. Valid tools: {valid}",
        "sources": [],
    }
