"""
Tool definitions for the OtakuAI ReAct agent.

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


# ── Tool registry ─────────────────────────────────────────────────────────────

TOOLS = {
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


# ── Tool implementations ──────────────────────────────────────────────────────

def lookup(name: str, retrieve_fn=None, lookup_fn=None) -> dict:
    fn = lookup_fn or _lookup_fn
    chunks, sources = fn(name)
    return {
        "text"   : "\n\n".join(chunks),
        "sources": list(dict.fromkeys(sources))[:3],
    }


def search_wiki(query: str, retrieve_fn=None, lookup_fn=None) -> dict:
    fn = retrieve_fn or _retrieve_fn
    chunks, sources = fn(query)
    return {
        "text"   : "\n\n".join(chunks),
        "sources": list(dict.fromkeys(sources))[:3],
    }


# ── Dispatcher ────────────────────────────────────────────────────────────────

def call_tool(name: str, input_text: str,
              retrieve_fn=None, lookup_fn=None) -> dict:
    if name == "lookup":
        return lookup(input_text, retrieve_fn=retrieve_fn, lookup_fn=lookup_fn)
    if name == "search_wiki":
        return search_wiki(input_text, retrieve_fn=retrieve_fn, lookup_fn=lookup_fn)

    valid = ", ".join(TOOLS.keys())
    return {
        "text"   : f"Unknown tool '{name}'. Valid tools: {valid}",
        "sources": [],
    }
