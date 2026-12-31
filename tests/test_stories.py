"""What people do of their own accord (app/stories.py): a friend comes back to what you told them,
asks you along and does it with you; residents have stories with each other."""
import random

import pytest

from app import bag, brain, create_app, game, life, love, memory, social, stories
from app.models import Relationship
from tests.test_funeral import FakeTime, register

DAY = 1440


@pytest.fixture
def app():
    return create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "test", "LLM_PROVIDER": "mock",
                       "MIN_MESSAGE_INTERVAL": 0, "ADMIN_USERS": {"amy"}})


def said(day, text, **k):
    return {"d": day, "t": "10:00", "k": "talk", "x": f'They said: "{text}"', "m": 6, "me": 1, **k}


def setup(app, monkeypatch, affinity=70, at=3 * DAY + 13 * 60, notes=None, who="alice"):
    """Amy in the third day, standing with a friend."""
    clock = FakeTime(monkeypatch)
    c = app.test_client()
    register(c)
    c.get("/api/people")
    r = app.extensions["repo"]
    u = r.get_user("amy")
    u.clock = dict(u.clock or {}, game=at, real=clock.t)
    u.needs, u.needs_t, u.busy = life.fresh_needs(), at, {}
    u.world = dict(u.world or {}, social={"day": at // DAY}, love={})
    u.moods = {who: 80}
    r.save_user(u)
    r.save_relationship(Relationship(who, "player:amy", affinity))
    if notes:
        monkeypatch.setattr(memory, "clarity", lambda row, now: 1.0)
    return c, clock, r


def world_of(app, day=3, minute=780):
    with app.test_request_context("/"):
        from app import api
        app.preprocess_request()
        w = api.snapshot()
    return w


@pytest.mark.parametrize("text,yes", [
    ("I miss the sea, I grew up next to it", True), ("My grandmother taught me to bake", True), ("我从小就想当作家", True), ("我最近有点想家", True),
    ("Hello Alice!", False), ("I love you", False), ("我喜欢你", False), ("Where is the bakery?", False)])
def test_what_counts_as_telling_about_yourself(text, yes):
    assert stories.about_me(text) is yes


def test_ids_in_the_tables_exist():
    for fn in stories.TOGETHER:
        assert fn in life.FUNCTIONS and fn in stories.ASK and fn in life.DID
    for _, fns, item in stories.THEMES:
        assert set(fns) <= set(stories.TOGETHER) and (item is None or item in bag.ITEMS)


def test_told_in_a_chat_it_is_marked(app, monkeypatch):
    c, clock, r = setup(app, monkeypatch)
    c.post("/api/messages", json={"text": "I miss the sea where I grew up", "target_id": "alice", "nearby": ["alice"], "client_msg_id": "m1"})
    row = r.get_user("amy").world["memories"]["alice"][-1]
    assert row["me"] == 1 and row["m"] == 6


def test_notes_about_you_are_kept_longer():
    row = memory.add({}, "alice", 1, "10:00", {"kind": "talk", "text": 'They said: "I miss the sea"', "me": 1, "importance": 6})["alice"][0]
    assert row["me"] == 1 and row["m"] == 6


def test_only_friends_take_the_initiative(app):
    w = world_of(app)
    store, now = {"alice": [said(2, "I miss the sea")]}, 3 * DAY + 780
    w.game_time = "13:00"
    w.npcs["alice"].mood = 80
    rng = random.Random(1)
    w.affinity = {"alice": 10}
    assert stories.approach(w, "alice", store, {}, now, True, rng) is None
    w.affinity = {"alice": 25}
    m = stories.approach(w, "alice", store, {}, now, True, rng)
    assert m["kind"] == "recall" and m["quote"] == "I miss the sea" and m["item"] is None
    state = stories.spent({}, "alice", m, now)
    assert stories.approach(w, "alice", store, state, now + 60, True, rng) is None             # once a day
    assert stories.approach(w, "alice", store, state, now + 5 * DAY, True, rng) is None        # and never the same words twice
    assert stories.told({"alice": [said(4, "I miss the sea")]}, "alice", now, []) is None      # not on the same day


def test_secret_love_is_not_told_to_the_one_loved(app):
    w = world_of(app)
    a, b = sorted(w.npcs)[:2]
    w.stories = [{"kind": "love", "a": a, "b": b, "c": None, "secret": True, "facts": [{"d": 3, "x": "a secret"}]}]
    assert stories.lines(w, [a], 3) and not stories.lines(w, [b], 3) and not stories.lines(w, [a, b], 3)


def test_the_towns_own_stories(app):
    w = world_of(app)
    st, kinds, busiest = {}, set(), 0
    rng = random.Random(4)
    remembered = 0
    for d in range(2, 90):
        w.bonds = st.get("bonds", {})
        got = stories.live(w, st, d, rng)
        remembered += len(got)
        for n, about, text, imp in got:
            assert n in w.npcs and about in w.npcs and n != about and 1 <= imp <= 10 and len(text) < 200
        kinds |= {s["kind"] for s in st["stories"]}
        busiest = max(busiest, len(stories.active(st)))
        for x in (n for c in st["couples"] for n in c[:2]):
            assert sum(x in c[:2] for c in st["couples"]) == 1
    assert kinds >= {"feud", "friends", "lessons", "love"} and busiest <= stories.MAX_ACTIVE
    assert 20 < remembered < 88 * 4                                                             # now and then, not all the time
    for a, b, _ in st["couples"]:
        assert love.adult(w.npcs[a]) and love.adult(w.npcs[b])


def test_they_really_meet(app):
    w = world_of(app)
    w.game_time = "18:30"
    a, b = [n for n in sorted(w.npcs) if w.npc_anim(n) != "sleep" and n not in w.company][:2]
    tavern = next(l.id for l in w.locations.values() if l.type == "tavern")
    st = {"stories": [{"a": a, "b": b, "meet": {"day": 3, "from": "18:00", "to": "19:30", "place": tavern,
                                                "who": {a: "Having dinner with B", b: "Having dinner with A"}}}]}
    w.meets = stories.meets(w, st, 3)
    assert w.npc_location(a) == w.npc_location(b) == tavern
    assert w.npc_activity(a) == "Having dinner with B" and w.npc_anim(a) == "eat"
    w.meets = {}
    assert stories.meets(w, st, 4) == {}


def test_someone_in_a_couple_says_no_to_you(app):
    w = world_of(app)
    w.affinity, w.love = {"alice": 95}, {"alice": {"romance": 90}}
    w.couples = [["alice", "bob", 2]]
    assert love.says_yes(w, "alice", "date") == (False, "they are with Bob")


def invited(c, r, monkeypatch, moment=None):
    """Alice is with you and has something on her mind."""
    m = moment or {"kind": "invite", "place": "library", "fn": "read"}
    monkeypatch.setattr(stories, "approach", lambda *a, **k: dict(m))
    gr = c.post("/api/greet", json={"nearby": ["alice"]}).get_json()["greeting"]
    assert gr, "somebody should have said hello"
    return gr


def test_go_along_and_do_it_together(app, monkeypatch):
    c, clock, r = setup(app, monkeypatch)
    gr = invited(c, r, monkeypatch)
    assert gr["invite"]["npc_id"] == gr["speaker_id"] == "alice" and "Library" in gr["text"]
    assert c.get("/api/people").get_json()["invite"]["location_id"] == "library"
    assert c.post("/api/invite", json={"answer": "start"}).status_code == 400                   # not there yet
    money = c.get("/api/me").get_json().get("money")
    d = c.post("/api/invite", json={"answer": "yes"}).get_json()
    assert d["company"] == {"npc_id": "alice", "kind": "lead", "place": "library"} and d["changes"]["player"]["location_id"] == "library"
    assert d["invite"]["going"]
    d = c.post("/api/invite", json={"answer": "start"}).get_json()
    assert d["changes"]["player"]["busy"]["function"] == "read" and d["changes"]["player"]["busy"]["with"] == "alice" and d["invite"] is None
    alice = next(n for n in c.get("/api/people").get_json()["npcs"] if n["id"] == "alice")
    assert alice["location_id"] == "library" and alice["activity"] == stories.TOGETHER["read"] and alice["with_you"] == "with"
    clock.t += 200
    c.post("/api/clock", json={"speed": 20})
    for _ in range(6):
        clock.t += 20
        me = c.get("/api/me").get_json()
    assert not me["busy"] and me.get("money") == money                                         # their treat
    assert any("with Alice" in e["text"] for e in c.get("/api/logs?limit=20").get_json()["entries"])
    assert any("We spent time together" in n["x"] for n in r.get_user("amy").world["memories"]["alice"])
    assert all(n["with_you"] is None for n in c.get("/api/people").get_json()["npcs"])


def test_you_can_talk_over_dinner_but_not_walk_off(app, monkeypatch):
    c, clock, r = setup(app, monkeypatch)
    invited(c, r, monkeypatch)
    c.post("/api/invite", json={"answer": "yes"})
    c.post("/api/invite", json={"answer": "start"})
    d = c.post("/api/messages", json={"text": "What are you reading?", "client_msg_id": "t1"})
    assert d.status_code == 201 and d.get_json()["reply"]["speaker_id"] == "alice"
    assert d.get_json()["changes"]["player"]["busy"]["with"] == "alice"                         # still at it
    assert c.post("/api/messages", json={"text": "go to the park", "client_msg_id": "t2"}).status_code == 409
    assert c.post("/api/messages", json={"text": "Hello Bob", "target_id": "bob", "client_msg_id": "t3"}).status_code == 409


def test_say_no_or_go_elsewhere_and_nobody_minds(app, monkeypatch):
    c, clock, r = setup(app, monkeypatch)
    invited(c, r, monkeypatch)
    before = r.get_user("amy").moods.get("alice")
    assert c.post("/api/invite", json={"answer": "no"}).get_json()["invite"] is None
    assert c.post("/api/invite", json={"answer": "yes"}).status_code == 404
    assert r.get_user("amy").moods.get("alice") == before


def test_yes_in_your_own_words(app, monkeypatch):
    c, clock, r = setup(app, monkeypatch)
    invited(c, r, monkeypatch)
    d = c.post("/api/messages", json={"text": "Sure, let's go!", "target_id": "alice", "nearby": ["alice"], "client_msg_id": "m1"}).get_json()
    assert d["invite_accepted"] is True and d["action"]["type"] == "talk"
    assert c.post("/api/invite", json={"answer": "yes"}).status_code == 200
    c.post("/api/player/move", json={"location_id": "park"})                                    # changed your mind
    assert c.get("/api/people").get_json()["invite"] is None


def test_a_small_present_goes_into_the_bag(app, monkeypatch):
    c, clock, r = setup(app, monkeypatch)
    gr = invited(c, r, monkeypatch, {"kind": "recall", "quote": "I love books", "when": "yesterday", "key": "k", "item": "mystery_novel"})
    assert "I love books" in gr["text"] and gr["got"][0]["id"] == "mystery_novel"


def test_the_model_is_told_what_the_line_is_about(app):
    w = world_of(app)
    text = brain.greet_situation(w, "alice", {}, {"kind": "recall", "quote": "我想念大海", "when": "2 days ago"})
    assert "我想念大海" in text and "Chinese" in text
    text = brain.greet_situation(w, "alice", {}, {"kind": "invite", "place": "cinema", "name": "the Cinema", "fn": "movie"})
    assert "INVITATION" in text and "watch a movie" in text


def test_the_page_has_the_card():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "app"
    assert 'id="invite-yes"' in (root / "templates/village.html").read_text(encoding="utf-8")
    assert "/api/invite" in (root / "static/js/village.js").read_text(encoding="utf-8")
