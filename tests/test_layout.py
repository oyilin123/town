"""Checks that the town layout in data/world_seed.json holds together:
every building is inside the map, off the roads, the creek and the plaza,
not on another building or a reserved lot, has a short door path that no
other building blocks, and can be reached on foot from every other place.
Also checks that every NPC reference (home, location, schedule) is real."""
import json
import math
import re
from itertools import combinations
from pathlib import Path

import pytest

from app import townmap

SEED = json.loads((Path(__file__).resolve().parents[1] / "data" / "world_seed.json")
                  .read_text(encoding="utf-8"))
MAP = SEED["map"]
LOCS = SEED["locations"]
LOC_IDS = {l["id"] for l in LOCS}
NAV = townmap.build_nav(MAP, LOCS)
MAX_DOOR_TO_ROAD = 160


def rect(o, pad=0):
    return o["x"] - pad, o["y"] - pad, o["x"] + o["width"] + pad, o["y"] + o["height"] + pad


def overlap(a, b):
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    return ax1 < bx2 and bx1 < ax2 and ay1 < by2 and by1 < ay2


def dense(points, step=6):
    for a, b in zip(points, points[1:]):
        n = max(1, int(math.dist(a, b) // step))
        for k in range(n):
            yield a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n
    yield points[-1]


def touches(r, points, half_width):
    x1, y1, x2, y2 = r
    for x, y in dense(points):
        nx, ny = min(max(x, x1), x2), min(max(y, y1), y2)
        if math.dist((x, y), (nx, ny)) < half_width:
            return True
    return False


def test_ids_unique():
    assert len(LOC_IDS) == len(LOCS)


@pytest.mark.parametrize("loc", LOCS, ids=lambda l: l["id"])
def test_inside_map_and_off_roads(loc):
    x1, y1, x2, y2 = rect(loc)
    assert 0 <= x1 and 0 <= y1 and x2 <= MAP["width"] and y2 <= MAP["height"]
    p = MAP["plaza"]
    if loc["type"] == "plaza":       # the fountain sits inside the round plaza
        for cx, cy in [(x1, y1), (x2, y1), (x1, y2), (x2, y2)]:
            assert (cx - p["cx"]) ** 2 + (cy - p["cy"]) ** 2 <= p["r"] ** 2
        return
    for road in townmap.road_curves(MAP):
        assert not touches(rect(loc), road["points"], road["width"] / 2), f"{loc['id']} is on {road['id']}"
    for w in townmap.water_curves(MAP):
        assert not touches(rect(loc), w["points"], w["width"] / 2 + 8), f"{loc['id']} is in the creek"
    nx, ny = min(max(p["cx"], x1), x2), min(max(p["cy"], y1), y2)
    assert math.dist((nx, ny), (p["cx"], p["cy"])) >= p["r"], f"{loc['id']} is on the plaza"


def test_no_building_overlaps():
    for a, b in combinations(LOCS, 2):
        assert not overlap(rect(a), rect(b)), f"{a['id']} overlaps {b['id']}"


def test_lots_are_free_and_in_open_districts():
    open_ids = {d["id"] for d in MAP["districts"] if d.get("open", True)}
    for lot in MAP["lots"]:
        assert lot["district"] in open_ids
        assert 0 <= lot["x"] and lot["x"] + lot["width"] <= MAP["width"]
        assert 0 <= lot["y"] and lot["y"] + lot["height"] <= MAP["height"]
        for loc in LOCS:
            assert not overlap(rect(lot), rect(loc)), f"{lot['id']} overlaps {loc['id']}"
        for road in townmap.road_curves(MAP):
            assert not touches(rect(lot), road["points"], road["width"] / 2), f"{lot['id']} is on {road['id']}"


def test_districts():
    ids = {d["id"] for d in MAP["districts"]}
    locked = [d for d in MAP["districts"] if not d.get("open", True)]
    for loc in LOCS:
        assert loc["district"] in ids, f"{loc['id']} has no district"
        for d in locked:   # nothing is built in a locked district yet
            assert not overlap(rect(loc), rect(d)), f"{loc['id']} is in locked {d['id']}"


@pytest.mark.parametrize("path", NAV["footpaths"], ids=lambda p: str(p[0]))
def test_door_path_short_and_clear(path):
    door = path[0]
    assert math.dist(door, path[-1]) <= MAX_DOOR_TO_ROAD, f"door at {door} is far from a road"
    assert sum(math.dist(a, b) for a, b in zip(path, path[1:])) <= 1.3 * MAX_DOOR_TO_ROAD, "bends wander"
    owner = next(l for l in LOCS if townmap.door_point(l) == tuple(door))
    for other in LOCS:
        if other is not owner and other["type"] != "plaza":
            assert not touches(rect(other), path, 6), f"path from {owner['id']} crosses {other['id']}"


def test_every_place_reachable():
    start = NAV["doors"]["player_home"]
    for loc in LOCS:
        assert townmap.shortest_path(NAV, start, NAV["doors"][loc["id"]]), f"cannot walk to {loc['id']}"


@pytest.mark.parametrize("npc", SEED["npcs"], ids=lambda n: n["id"])
def test_npc_references(npc):
    assert npc["home"] in LOC_IDS
    assert npc["current_location"] in LOC_IDS
    times = [s["time"] for s in npc["schedule"]]
    assert times == sorted(times), "schedule must be in time order"
    for s in npc["schedule"]:
        assert re.fullmatch(r"\d\d:\d\d", s["time"])
        assert s["location"] in LOC_IDS, f"{npc['id']} schedule -> unknown {s['location']}"
        for stop in s.get("route", []):     # rounds like the mail delivery
            assert stop in LOC_IDS, f"{npc['id']} route -> unknown {stop}"
        assert s["activity"]


def test_door_paths_start_at_the_drawn_door_and_go_straight_down_when_a_road_is_close():
    import json
    from app import townmap
    seed = json.loads((Path(__file__).resolve().parents[1] / "data" / "world_seed.json").read_text(encoding="utf-8"))
    nav = townmap.build_nav(seed["map"], seed["locations"])
    paths = {tuple(p[0]): p[1] for p in nav["footpaths"]}
    for loc in seed["locations"]:
        d = townmap.door_point(loc)
        assert tuple(d) in paths, loc["id"]
    assert paths[(362, 582)] and townmap.door_point(
        next(l for l in seed["locations"] if l["id"] == "player_home")) == (362, 582)
    cafe = next(l for l in seed["locations"] if l["id"] == "cafe")
    a = townmap.door_point(cafe)
    assert paths[tuple(a)][0] == a[0]                              # straight down to the road


def test_room_floors_stay_below_the_back_wall():
    # a floor grid that reaches the top of the picture lets people walk up the wall (the gym did)
    from PIL import Image
    grids = sorted((Path(__file__).resolve().parents[1] / "app/static/assets/interiors").glob("*_walk.png"))
    assert grids
    for g in grids:
        im = Image.open(g).convert("L")
        outside = g.name.removesuffix("_walk.png") in ("square", "park", "farm", "pool", "festival_ground", "cemetery")
        # (the path out at the top of the square and the park runs on through the wood)
        cols = [x for x in range(im.width) if not (outside and abs(x / im.width - 0.5) < 0.03)]
        top = next(y for y in range(im.height) if any(im.getpixel((x, y)) > 127 for x in cols))
        assert top >= im.height // (9 if outside else 6), f"{g.name}: floor starts at row {top}"


@pytest.mark.parametrize("path", NAV["footpaths"], ids=lambda p: str(p[0]))
def test_door_path_does_not_run_behind_a_building_picture(path):
    # a building's picture is drawn over anyone standing higher up than its depth line (its door, as
    # village.js depthLine): a path that runs up there, behind a house, hides you.
    for x, y in dense(path):
        if math.dist((x, y), path[0]) < 16:
            continue
        for loc in LOCS:
            if loc["type"] == "plaza" or loc.get("indoor") is False:
                continue
            line = min(townmap.door_point(loc)[1] + 1, loc["y"] + loc["height"])
            inside = loc["x"] + 4 < x < loc["x"] + loc["width"] - 4 and loc["y"] < y < line - 2
            assert not inside, f"path from {path[0]} goes behind {loc['id']} at {round(x)},{round(y)}"
