"""
Continuity Router & Entity-Continuity Graph for Omniverse.

Solves the multiverse entity-collision problem where the same character or event
has contradictory biographies across timelines (e.g. Star Wars Canon vs Legends,
Marvel Earth-616 vs MCU vs Ultimate, DC Prime Earth vs Elseworlds).
"""

import re
from collections import defaultdict
from typing import Iterable


# ── Continuity alias patterns ────────────────────────────────────────────────
# Maps canonical continuity keys to regexes that match user phrasing.

CONTINUITY_PATTERNS: dict[str, re.Pattern] = {
    # Star Wars
    "canon"      : re.compile(r"\b(canon|disney\s+canon|new\s+canon)\b", re.I),
    "legends"    : re.compile(r"\b(legends|expanded\s+universe|\beu\b|old\s+canon)\b", re.I),
    # Marvel
    "earth-616"  : re.compile(r"\b(earth[-\s]?616|616|main\s+comics?|comic\s+canon)\b", re.I),
    "mcu"        : re.compile(r"\b(mcu|earth[-\s]?199999|marvel\s+cinematic|movies?)\b", re.I),
    "ultimate"   : re.compile(r"\b(ultimate|earth[-\s]?1610|1610)\b", re.I),
    # DC
    "prime-earth": re.compile(r"\b(prime[-\s]?earth|earth[-\s]?0|post[-\s]?crisis|new\s+52|rebirth)\b", re.I),
    "elseworlds" : re.compile(r"\b(elseworlds?|dceu|snyderverse|injustice|earth[-\s]?2|alternate)\b", re.I),
}

CONTINUITY_LABELS: dict[str, str] = {
    "canon"      : "Star Wars Canon",
    "legends"    : "Star Wars Legends",
    "earth-616"  : "Marvel Earth-616",
    "mcu"        : "Marvel MCU (Earth-199999)",
    "ultimate"   : "Marvel Ultimate (Earth-1610)",
    "prime-earth": "DC Prime Earth",
    "elseworlds" : "DC Elseworlds / Alternate",
}

_COMPARE_RE = re.compile(
    r"\b(vs\.?|versus|compare|difference|differ|changed|contrast|both|"
    r"reconcile|canon\s+vs|legends\s+vs|616\s+vs|mcu\s+vs|stronger|who\s+would\s+win)\b",
    re.I,
)

_ENTITY_STOP = {
    "Compare", "Who", "What", "Which", "How", "The", "Is", "Are",
    "If", "Would", "Could", "Does", "Can", "Why", "When", "Tell",
    "In", "Between", "Canon", "Legends", "Marvel", "Star", "Wars",
    "Earth", "Prime", "Ultimate", "Elseworlds", "Disney", "Comics",
}


def detect_continuities(text: str, allowed: Iterable[str] | None = None) -> list[str]:
    """Return all canonical continuity keys explicitly mentioned in `text`."""
    allowed_set = set(allowed) if allowed is not None else None
    found: list[str] = []
    for key, pattern in CONTINUITY_PATTERNS.items():
        if allowed_set is not None and key not in allowed_set:
            continue
        if pattern.search(text):
            found.append(key)
    return found


def is_comparison_query(question: str) -> bool:
    """True when the question asks to compare, contrast, or reconcile subjects/realities."""
    return bool(_COMPARE_RE.search(question))


def extract_entities(question: str) -> list[str]:
    """Pull capitalized proper-noun phrases (e.g. 'Grand Admiral Thrawn', 'Gwen Stacy')."""
    raw = re.findall(r"\b([A-Z][a-zA-Z0-9.\-]+(?:\s+[A-Z][a-zA-Z0-9.\-]+)*)\b", question)
    ents: list[str] = []
    for r in raw:
        parts = r.split()
        while parts and parts[0] in _ENTITY_STOP:
            parts = parts[1:]
        cand = " ".join(parts).strip()
        if len(cand) >= 3 and cand not in ents:
            ents.append(cand)
    return ents[:4]


def continuity_label(key: str) -> str:
    return CONTINUITY_LABELS.get(key, key)


def normalize_entity(name: str) -> str:
    """Strip wiki continuity suffixes like 'Luke Skywalker/Legends' or 'Peter Parker (Earth-616)'."""
    cleaned = re.sub(r"\s*/\s*(Legends|Canon)$", "", name, flags=re.I)
    cleaned = re.sub(r"\s*\((Earth-\d+|MCU|Legends|Canon|Prime Earth|Elseworlds)\)$", "", cleaned, flags=re.I)
    return cleaned.strip()


def infer_continuity_from_title(title: str, universe: str) -> str:
    """Infer continuity from Fandom page title conventions when scraping/indexing."""
    lower = title.lower()
    if universe == "starwars":
        if "/legends" in lower or "(legends)" in lower:
            return "legends"
        return "canon"
    if universe == "marvel":
        if "earth-199999" in lower or "(mcu)" in lower:
            return "mcu"
        if "earth-1610" in lower or "(ultimate)" in lower:
            return "ultimate"
        return "earth-616"
    if universe == "dc":
        if any(tag in lower for tag in ("elseworlds", "injustice", "dceu", "earth-2", "earth-3")):
            return "elseworlds"
        return "prime-earth"
    return "canon"


class ContinuityGraph:
    """
    Lightweight entity-to-continuity index built from chunk metadata.

    Tracks which continuities each normalized entity appears in, enabling:
      1. Automatic ambiguity detection when a character exists in multiple realities.
      2. Parallel continuity-sliced retrieval instead of blending timelines.
    """

    def __init__(self) -> None:
        # entity_lower -> {continuity -> set of universes}
        self._entity_continuities: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        # entity_lower -> canonical display name
        self._display_names: dict[str, str] = {}

    def add(self, source_title: str, universe: str, continuity: str) -> None:
        norm = normalize_entity(source_title)
        if not norm:
            return
        key = norm.lower()
        self._display_names.setdefault(key, norm)
        self._entity_continuities[key][continuity].add(universe)

    def continuities_for(self, entity: str, universe: str | None = None) -> list[str]:
        """Return sorted continuities where `entity` exists (optionally scoped to `universe`)."""
        key = normalize_entity(entity).lower()
        cmap = self._entity_continuities.get(key)
        if not cmap:
            # Substring fallback for partial names like "Thrawn" -> "Grand Admiral Thrawn"
            matches: dict[str, set[str]] = defaultdict(set)
            for ek, emap in self._entity_continuities.items():
                if key and (key in ek or ek in key):
                    for cont, unis in emap.items():
                        matches[cont].update(unis)
            cmap = matches
        result = []
        for cont, unis in cmap.items():
            if universe is None or universe == "all" or universe in unis:
                result.append(cont)
        return sorted(result)

    def colliding_entities(self, universe: str | None = None) -> list[dict]:
        """Return entities that appear in 2+ continuities."""
        out = []
        for key, cmap in self._entity_continuities.items():
            conts = [
                c for c, unis in cmap.items()
                if universe is None or universe == "all" or universe in unis
            ]
            if len(conts) >= 2:
                out.append({
                    "entity"      : self._display_names[key],
                    "continuities": sorted(conts),
                })
        return sorted(out, key=lambda x: x["entity"])

    def plan_retrieval(self, question: str, universe: str = "all",
                       allowed_continuities: Iterable[str] | None = None) -> dict:
        """
        Decide how to slice retrieval for `question`:
          - explicit continuities mentioned by the user -> retrieve each slice
          - colliding entity in graph with no explicit continuity -> retrieve all
            its continuities side-by-side so timelines are never blended
          - otherwise -> single unfiltered retrieval
        """
        explicit = detect_continuities(question, allowed=allowed_continuities)
        entities = extract_entities(question)

        if explicit:
            return {
                "mode"        : "dialectic" if len(explicit) >= 2 else "filtered",
                "continuities": explicit,
                "entities"    : entities,
                "reason"      : "explicit_continuity",
            }

        # Check if any extracted entity collides across continuities in the graph
        colliding: list[str] = []
        for ent in entities:
            conts = self.continuities_for(ent, universe=universe)
            if len(conts) >= 2:
                for c in conts:
                    if c not in colliding:
                        colliding.append(c)

        if len(colliding) >= 2:
            return {
                "mode"        : "dialectic",
                "continuities": colliding[:3],
                "entities"    : entities,
                "reason"      : "entity_collision",
            }

        return {
            "mode"        : "standard",
            "continuities": [],
            "entities"    : entities,
            "reason"      : "default",
        }

    def stats(self) -> dict:
        return {
            "total_entities"    : len(self._entity_continuities),
            "colliding_entities": len(self.colliding_entities()),
        }
