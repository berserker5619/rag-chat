"""Unit tests for Omniverse ContinuityGraph, routing, and tools."""

from continuity import (
    ContinuityGraph,
    detect_continuities,
    infer_continuity_from_title,
    normalize_entity,
)
from tools import call_tool, _split_continuity


def test_detect_continuities_starwars_and_marvel():
    assert detect_continuities("How did Thrawn die in Legends vs Disney Canon?") == ["canon", "legends"]
    assert detect_continuities("Compare Earth-616 Peter Parker to MCU Spider-Man") == ["earth-616", "mcu"]
    assert detect_continuities("What happened in Earth-1610?") == ["ultimate"]


def test_normalize_entity_strips_wiki_continuity_suffixes():
    assert normalize_entity("Grand Admiral Thrawn/Legends") == "Grand Admiral Thrawn"
    assert normalize_entity("Peter Parker (Earth-616)") == "Peter Parker"
    assert normalize_entity("Spider-Man (MCU)") == "Spider-Man"


def test_infer_continuity_from_title():
    assert infer_continuity_from_title("Luke Skywalker/Legends", "starwars") == "legends"
    assert infer_continuity_from_title("Luke Skywalker", "starwars") == "canon"
    assert infer_continuity_from_title("Peter Parker (Earth-199999)", "marvel") == "mcu"
    assert infer_continuity_from_title("Miles Morales (Earth-1610)", "marvel") == "ultimate"
    assert infer_continuity_from_title("Tony Stark (Earth-616)", "marvel") == "earth-616"
    assert infer_continuity_from_title("Superman (Injustice)", "dc") == "elseworlds"


def test_continuity_graph_detects_entity_collision_and_plans_dialectic():
    g = ContinuityGraph()
    g.add("Grand Admiral Thrawn", "starwars", "canon")
    g.add("Grand Admiral Thrawn/Legends", "starwars", "legends")
    g.add("Ahsoka Tano", "starwars", "canon")

    assert g.continuities_for("Thrawn", universe="starwars") == ["canon", "legends"]
    assert len(g.colliding_entities("starwars")) == 1

    # Ambiguous query about colliding entity -> automatic dialectic plan!
    plan = g.plan_retrieval("How did Grand Admiral Thrawn get defeated?", universe="starwars")
    assert plan["mode"] == "dialectic"
    assert plan["reason"] == "entity_collision"
    assert set(plan["continuities"]) == {"canon", "legends"}

    # Explicit single continuity -> filtered plan
    plan_single = g.plan_retrieval("How did Grand Admiral Thrawn die in Legends?", universe="starwars")
    assert plan_single["mode"] == "filtered"
    assert plan_single["continuities"] == ["legends"]


def test_split_continuity_and_tool_dispatch():
    assert _split_continuity("Thrawn | legends") == ("Thrawn", "legends")
    assert _split_continuity("Spider-Man | Earth-616") == ("Spider-Man", "earth-616")
    assert _split_continuity("Darkseid") == ("Darkseid", None)

    seen = []
    res = call_tool(
        "lookup", "Thrawn | legends",
        lookup_fn=lambda n, c: (seen.append((n, c)) or (["chunk"], ["src"])),
    )
    assert seen == [("Thrawn", "legends")]
    assert res["sources"] == ["src"]
