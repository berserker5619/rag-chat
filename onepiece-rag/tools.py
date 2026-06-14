"""
Tool definitions for the One Piece ReAct agent.

Two tools:
  - lookup(name)       — any named entity, two-query retrieval for better coverage
  - search_wiki(query) — general concepts, events, rankings, open-ended questions
"""

_retrieve_fn = None
_lookup_fn   = None


def init_tools(retrieve_fn, lookup_fn):
    global _retrieve_fn, _lookup_fn
    _retrieve_fn = retrieve_fn
    _lookup_fn   = lookup_fn


# ─── Tool registry ─────────────────────────────────────────────────────────

TOOLS = {
    "lookup": {
        "description": (
            "Look up any specific named entity in One Piece — character, ship, "
            "location, organization, Devil Fruit, sword, race, technique, anything "
            "with a proper name."
        ),
        "input_hint": "The name only, e.g. 'Shanks', 'Thousand Sunny', 'Raftel', 'Gomu Gomu no Mi'",
    },
    "search_wiki": {
        "description": (
            "Search the wiki for general information — concepts, events, rankings, "
            "or questions that don't have a single named subject."
        ),
        "input_hint": "A descriptive query, e.g. 'Yonko power ranking strength' or 'how Haki works'",
    },
}


# ─── Tool implementations ──────────────────────────────────────────────────

def lookup(name: str) -> dict:
    chunks, sources = _lookup_fn(name)
    return {
        "text"   : "\n\n".join(chunks),
        "sources": list(dict.fromkeys(sources))[:3],
    }


def search_wiki(query: str) -> dict:
    chunks, sources = _retrieve_fn(query)
    return {
        "text"   : "\n\n".join(chunks),
        "sources": list(dict.fromkeys(sources))[:3],
    }


# ─── Dispatcher ────────────────────────────────────────────────────────────

def call_tool(name: str, input_text: str) -> dict:
    dispatch = {
        "lookup"     : lookup,
        "search_wiki": search_wiki,
    }
    fn = dispatch.get(name)
    if fn is None:
        valid = ", ".join(TOOLS.keys())
        return {
            "text"   : f"Unknown tool '{name}'. Valid tools: {valid}",
            "sources": [],
        }
    return fn(input_text)
