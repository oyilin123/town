"""Fading memories, friendships and quarrels, gossip, nightly thoughts and festivals
(app/memory.py, app/social.py, app/festivals.py, /api/chatter)."""
import random
import uuid

import pytest

from app import create_app, festivals, game, memory, social


def make_app(time="10:00"):
    return create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "test",
                       "MIN_MESSAGE_INTERVAL": 0, "FIXED_GAME_TIME": time, "GUEST_MESSAGES": 50})


@pytest.fixture
def app():
    return make_app()


def world_of(app):
    from flask import g
    from app import api
    with app.test_request_context():
        g.user = None
        return api.snapshot()


def login(app):
    c = app.test_client()
    c.post("/register", data={"username": "tester", "display_name": "Tester",
                              "password": "secret1", "confirm": "secret1"})
    return c


# ---------------------------------------------------------------- memories fade
def test_small_things_fade_and_core_memories_stay():
    small = {"d": 1, "t": "08:00", "k": "talk", "x": "hi", "m": 2}
    big = {"d": 1, "t": "08:00", "k": "grudge", "x": "rude", "m": 8}
    start = memory._at(small)
    assert memory.clarity(small, start) == 1.0
    assert memory.clarity(small, start + 3 * 1440) < 0.5           # a few days: fading
    assert memory.clarity(small, start + 30 * 1440) < memory.FORGET  # a month: gone
    assert memory.clarity(big, start + 365 * 1440) == 1.0          # never


def test_forgotten_notes_are_dropped_and_recall_is_by_chance():
    store = memory.add({}, "alice", 1, "08:00", {"kind": "talk", "text": "small talk"})
    store = memory.add(store, "alice", 1, "08:05", {"kind": "grudge", "text": "They were rude to me."})
    later = 40 * 1440
    store = memory.add(store, "alice", 41, "08:00", {"kind": "talk", "text": "hello again"}, clock=later)
    texts = [r["x"] for r in store["alice"]]
    assert "small talk" not in texts and "They were rude to me." in texts
    got, _ = memory.recall(store, "alice", later + 10, seed="x")
    assert any("rude" in g and "never forget" in g for g in got)


def test_recalling_a_memory_keeps_it_alive():
    store = memory.add({}, "bob", 1, "08:00", {"kind": "gift", "item": "pie", "text": "They gave me pie."})
    r = store["bob"][0]
    old = memory.clarity(r, 10 * 1440)
    store = memory.rehearse(store, "bob", [0], 10 * 1440)
    assert memory.clarity(store["bob"][0], 10 * 1440) == 1.0 > old


def test_vague_memories_are_marked():
    store = memory.add({}, "bob", 1, "08:00", {"kind": "gift", "item": "pie", "text": "They gave me pie."})
    seen = set()
    for i in range(40):                                       # by chance: sometimes, vaguely
        got, _ = memory.recall(store, "bob", 1440 * 20, seed=str(i))
        seen.update(got)
    assert any("vaguely" in s for s in seen)


def test_a_bad_day_leaves_a_thought():
    store = {}
    for i in range(2):
        store = memory.add(store, "eve", 3, f"1{i}:00", {"kind": "grudge", "text": "rude"})
    t = memory.reflect(store, "eve", 3, -30, "calm", "Tester")
    assert t["kind"] == "thought" and "stings" in t["text"] and t["importance"] >= memory.CORE
    assert memory.reflect({}, "eve", 3, 0, "calm", "Tester") is None


# ---------------------------------------------------------------- bonds
def test_bonds_start_from_who_they_are_and_change(app):
    w = world_of(app)
    v = social.bond(w, "alice", "bob", {})
    assert -60 <= v <= 60 and v == social.bond(w, "bob", "alice", {})
    assert social.bond(w, "alice", "bob", {social.key("alice", "bob"): 30}) == min(100, v + 30)
    assert social.compat("grumpy", "dramatic") < 0 < social.compat("cheerful", "cheerful")


def test_people_who_cant_stand_each_other_keep_apart(app):
    w = world_of(app)
    a, b = "alice", "bob"
    w.days[b].location = w.days[a].location = "square"
    bonds = {social.key(a, b): -200}
    out = social.avoiding(w, bonds, {}, 600)
    leaver = next(iter(out))
    assert leaver in (a, b) and out[leaver][0] == w.npcs[leaver].home
    assert "Keeping away" in out[leaver][1]
    w.avoid = out
    assert w.npc_location(leaver) == w.npcs[leaver].home


def test_a_bad_bond_ends_in_a_quarrel_and_maybe_storming_off(app):
    w = world_of(app)
    kinds, storms = set(), 0
    for i in range(60):
        plan = social.plan_chat(w, "alice", "bob", {social.key("alice", "bob"): -200}, {}, random.Random(i))
        kinds.add(plan["kind"])
        storms += bool(plan["storm"])
        if plan["kind"] == "quarrel":
            assert plan["bond"] < 0 and all(ln["gesture"] for ln in plan["lines"])
    assert "quarrel" in kinds and "makeup" in kinds and storms


def test_gossip_passes_on_what_happened_with_the_player(app):
    w = world_of(app)
    mems = memory.add({}, "alice", 1, "08:00", {"kind": "gift", "item": "maple syrup", "text": "They gave me maple syrup."})
    w.tempers["alice"] = "dramatic"                       # can't keep a secret
    plans = [social.plan_chat(w, "alice", "bob", {social.key("alice", "bob"): 40}, mems, random.Random(i), "Tester")
             for i in range(10)]
    g = next(p for p in plans if p["kind"] == "gossip")
    assert "Tester gave me maple syrup" in g["lines"][0]["text"]
    assert g["heard"]["text"] == "Alice told me that Tester gave Alice maple syrup." and g["heard"]["tone"] == 1
    assert social.gossip_affinity(w, "bob", "alice", 1, {social.key("alice", "bob"): 40}) > 0
    assert social.gossip_affinity(w, "bob", "alice", -1, {social.key("alice", "bob"): 40}) < 0


def test_chatter_over_the_api(monkeypatch):
    app = make_app("12:30")
    c = login(app)
    monkeypatch.setattr("app.api.CHAT_EVERY", 0)
    at = {n["id"]: n["location_id"] for n in c.get("/api/people").get_json()["npcs"]}   # the player's own town
    place = next(l for l in at.values() if list(at.values()).count(l) >= 2)          # two people work there
    assert c.post("/api/player/move", json={"location_id": place}).status_code == 200    # there is still room for the player at lunch
    two = [n for n, l in at.items() if l == place]
    # one is still on the way over (the page sees them walking): nobody to talk to yet
    assert c.post("/api/chatter", json={"nearby": [], "coming": two[1:]}).get_json()["chat"] is None
    chat = c.post("/api/chatter", json={"nearby": []}).get_json()["chat"]
    assert chat and {chat["a"], chat["b"]} <= set(two)
    assert chat["lines"] and chat["log"][0]["type"] == "npc_chat"
    again = c.post("/api/chatter", json={"nearby": []}).get_json()["chat"]
    assert again is None or {again["a"], again["b"]} != {chat["a"], chat["b"]}   # not the same two again
    # out of the door: the people inside are not with you, and nobody is beside you
    c2 = login(make_app("12:30"))
    c2.post("/api/player/move", json={"location_id": place})
    assert c2.post("/api/chatter", json={"nearby": [], "inside": False}).get_json()["chat"] is None
    # two people beside you on the street do talk
    out = [n for n, l in at.items() if l != place][:2]
    chat = c2.post("/api/chatter", json={"nearby": out, "inside": False}).get_json()["chat"]
    assert chat and {chat["a"], chat["b"]} == set(out)


def test_two_people_talk_only_when_they_are_together(monkeypatch):
    app = make_app("10:00")
    c = login(app)
    monkeypatch.setattr("app.api.CHAT_EVERY", 0)
    w = world_of(app)
    place = w.npc_location("alice")
    c.post("/api/player/move", json={"location_id": place})
    at = {n["id"]: n["location_id"] for n in c.get("/api/people").get_json()["npcs"]}   # the player's own town
    street = next(n for n, l in at.items() if l != place)
    for _ in range(6):                               # someone inside never pairs with someone on the street
        chat = c.post("/api/chatter", json={"nearby": [street]}).get_json()["chat"]
        assert chat is None or street not in (chat["a"], chat["b"])


def test_ties_are_kept_for_the_game(app):
    card = app.test_client().get("/api/people/alice").get_json()
    assert set(card["ties"]) == {"friends", "rivals"}


# ---------------------------------------------------------------- festivals
def test_a_festival_every_few_days(app):
    w = world_of(app)
    days = [d for d in range(1, 80) if festivals.on_day(d, w.locations)]
    assert days[0] == 3
    gaps = [b - a for a, b in zip(days, days[1:])]
    assert all(7 <= g <= 10 for g in gaps) and len(set(gaps)) > 1        # 7 to 10 days apart, not fixed
    assert days == [d for d in range(1, 80) if festivals.on_day(d, w.locations)]   # the same every time
    names = {festivals.on_day(d, w.locations)["name"] for d in days[:4]}
    assert len(names) == 4
    nxt = festivals.next_one(1, w.locations)
    assert nxt["in_days"] == 2 and "in 2 days" in festivals.line(nxt)
    # today's is over: the next one is shown however far off it is
    assert festivals.next_one(3, w.locations, minute=23 * 60)["in_days"] == days[1] - 3
    assert festivals.next_one(3, w.locations, minute=9 * 60)["in_days"] == 0


def test_people_go_to_the_festival():
    app = make_app("19:30")                             # day 1 at 19:30: make day 1 a festival day
    w = world_of(app)
    lantern = next(d for d in range(1, 80) if (festivals.on_day(d, w.locations) or {}).get("id") == "lantern")
    f = dict(festivals.on_day(lantern, w.locations), in_days=0)   # Lantern Night, 18:00-22:00
    going = [n for n in w.npcs if festivals.goes(f, n, "cheerful", 20 * 60)]
    assert len(going) >= len(w.npcs) * 0.6
    w.festival, w.at_festival = f, frozenset(going)
    n = going[0]
    assert w.npc_location(n) == f["venue"] and w.npc_activity(n) == "At the Lantern Night"
    assert not w.is_full(f["venue"])


def test_people_list_has_the_festival(app):
    body = app.test_client().get("/api/people").get_json()
    assert body["festival"]["name"] in {f["name"] for f in festivals.FESTIVALS}
