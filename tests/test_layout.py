"""Checks that every building fits the map exactly:
inside the map, not on a road, not on the plaza, not overlapping another
building, and with a short walk from its door to a road. Also checks that
every NPC reference (home, current location, schedule) points to a real place."""
import json
import re
from itertools import combinations
from pathlib import Path

import pytest

SEED = json.loads((Path(__file__).resolve().parents[1] / "data" / "world_seed.json")
                  .read_text(encoding="utf-8"))
MAP = SEED["map"]
LOCS = SEED["locations"]
LOC_IDS = {l["id"] for l in LOCS}
MAX_DOOR_TO_ROAD = 160


def rect(o):
    return o["x"], o["y"], o["x"] + o["width"], o["y"] + o["height"]


def overlap(a, b):
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    return ax1 < bx2 and bx1 < ax2 and ay1 < by2 and by1 < ay2


def hits_circle(r, cx, cy, radius):
    x1, y1, x2, y2 = r
    nx, ny = min(max(cx, x1), x2), min(max(cy, y1), y2)
    return (nx - cx) ** 2 + (ny - cy) ** 2 < radius ** 2


def test_ids_unique():
    assert len(LOC_IDS) == len(LOCS)


@pytest.mark.parametrize("loc", LOCS, ids=lambda l: l["id"])
def test_inside_map_and_off_roads(loc):
    x1, y1, x2, y2 = rect(loc)
    assert 0 <= x1 and 0 <= y1 and x2 <= MAP["width"] and y2 <= MAP["height"]
    p = MAP["plaza"]
    if loc["type"] == "plaza":
        # the fountain sits on the round plaza at the crossroads: all 4 corners inside the circle
        for cx, cy in [(x1, y1), (x2, y1), (x1, y2), (x2, y2)]:
            assert (cx - p["cx"]) ** 2 + (cy - p["cy"]) ** 2 <= p["r"] ** 2
        return
    for road in MAP["roads"]:
        assert not overlap(rect(loc), rect(road)), f"{loc['id']} is on a road"
    assert not hits_circle(rect(loc), p["cx"], p["cy"], p["r"]), f"{loc['id']} is on the plaza"


def test_no_building_overlaps():
    for a, b in combinations(LOCS, 2):
        assert not overlap(rect(a), rect(b)), f"{a['id']} overlaps {b['id']}"


@pytest.mark.parametrize("loc", [l for l in LOCS if l["type"] != "plaza"], ids=lambda l: l["id"])
def test_door_reaches_road(loc):
    """Door is at the bottom centre; the path goes straight down to the next road."""
    door_x, door_y = loc["x"] + loc["width"] / 2, loc["y"] + loc["height"]
    below = [r["y"] - door_y for r in MAP["roads"]
             if r["width"] > r["height"] and r["y"] >= door_y]
    assert below, f"{loc['id']} has no road below it"
    gap = min(below)
    assert gap <= MAX_DOOR_TO_ROAD, f"{loc['id']} door is {gap}px from a road"
    path = (door_x - 10, door_y, door_x + 10, door_y + gap)
    for other in LOCS:
        if other is not loc:
            assert not overlap(path, rect(other)), f"{loc['id']} path blocked by {other['id']}"


@pytest.mark.parametrize("npc", SEED["npcs"], ids=lambda n: n["id"])
def test_npc_references(npc):
    assert npc["home"] in LOC_IDS
    assert npc["current_location"] in LOC_IDS
    times = [s["time"] for s in npc["schedule"]]
    assert times == sorted(times), "schedule must be in time order"
    for s in npc["schedule"]:
        assert re.fullmatch(r"\d\d:\d\d", s["time"])
        assert s["location"] in LOC_IDS, f"{npc['id']} schedule -> unknown {s['location']}"
        assert s["activity"]
