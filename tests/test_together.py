"""What the townspeople remember of a day they spent together (app/together.py)."""
import pytest

from app import create_app, family, festivals, life, together


@pytest.fixture(scope="module")
def town():
    r = create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "t"}).extensions["repo"]
    return {n.id: n for n in r.list_npcs()}, {l.id: l for l in r.list_locations()}


def of(town, days, temper=None):
    npcs, locs = town
    return [(d, *m) for d in days for m in together.memories(npcs, locs, d, temper=temper)]


def test_families_races_and_playing_children_are_remembered_from_both_sides(town):
    npcs, _ = town
    seen = of(town, range(3, 24))
    assert any("picked Finn up from school" in t for *_, t, _, _ in seen)
    assert any("came to fetch me from school" in t for *_, t, _, _ in seen)
    assert any("I had dinner at home with" in t for *_, t, _, _ in seen)
    assert any("played together" in t for *_, t, _, _ in seen)
    assert any("I won!" in t for *_, t, _, _ in seen) and any("too good for me" in t for *_, t, _, _ in seen)
    for _, who, about, at, text, imp, warmer in seen:
        assert who != about and about in npcs and npcs[about].name in text and 2 <= imp <= 5 and len(at) == 5
        if "played together" in text:
            assert family.child(npcs[who]) and family.child(npcs[about])


def test_a_festival_is_remembered_with_somebody(town):
    npcs, locs = town
    day = next(d for d in range(3, 60) if (festivals.on_day(d, locs) or {}).get("id") == "music")
    got = [m for m in of(town, [day], temper=lambda i: "cheerful") if "Music Night" in m[4]]
    assert len(got) > 10
    pairs = {(m[1], m[2]) for m in got}
    assert pairs == {(b, a) for a, b in pairs}


def test_nobody_keeps_more_than_two_a_day_and_the_same_day_gives_the_same(town):
    a, b = of(town, range(3, 8), lambda i: "calm"), of(town, range(3, 8), lambda i: "calm")
    assert a == b
    count = {}
    for m in a:
        count[m[0], m[1]] = count.get((m[0], m[1]), 0) + 1
    assert max(count.values()) <= together.PER_DAY


def test_the_game_keeps_them_and_people_grow_closer(monkeypatch):
    from app import api
    clock = [1e6]
    monkeypatch.setattr(api.time, "time", lambda: clock[0])
    app = create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "t", "MIN_MESSAGE_INTERVAL": 0})
    c = app.test_client()
    c.post("/register", data={"username": "amy", "display_name": "Amy", "password": "secret1", "confirm": "secret1"})
    c.post("/api/clock", json={"speed": 20})
    repo = app.extensions["repo"]
    for _ in range(4):                                  # (somebody looks after her: a day without food is a long day)
        for _ in range(12):
            clock[0] += 6
            now = c.get("/api/me").get_json()
        u = repo.get_user("amy")
        u.needs, u.needs_t = life.fresh_needs(), now["game_day"] * 1440 + life._hm(now["game_time"])
        repo.save_user(u)
        c.post("/api/chatter", json={})
    w = repo.get_user("amy").world
    texts = [r["x"] for notes in w["memories"].values() for r in notes]
    assert any("Market Day" in t for t in texts)
    assert any(v >= 3 for v in w["social"]["bonds"].values())
