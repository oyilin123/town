"""The seat standard: every room's seats in interiors/seats.json share one shape, so the village
page can sit anyone on any chair the same way (see seatPlace() in village.js)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEATS = ROOT / "app/static/assets/interiors/seats.json"
MANUAL = ROOT / "scripts/seats_manual.json"
FACES = {"viewer", "away", "left", "right"}


def _boxes_ok(box):
    return (len(box) == 4 and all(0 <= v <= 1 for v in box)
            and box[0] < box[2] and box[1] < box[3])


def test_every_seat_record_has_the_standard_shape():
    seats = json.loads(SEATS.read_text(encoding="utf-8"))
    assert seats, "no rooms have seats"
    for room, recs in seats.items():
        assert (ROOT / f"app/static/assets/interiors/{room}.jpg").exists(), room
        for s in recs:
            assert _boxes_ok(s["box"]), (room, s)
            assert s["face"] in FACES, (room, s)
            assert isinstance(s["table"], bool), (room, s)
            if "back" in s:
                # the backrest drawn over the person's lower back (a stool has none: the page
                # then uses the lower part of the seat's own box)
                assert s["face"] == "away" and _boxes_ok(s["back"]), (room, s)


def test_hand_measured_rooms_win():
    manual = json.loads(MANUAL.read_text(encoding="utf-8"))
    seats = json.loads(SEATS.read_text(encoding="utf-8"))
    for room, recs in manual.items():
        assert seats[room] == recs, room


def _find_seats():
    import importlib.util
    spec = importlib.util.spec_from_file_location("find_seats", ROOT / "scripts/find_seats.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_a_crowded_side_bench_keeps_every_other_seat():
    fs = _find_seats()
    bench = [{"box": [0.04, y, 0.09, y + 0.13], "face": "right", "table": False} for y in (0.47, 0.60, 0.73)]
    kept = fs.roomy(bench)
    assert [s["box"][1] for s in kept] == [0.47, 0.73]          # the two ends: nobody on top of anybody


def test_rows_facing_you_or_away_stay_whole():
    fs = _find_seats()
    for face in ("away", "viewer"):
        rows = [{"box": [0.3, y, 0.36, y + 0.1], "face": face, "table": False} for y in (0.40, 0.50, 0.60)]
        assert len(fs.roomy(rows)) == 3                          # an audience: the row in front hides a little


# ---- measured one by one, 12-30 (each seat looked at close up, empty and taken)

def _seats():
    return json.loads(SEATS.read_text(encoding="utf-8"))


def test_everybody_who_can_stand_has_sitting_pictures():
    from PIL import Image
    npcs = ROOT / "app/static/assets/npcs"
    stands = sorted((npcs / "stand").glob("*.png"))
    assert stands
    for f in stands:
        sit = npcs / "sit" / f.name
        assert sit.exists(), f"{f.name}: run scripts/make_sit_frames.py"
        assert Image.open(sit).size == (384, 144), f.name       # left | right | back | lap
        if (npcs / "rig" / f"{f.stem}.json").exists():           # at a table: left | right without the hand in front
            assert Image.open(npcs / "eat" / f.name).size == (192, 144), f.name


def test_legs_hang_over_the_edge_of_a_bench():
    """A boy at dinner had his shins on top of the plank. Who sits side-on with no table to hide the legs
    has the front edge measured ("edge"), or the very point of the seat ("at")."""
    for room, seats in _seats().items():
        for s in seats:
            if s["face"] in ("left", "right") and not s["table"]:
                assert "edge" in s or "at" in s, (room, s)


def test_a_backrest_reaches_up_to_the_top_of_its_chair():
    """Cut from half-way down, the people sat in front of their own chair backs."""
    seats = _seats()
    for room in ("school", "library", "grace_home", "bob_home", "post_office", "fire_station", "house_v5"):
        for s in seats[room]:
            if s["face"] == "away":
                assert s["back"][1] <= s["box"][1] + 0.02, (room, s)


def test_chairs_seen_from_behind_are_sat_in_from_behind():
    seats = _seats()
    assert seats["alice_home"][1]["face"] == "away" and seats["fishing_hut"][0]["face"] == "away"


def test_nobody_sits_in_the_way_behind_the_bar():
    """Henry steps in and out behind the bar at (0.70, 0.38): a stool there put two people in one place."""
    for s in _seats()["tavern"]:
        x = (s["box"][0] + s["box"][2]) / 2
        assert not (abs(x - 0.70) < 0.03 and s["box"][3] < 0.42), s


def test_benches_out_of_doors_can_be_sat_on():
    seats = _seats()
    for place in ("park", "farm", "pool", "cemetery", "festival_ground"):
        assert seats.get(place), place


def test_everybody_has_a_sleeping_face():
    """On their back, eyes closed (not the back of a head with a backpack on)."""
    from PIL import Image
    npcs = ROOT / "app/static/assets/npcs"
    for f in (npcs / "rig").glob("*.png"):
        assert Image.open(npcs / "sleep" / f.name).size == (96, 144), f"{f.name}: run scripts/make_sleep_faces.py"


def test_people_do_not_stand_on_top_of_each_other():
    """Every way of choosing where to stand looks at who is there already, and measures by how
    tall people are drawn, so nobody ends up right in front of somebody else."""
    js = (ROOT / "app/static/js/village.js").read_text(encoding="utf-8")
    body = lambda name: js.split(f"function {name}(", 1)[1].split("\n  }\n", 1)[0]
    for name in ("randomFloor", "roomSpot", "shelfFloor"):
        assert "crowded(" in body(name), name
    for name in ("chatBuddy", "shopFront"):
        assert "clearFloor(" in body(name), name
    assert "emptiest(" in body("randomFloor") and "emptiest(" in body("clearFloor")   # full: the emptiest place


def test_nobody_stands_in_the_square_flower_beds():
    from PIL import Image
    grid = Image.open(ROOT / "app/static/assets/interiors/square_walk.png").convert("L")
    free = lambda fx, fy: grid.getpixel((int(fx * grid.width), int(fy * grid.height))) > 128
    for fx, fy in [(0.22, 0.79), (0.30, 0.84), (0.70, 0.84), (0.78, 0.79), (0.205, 0.42), (0.795, 0.42)]:
        assert not free(fx, fy), (fx, fy)
    assert free(0.497, 0.845) and free(0.17, 0.50) and free(0.83, 0.50) and free(0.5, 0.19)   # the ways in stay open


def _open_cells(room):
    """The same as openCells() in village.js: the floor your feet fit on that joins up with the door."""
    from PIL import Image
    grid = Image.open(ROOT / f"app/static/assets/interiors/{room}_walk.png").convert("L")
    w, h = grid.size
    foot = .005 if room in ("square", "park", "farm", "pool", "festival_ground", "cemetery") else .012    # (feetFit: the big open places)
    floor = lambda fx, fy: 0 <= fx < 1 and 0 <= fy < 1 and grid.getpixel((int(fx * w), int(fy * h))) > 128
    fits = {(x, y) for y in range(h) for x in range(w)
            if all(floor((x + .5) / w + d, (y + .5) / h) for d in (-foot, 0, foot))}
    door = max(((x, y) for x, y in fits if abs(x + .5 - w / 2) <= 2), key=lambda c: c[1] * 4 - abs(c[0] + .5 - w / 2))
    seen, todo = {door}, [door]
    for x, y in todo:
        for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if n in fits and n not in seen:
                seen.add(n)
                todo.append(n)
    return [((x + .5) / w, (y + .5) / h) for x, y in seen]


def test_you_can_get_up_from_every_seat():
    """Beside every seat there is floor that leads to the door, and the page takes you there when you
    are done or press a key (a seat itself is not floor: the keys alone could never leave it)."""
    far = []
    for room, seats in _seats().items():
        cells = _open_cells(room)
        assert len(cells) > 30, room
        for s in seats:
            x1, y1, x2, y2 = s["box"]
            d = min((max(x1 - x, 0, x - x2) ** 2 + (max(y1 - y, 0, y - y2) * .75) ** 2) ** .5 for x, y in cells)
            if d > .22:                    # (a step or two: the hotel sofas stand deep in a corner)
                far.append((room, s["box"], round(d, 2)))
    assert not far
    js = (ROOT / "app/static/js/village.js").read_text(encoding="utf-8")
    assert js.count("wayOut(you)") >= 3        # done eating, a key pressed, up from the card table


def test_no_animation_name_is_used_twice():
    """A second @keyframes with the same name silently replaces the first one (the card table's
    "breathe" once made everyone in town slide from side to side)."""
    import re
    names = re.findall(r"@keyframes ([\w-]+)", (ROOT / "app/static/css/style.css").read_text(encoding="utf-8"))
    assert sorted(names) == sorted(set(names))
