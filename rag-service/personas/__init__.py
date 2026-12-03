"""
Persona Registry for the unified RAG service.
"""

from __future__ import annotations

from .base import PersonaSpec
from .darkarchive import DARKARCHIVE_PERSONA
from .omniverse import OMNIVERSE_PERSONA
from .otakuai import OTAKUAI_PERSONA

PERSONAS: dict[str, PersonaSpec] = {
    "omniverse"  : OMNIVERSE_PERSONA,
    "otakuai"    : OTAKUAI_PERSONA,
    "darkarchive": DARKARCHIVE_PERSONA,
}


def get_persona(persona_id: str) -> PersonaSpec:
    """Return the registered PersonaSpec for `persona_id`, or raise KeyError."""
    key = (persona_id or "").strip().lower()
    if key not in PERSONAS:
        valid = ", ".join(sorted(PERSONAS.keys()))
        raise KeyError(f"Unknown persona {persona_id!r}. Valid personas: {valid}")
    return PERSONAS[key]


__all__ = [
    "PersonaSpec",
    "OMNIVERSE_PERSONA",
    "OTAKUAI_PERSONA",
    "DARKARCHIVE_PERSONA",
    "PERSONAS",
    "get_persona",
]
