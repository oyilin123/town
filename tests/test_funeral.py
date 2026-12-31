"""Death and funerals: health is carried from day to day, a very bad mood wears it down, whoever's
health runs out dies; the dead are laid to rest in the cemetery (the town lays one out if it has
none) and the next day the whole town goes to the funeral, where the closest speak about them."""
import time

import pytest

from app import create_app, festivals, game
from app.models import Location


class FakeTime:
    def __init__(self, monkeypatch, t=1_000_000.0):
        self.t = t
        monkeypatch.setattr(time, "time", lambda: self.t)


@pytest.fixture
def app():
    return create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "test",
                       "MIN_MESSAGE_INTERVAL": 0, "ADMIN_USERS": {"amy"}})


def register(c, name="amy"):
    c.post("/register", data={"username": name, "display_name": name.title(), "password": "secret1", "confirm": "secret1"})


def until(c, clock, hhmm, day_more=0):
    """Run the clock (20x, in short steps so it counts as play) to hh:mm, day_more days on."""
    c.post("/api/clock", json={"speed": 20})
    me = c.get("/api/me").get_json()
    target = (me["game_day"] + day_more) * 1440 + int(hhmm[:2]) * 60 + int(hhmm[3:])
    now = me["game_day"] * 1440 + int(me["game_time"][:2]) * 60 + int(me["game_time"][3:])
    while now < target:
        step = min(30 * 20, target - now)
        clock.t += step / 20
        now += step
        c.get("/api/people")                        # the page keeps looking at the town
    return c.get("/api/me").get_json()


def test_someone_dies_and_the_town_holds_a_funeral(app, monkeypatch):
    clock = FakeTime(monkeypatch)
    c = app.test_client()
    register(c)
    d = c.post("/api/god", json={"text": "让 Bob 死掉"}).get_json()
    text = " ".join(e["text"] for e in d["log"])
    assert "Bob has died" in text and "cemetery" in text and "Tomorrow" in text
    m = c.get("/api/map").get_json()
    cem = [l for l in m["locations"] if l["type"] == "cemetery"]
    assert len(cem) == 1 and cem[0]["interior_url"]                    # laid out for him, with its scene
    assert [g["name"] for g in m["graves"]] == ["Bob"]
    f = c.get("/api/people").get_json()["festival"]
    assert f["id"] == "funeral" and f["in_days"] == 1 and f["dead_name"] == "Bob"
    assert c.get("/api/funeral").status_code == 404                     # not yet
    until(c, clock, "11:00", day_more=1)
    p = c.get("/api/people").get_json()
    assert p["festival"]["on"] and p["festival"]["venue"] == cem[0]["id"]
    there = [n for n in p["npcs"] if n["location_id"] == cem[0]["id"]]
    assert len(there) >= len(p["npcs"]) - 3                             # nearly everyone (not the sick)
    words = c.get("/api/funeral").get_json()
    assert words["name"] == "Bob" and 2 <= len(words["words"]) <= 4
    assert all("Bob" in w["text"] for w in words["words"])
    assert c.get("/api/funeral").get_json() == words                    # written once, kept
    until(c, clock, "18:00")
    f = c.get("/api/people").get_json()["festival"]
    assert not f or f["id"] != "funeral"                                # over


def test_coming_back_to_life_cancels_the_funeral(app, monkeypatch):
    FakeTime(monkeypatch)
    c = app.test_client()
    register(c)
    c.post("/api/god", json={"text": "Bob dies"})
    c.post("/api/god", json={"text": "复活 Bob"})
    f = c.get("/api/people").get_json()["festival"]
    assert not f or f["id"] != "funeral"


def test_a_miserable_townsperson_wastes_away(app, monkeypatch):
    """Nobody dies of an ordinary life; someone furious for days on end does."""
    clock = FakeTime(monkeypatch)
    c = app.test_client()
    register(c)
    until(c, clock, "08:00", day_more=3)
    assert "bob" in {n["id"] for n in c.get("/api/people").get_json()["npcs"]}
    with app.test_request_context("/"):
        from app.api import repo
        u = repo().get_user("amy")
        u.moods = dict(u.moods or {}, bob=-100)
        repo().save_user(u)
    for _ in range(7):                              # about a week of misery
        until(c, clock, "08:00", day_more=1)
    p = c.get("/api/people").get_json()
    assert "bob" not in {n["id"] for n in p["npcs"]}
    assert [g["name"] for g in c.get("/api/map").get_json()["graves"]] == ["Bob"]
    logs = c.get("/api/logs?limit=50").get_json()
    assert any("health gave out" in (e.get("text") or "") for e in logs["entries"])


def test_the_funeral_comes_before_a_festival():
    locs = {"chapel": Location(id="chapel", name="Chapel", description="", image_url="", x=0, y=0, type="chapel")}
    f = festivals.funeral({"id": "bob", "name": "Bob", "day0": 4}, 5, locs)
    assert f["venue"] == "chapel" and f["in_days"] == 0 and festivals.goes(f, "x", "grumpy", 12 * 60)
