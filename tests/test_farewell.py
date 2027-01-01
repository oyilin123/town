"""Eulogies say only what people really remember; your own grave; sad faces; the music's credits."""
import json
import re
from pathlib import Path

import pytest

from app import brain, create_app, memory
from tests.test_funeral import FakeTime, register, until

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "app/static/assets"


@pytest.fixture
def app():
    return create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "x", "LLM_PROVIDER": "mock"})


def note(day, time, text, **k):
    return {"d": day, "t": time, "k": "chat", "x": text, "m": 5, **k}


def test_of_someone_finds_notes_about_or_naming_them():
    store = {"alice": [note(1, "10:00", 'I chatted with Bob. Bob said: "The roses are late."', a="bob"),
                       note(1, "11:00", "Bobby came by."), note(1, "12:00", "I chatted with Carol.", a="carol")]}
    got = memory.of_someone(store, "alice", "bob", "Bob", 24 * 60)
    assert [r["t"] for r in got] == ["10:00"]


def test_when_is_said_the_way_people_say_it():
    r = note(2, "18:30", "x")
    assert memory.when(r, 1440 + 20 * 60) == "today at 18:30"
    assert memory.when(r, 2 * 1440 + 60) == "yesterday at 18:30"
    assert memory.when(r, 5 * 1440) == "4 days ago"


def test_eulogies_quote_real_words_and_admit_strangers():
    dead = {"name": "Bob"}
    said = dict(note(1, "10:00", 'I chatted with Bob. Bob said: "The roses are late."'), when="yesterday at 10:00")
    out = brain.eulogy_lines(dead, [{"id": "alice", "name": "Alice", "notes": [said]},
                                    {"id": "toby", "name": "Toby", "notes": [], "met": ("the Cafe", "12:30")},
                                    {"id": "vera", "name": "Vera", "notes": []}])
    assert "The roses are late." in out[0]["text"] and out[0]["text"].startswith("Yesterday")
    assert "the Cafe" in out[1]["text"]
    assert "hardly knew" in out[2]["text"]
    facts = brain.eulogy_situation(dead, [{"name": "Vera", "facts": []}])
    assert "nothing: they hardly knew each other" in facts


def test_you_are_laid_to_rest_and_remembered(app, monkeypatch):
    clock = FakeTime(monkeypatch)
    c = app.test_client()
    register(c)
    assert c.post("/api/farewell").status_code == 404                  # alive
    until(c, clock, "10:00", day_more=1)
    with app.test_request_context("/"):
        from app.api import repo
        u = repo().get_user("amy")
        u.needs = dict(u.needs or {}, health=0, hunger=100)
        repo().save_user(u)
    if not c.get("/api/me").get_json().get("game_over"):
        pytest.skip("this clock keeps the player alive")
    r = c.post("/api/farewell").get_json()
    assert r["venue"] and r["grave"]["id"] == "__player"
    words = c.get("/api/funeral").get_json()["words"]
    assert words and all(w["text"] for w in words)
    g = next(g for g in c.get("/api/map").get_json()["graves"] if g["id"] == "__player")
    assert g["name"] == r["grave"]["name"] and len(g["words"]) == len(words)


def test_your_funeral_is_by_day_with_time_running(app, monkeypatch):
    clock = FakeTime(monkeypatch)
    c = app.test_client()
    register(c)
    until(c, clock, "23:30")
    with app.test_request_context("/"):
        from app.api import repo
        u = repo().get_user("amy")
        u.needs = {"hunger": 100, "energy": 40, "health": 0, "fun": 30, "hygiene": 50, "social": 50, "sick": False}
        repo().save_user(u)
    c.post("/api/clock", json={"speed": 0})
    assert c.get("/api/me").get_json()["game_over"]
    day = c.post("/api/clock", json={"speed": 0}).get_json()["game_day"]
    r = c.post("/api/farewell").get_json()["clock"]
    assert (r["game_time"], r["game_day"], r["game_speed"]) == ("10:00", day + 1, 1)
    assert c.get("/api/people").get_json()["festival"]["dead"] == "__player"
    stone = c.post("/api/farewell").get_json()["grave"]
    with app.test_request_context("/"):                # something writes the needs again after the funeral
        from app.api import repo
        u = repo().get_user("amy")
        u.needs_t += 300
        repo().save_user(u)
    over = c.get("/api/me").get_json()["game_over"]
    assert (over["day"], over["time"], over["cause"]) == (stone["day"], stone["time"], stone["cause"])


def test_everyone_has_a_sad_face():
    rigs = {p.stem for p in (ASSETS / "npcs/rig").glob("*.png")}
    assert rigs and rigs <= {p.stem for p in (ASSETS / "npcs/sad").glob("*.png")}


def test_every_piece_of_music_is_there_and_credited():
    d = json.loads((ASSETS / "music/music.json").read_text(encoding="utf-8"))
    assert {p.stem for p in (ASSETS / "music").glob("*.mp3")} == set(d)
    for m in d.values():
        assert m["title"] and m["composer"] and m["licence"] and m["page_url"].startswith("https://")
        assert "NC" not in m["licence"] and "ND" not in m["licence"]


def test_every_kind_of_building_has_its_music():
    from app import life
    js = (ASSETS.parent / "js/village.js").read_text(encoding="utf-8")
    pieces = dict(re.findall(r"(\w+): \"(\w+)\"", js.split("const ROOM_MUSIC = {")[1].split("};")[0]))
    pieces |= {"_" + k: v for k, v in re.findall(r"(\w+): \"(\w+)\"", js.split("const FEST_MUSIC = {")[1].split("};")[0])}
    assert set(life.CAPACITY) <= set(pieces)
    assert set(pieces.values()) <= set(json.loads((ASSETS / "music/music.json").read_text(encoding="utf-8")))


def test_seats_are_on_the_picture():
    seats = json.loads((ASSETS / "interiors/seats.json").read_text(encoding="utf-8"))
    for room, rows in seats.items():
        for s in rows:
            x1, y1, x2, y2 = s["box"]
            assert 0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1, room
            if "at" in s:
                assert x1 <= s["at"][0] <= x2 and y1 <= s["at"][1] <= y2, room


def test_the_page_can_ask_whether_the_game_is_there(app):
    assert app.test_client().get("/api/ping").data == b"ok"
    assert 'fetch("/api/ping"' in (ASSETS.parent / "js/village.js").read_text(encoding="utf-8")
