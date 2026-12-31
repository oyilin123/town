"""Where people walk in a room (interiors/<id>_walk.png) and where staff stand behind a counter
(ROOM_SPOTS in village.js): the floor fixes are floor, a post behind a counter is off the walk grid
(nobody else walks there) and its way in, the counter's open end, is on it."""
import json
import re
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
INTERIORS = ROOT / "app/static/assets/interiors"
FIXES = ROOT / "scripts/walk_fixes.json"
JS = ROOT / "app/static/js/village.js"


def _free(room, fx, fy):
    m = Image.open(INTERIORS / f"{room}_walk.png").convert("L")
    return m.getpixel((min(m.width - 1, int(fx * m.width)), min(m.height - 1, int(fy * m.height)))) > 128


def test_floor_fixes_are_floor():
    fixes = json.loads(FIXES.read_text(encoding="utf-8"))
    rooms = [r for r in fixes if not r.startswith("_")]
    assert rooms
    for room in rooms:
        for x1, y1, x2, y2 in fixes[room]:
            assert 0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1, (room, x1, y1)
            assert _free(room, (x1 + x2) / 2, (y1 + y2) / 2), (room, [x1, y1, x2, y2])


def _counter_rooms():
    js = JS.read_text(encoding="utf-8")
    num = r"(-?[\d.]+)"
    found = {}
    for m in re.finditer(r"(\w+): \{ front: \{ fx: " + num + r", fy: " + num + r" \}, counter: (\[\[.*?\]\]), served: "
                         + num + r",\s*posts: \[(.*?)\](?: \}|,)", js, re.S):
        room, fx, fy, counter, served, posts = m.groups()
        inside = [(float(a), float(b)) for a, b in re.findall(r"\{ fx: " + num + r", fy: " + num + r", in: true \}", posts)]
        found[room] = dict(front=(float(fx), float(fy)), counter=json.loads(counter), served=float(served), inside=inside)
    return found


def test_staff_behind_counters_go_round_the_end():
    rooms = _counter_rooms()
    assert {"cafe", "tavern", "post_office"} <= set(rooms)
    for room, r in rooms.items():
        assert _free(room, *r["front"]), (room, "the way in is not floor")
        assert r["inside"], room
        for fx, fy in r["inside"]:
            assert not _free(room, fx, fy), (room, "a post behind the counter is on the open floor")
            under = [c for c in r["counter"] if c[0] <= fx <= c[1]]
            assert under and all(top < fy for _, _, top in under), (room, "the counter hides them")
            assert fy - min(top for _, _, top in under) < 0.16 * 0.4, (room, "more than their legs hidden")
            assert r["served"] > fy, (room, "customers stand in front of the counter")


def test_staff_seats_are_seats():
    """STAFF_SEAT (village.js) names the chair behind a desk by its box: each must still match one
    seat in seats.json, or visitors would sit at the doctor's desk again after a re-cut."""
    js = JS.read_text(encoding="utf-8")
    body = re.search(r"const STAFF_SEAT = \{(.*?)\};", js, re.S).group(1)
    staff = {room: (float(x), float(y)) for room, x, y in re.findall(r"(\w+): \[([\d.]+), ([\d.]+)\]", body)}
    assert staff
    seats = json.loads((INTERIORS / "seats.json").read_text(encoding="utf-8"))
    for room, (x, y) in staff.items():
        hits = [s for s in seats[room] if abs((s["box"][0] + s["box"][2]) / 2 - x) < 0.03 and abs(s["box"][1] - y) < 0.03]
        assert len(hits) == 1, (room, len(hits))


OPEN = {"festival_ground": [(0.27, 0.62), (0.34, 0.39), (0.73, 0.4), (0.5, 0.36)], "park": [(0.5, 0.06), (0.89, 0.49), (0.3, 0.29)],
        "farm": [(0.21, 0.2), (0.33, 0.2), (0.33, 0.72), (0.76, 0.78)], "pool": [(0.77, 0.27), (0.35, 0.27)],
        "square": [(0.06, 0.498), (0.94, 0.498), (0.5, 0.06)], "cemetery": [(0.5, 0.32), (0.24, 0.55)]}


@pytest.mark.parametrize("room", OPEN)
def test_open_places_join_up_and_you_leave_at_the_far_end_of_the_path(room):
    # you come in at (.5, .8); one step down must not be the way out, and nothing hanging overhead is a wall
    m = Image.open(INTERIORS / f"{room}_walk.png").convert("L")
    w, h = m.size
    ok = lambda x, y: 0 < x < w - 1 and 0 <= y < h and all(m.getpixel((x + d, y)) > 127 for d in (-1, 0, 1))  # noqa: E731
    start = (w // 2, round(0.8 * h))
    assert ok(*start), room
    seen, q = {start}, [start]
    for x, y in q:
        for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if n not in seen and ok(*n):
                seen.add(n)
                q.append(n)
    assert max(y for _, y in seen) / h > 0.93, f"{room}: the path stops short"
    for fx, fy in OPEN[room]:
        near = min(abs(x / w - fx) + abs(y / h - fy) for x, y in seen)
        assert near < 0.03, f"{room}: no way to {fx}, {fy}"


def test_everything_that_stands_in_an_open_place_is_cut_out():
    fronts = json.loads((INTERIORS / "front/fronts.json").read_text(encoding="utf-8"))
    assert set(fronts) == set(OPEN)
    for room, f in fronts.items():
        assert Image.open(INTERIORS / f"front/{room}.webp").size == tuple(f["sheet"])
        assert all(foot >= y for _, y, _, h, _, _, foot, _ in f["pieces"]), room
