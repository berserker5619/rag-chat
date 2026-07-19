"""
Dark Archive RAG tools for the ReAct agent.

Two tools:
  lookup_subject(name)   — retrieve entry for a specific person, case, group, or event
  search_archive(query)  — broad search for concepts, patterns, or topics
"""

from typing import Callable

_retrieve_fn: Callable | None = None
_lookup_fn:   Callable | None = None


def init_tools(retrieve_fn: Callable, lookup_fn: Callable):
    global _retrieve_fn, _lookup_fn
    _retrieve_fn = retrieve_fn
    _lookup_fn   = lookup_fn


TOOLS = {
    "lookup_subject": {
        "description": "Retrieve the archive entry for a specific person, criminal case, organization, event, or incident by name.",
        "input_hint" : "A proper name or case title (e.g. 'Ted Bundy', 'Rwandan genocide', 'Sinaloa Cartel', 'Heaven's Gate')",
    },
    "search_archive": {
        "description": "Search the dark archive for a concept, pattern, methodology, era, or general topic.",
        "input_hint" : "A descriptive query (e.g. 'serial killer signatures', 'cult recruitment tactics', 'genocide warning signs', 'cartel money laundering')",
    },
}


def call_tool(name: str, inp: str, retrieve_fn=None, lookup_fn=None) -> dict:
    rfn = retrieve_fn or _retrieve_fn
    lfn = lookup_fn   or _lookup_fn

    if name == "lookup_subject":
        if lfn is None:
            raise RuntimeError("lookup function not initialized")
        chunks, sources = lfn(inp)
        return {"text": "\n\n".join(chunks[:4]), "sources": sources[:4]}

    if name == "search_archive":
        if rfn is None:
            raise RuntimeError("retrieve function not initialized")
        chunks, sources = rfn(inp)
        return {"text": "\n\n".join(chunks[:4]), "sources": sources[:4]}

    raise ValueError(f"Unknown tool: {name}")
