"""Blackjack at the tavern (app/cards.py, POST /api/cards): the rules, how clever people play, and the coins."""
import json
import random
import time

import pytest

from app import cards, create_app


def H(text):
    return [c + "S" for c in text]


def test_totals_and_aces():
    assert cards.total(H("AK")) == (21, True) and cards.total(H("AA9")) == (21, True)
    assert cards.total(H("A95")) == (15, False) and cards.total(H("KQ2")) == (22, False)
    assert len(cards.shoe(1)) == 104 and cards.shoe(1) == cards.shoe(1) != cards.shoe(2)
    assert all(cards.shoe(5).count(c) == 2 for c in set(cards.shoe(5)))


# the published basic strategy (dealer stands on soft 17, double after split), dealer 2..10, ace
BOOK = {"45": "hddddhhhhh", "46": "ddddddddhh", "T2": "hhssshhhhh", "T3": "ssssshhhhh", "T6": "ssssshhhhh",
        "T7": "ssssssssss", "A7": "sddddsshhh", "A6": "hddddhhhhh", "A8": "ssssssssss", "88": "pppppppppp",
        "TT": "ssssssssss", "AA": "pppppppppp", "55": "ddddddddhh", "99": "pppppsppss"}


@pytest.mark.parametrize("hand", BOOK)
def test_the_best_move_is_the_published_one(hand):
    can = ["hit", "stand", "double"] + (["split"] if hand[0] == hand[1] else [])
    letter = {"hit": "h", "stand": "s", "double": "d", "split": "p"}
    assert "".join(letter[cards.best_move(H(hand), up, can)] for up in [2, 3, 4, 5, 6, 7, 8, 9, 10, 1]) == BOOK[hand]


def test_the_counter_uses_what_is_left_in_the_shoe():
    low = [r + s for r in "23456" for s in "SHDC"]               # the small cards are gone: tens to come
    assert cards.true_count(low) > 5 > 0 > cards.true_count(H("TJQKA"))
    assert cards.best_move(H("T6"), 10, ["hit", "stand"], cards.unseen(low)) == "stand"     # the book says hit
    assert cards.wager(5, "shy", low, 0, random.Random(1)) == 10 and cards.wager(5, "dramatic", [], 0, random.Random(1)) == 2


def test_wits_belong_to_the_person():
    assert cards.wits("eve", "Doctor") >= 4 and cards.wits("eve", "Doctor") == cards.wits("eve", "Doctor")
    seed = json.load(open("data/world_seed.json", encoding="utf-8"))["npcs"]
    assert {cards.wits(n["id"], n["occupation"]) for n in seed} == {1, 2, 3, 4, 5}


def _losses(level, hands=1500):
    net = staked = 0
    for k in range(hands // 100):
        t = cards.new_table("tavern", None, [dict(id=f"x{k}", name="X", wits=level, temper="cheerful")], k)
        rng = random.Random(k)
        for _ in range(100):
            p = cards.Play(t)
            p.deal(0, rng.randrange(10 ** 9))
            while t["phase"] == "play":
                p.move(t["turn"], "stand")
                p.go_on()
            for h in t["hands"]:
                if h["who"] != "you":
                    net, staked = net + h["net"], staked + h["bet"]
    return net / staked


def test_the_clever_do_better_than_those_who_play_by_feeling():
    assert _losses(4) > _losses(1) + .08


def test_every_round_adds_up():
    rng = random.Random(7)
    t = cards.new_table("tavern", "henry", [dict(id=f"n{i}", name=f"N{i}", wits=i + 1, temper=k) for i, k in enumerate(("lazy", "shy", "grumpy", "dramatic"))], 3)
    for _ in range(400):
        p = cards.Play(t)
        p.deal(rng.choice(cards.BETS), rng.randrange(10 ** 9))
        while t["phase"] == "play":
            assert "?" not in t["dealer"] and cards.view(t, 100, {})["dealer"]["cards"][1] is None     # never shown early
            p.move(t["turn"], rng.choice(cards.moves(t, t["hands"][t["turn"]])))
            p.go_on()
        assert t["pos"] <= 104 and all(h["result"] for h in t["hands"])
        for h in t["hands"]:
            n, d = cards.total(h["cards"])[0], cards.total(t["dealer"])[0]
            want = -1 if n > 21 else 1 if d > 21 or n > d else -1 if n < d else 0
            if h["result"] != "blackjack" and not (d == 21 and len(t["dealer"]) == 2):
                assert h["net"] == want * h["bet"]


# ---------------------------------------------------------------- over the API
@pytest.fixture
def table():
    app = create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "t"})
    c = app.test_client()
    c.post("/register", data={"username": "amy", "display_name": "Amy", "password": "secret1", "confirm": "secret1"})
    c.get("/api/me")
    repo = app.extensions["repo"]
    u = repo.get_user("amy")
    u.clock = dict(u.clock, game=1440 + 20 * 60 + 5, real=time.time())
    repo.save_user(u)

    def play(**k):
        return c.post("/api/cards", json=k)
    play.client, play.repo = c, repo
    return play


def _finish(play, r):
    while r["table"]["phase"] == "play":
        r = play(action="stand").get_json()
    return r


def test_you_play_in_the_tavern_with_whoever_is_there(table):
    assert table(action="sit").status_code == 400                 # not in the tavern
    assert table.client.post("/api/player/move", json={"location_id": "tavern"}).status_code == 200
    assert table(action="deal", bet=2).status_code == 200         # sits down by itself
    r = _finish(table, table(action="sit").get_json())
    mates = [s["id"] for s in r["table"]["seats"] if s["id"] != "you"]
    assert mates and "henry" not in mates and r["table"]["dealer_id"] == "henry"
    people = {n["id"]: n for n in table.client.get("/api/people").get_json()["npcs"]}
    assert all(people[m]["location_id"] == "tavern" and people[m]["activity"].startswith("Playing blackjack") for m in mates)


def test_coins_go_down_and_come_back(table):
    table.client.post("/api/player/move", json={"location_id": "tavern"})
    table(action="sit")
    money = table.client.get("/api/me").get_json()["money"]
    for bet in (2, 4, 10, 0) * 4:
        if bet > money:
            assert table(action="deal", bet=bet).status_code == 409
            continue
        r = table(action="deal", bet=bet).get_json()
        assert "seed" not in json.dumps(r) and (r["table"]["phase"] == "bet" or r["table"]["dealer"]["cards"][1] is None)
        r = _finish(table, r)
        net = sum(h["net"] for h in r["table"]["hands"] if h["who"] == "you")
        assert r["money"] == money + net
        money = r["money"]
    for bad in (3, -2, "4", True, None, 1000):
        assert table(action="deal", bet=bad).status_code == 400
    assert table(action="hit").status_code == 409 and table(action="cheat").status_code == 400


def test_asking_someone_changes_nothing(table):
    table.client.post("/api/player/move", json={"location_id": "tavern"})
    r = table(action="deal", bet=0).get_json()
    while r["table"]["phase"] != "play":
        r = table(action="deal", bet=0).get_json()
    who = next(s["id"] for s in r["table"]["seats"] if s["id"] != "you")
    a, b = table(action="ask", npc_id=who).get_json(), table(action="ask", npc_id=who).get_json()
    assert a["events"] == b["events"] and a["events"][0]["text"] and a["table"]["hands"] == r["table"]["hands"]
    assert table(action="ask", npc_id="nobody").status_code == 404


def test_they_remember_the_evening(table):
    table.client.post("/api/player/move", json={"location_id": "tavern"})
    for _ in range(4):
        _finish(table, table(action="deal", bet=0).get_json())
    assert table(action="leave").get_json()["table"] is None
    u = table.repo.get_user("amy")
    assert not u.world["cards"] and not any(v["kind"] == "cards" for v in u.world["company"].values())
    assert max(u.world["card_hands"].values()) >= 3               # (somebody may have got up earlier)
    assert "blackjack" in json.dumps(table.repo.get_user("amy").world)


def test_everybody_in_town_has_card_poses():
    """Six poses each (scripts/make_card_poses.py), the dealer's own six and your two hands."""
    import json
    from pathlib import Path
    from PIL import Image
    root = Path(__file__).resolve().parents[1]
    ids = [n["id"] for n in json.loads((root / "data/world_seed.json").read_text(encoding="utf-8"))["npcs"]
           if not n.get("child")]                          # a child never sits at the card table
    for name in ids + ["henry_deal", "hands"]:
        with Image.open(root / f"app/static/assets/npcs/cards/{name}.webp") as im:
            w, h = im.size
            assert w == 6 * h, name
            alpha = im.convert("RGBA").getchannel("A")
            for i in range(6):
                assert alpha.crop((i * h, 0, (i + 1) * h, h)).getbbox(), (name, i)


def test_the_clock_stands_still_at_the_table(table):
    """From sitting down to getting up; then it runs on as fast as before."""
    table.client.post("/api/player/move", json={"location_id": "tavern"})
    table.client.post("/api/clock", json={"speed": 5})
    first = table(action="sit").get_json()["clock"]
    assert first["game_speed"] == 0
    time.sleep(.5)
    for _ in range(2):                                            # round after round without getting up
        r = _finish(table, table(action="deal", bet=2).get_json())
        assert r["table"]["phase"] == "bet" and r["clock"]["game_time"] == first["game_time"]
    assert table.client.get("/api/people").get_json()["game_time"] == first["game_time"]     # the world outside waits too
    assert table(action="leave").get_json()["clock"]["game_speed"] == 5
    table.client.post("/api/clock", json={"speed": 0})            # paused by you: it stays paused
    table(action="sit")
    assert table(action="leave").get_json()["clock"]["game_speed"] == 0


# ---------------------------------------------------------------- who gets up, who takes the chair
def _mates(n, **k):
    return [dict(dict(id=f"n{i}", name=f"N{i}", wits=3, temper="calm", purse=30, mood=60), **k) for i in range(n)]


def test_no_coins_or_a_bad_mood_and_they_get_up():
    t = cards.new_table("tavern", None, _mates(4), 1)
    rng = random.Random(1)
    assert cards.leaving(t, rng) == []                            # nobody leaves before a hand is played
    for s in t["seats"]:
        s["n"] = 1
    by = {s["id"]: s for s in t["seats"]}
    by["n1"]["spirit"] = by["n2"]["spirit"] = 5
    assert cards.leaving(t, random.Random(1)) == []               # not right after a hand that went well
    by["n1"]["last"] = by["n2"]["last"] = -2
    assert [(s["id"], w) for s, w in cards.leaving(t, rng)] == [("n1", "sour")]          # one at a time
    by["n0"]["purse"] = by["n3"]["purse"] = 1
    assert [(s["id"], w) for s, w in cards.leaving(t, rng)] == [("n0", "broke"), ("n3", "broke")]


def test_a_free_chair_goes_to_the_next_one_or_stays_empty():
    t = cards.new_table("tavern", None, _mates(4), 1)
    assert [s["id"] for s in t["seats"]] == ["n0", "n1", "you", "n2", "n3"]
    m = {x["id"]: x for x in _mates(6)}
    assert cards.set_mates(t, [m["n0"], m["n2"], m["n3"], m["n4"]]) == (["n4"], ["n1"])
    assert [s["id"] for s in t["seats"]] == ["n0", "n4", "you", "n2", "n3"]
    cards.set_mates(t, [m["n0"], m["n3"]])
    assert [s["id"] for s in t["seats"]] == ["n0", "you", "n3"]
    cards.set_mates(t, [])
    assert [s["id"] for s in t["seats"]] == ["you"]
    p = cards.Play(t)
    p.deal(2, 5)                                                  # just you and the dealer
    while t["phase"] == "play":
        p.move(t["turn"], "stand")
        p.go_on()
    assert p.farewells() == [] and t["hands"][0]["result"]


def test_nobody_bets_coins_they_do_not_have():
    rng = random.Random(3)
    for k in range(60):
        t = cards.new_table("tavern", None, _mates(4, temper="dramatic", wits=1, purse=9), k)
        for _ in range(12):
            before = {s["id"]: s.get("purse") for s in t["seats"]}
            p = cards.Play(t)
            p.deal(0, rng.randrange(10 ** 9))
            while t["phase"] == "play":
                p.move(t["turn"], "stand")
                p.go_on()
            for who, had in before.items():
                assert who == "you" or sum(h["bet"] for h in t["hands"] if h["who"] == who) <= had
            gone = {s["id"] for s, _ in p.farewells()}
            cards.set_mates(t, [m for m in _mates(4) if m["id"] in before and m["id"] not in gone])


def test_whoever_got_up_stays_away_and_somebody_else_sits_down(table):
    table.client.post("/api/player/move", json={"location_id": "tavern"})
    r = table(action="sit").get_json()["table"]
    first = [s["id"] for s in r["seats"] if s["id"] != "you"]
    everyone = {n["id"] for n in table.client.get("/api/people").get_json()["npcs"] if n["location_id"] == "tavern"}
    gone, left = set(), len(everyone)
    for _ in range(60):
        u = table.repo.get_user("amy")                            # somebody loses their last coins
        seats = [s for s in u.world["cards"]["seats"] if s["id"] != "you"]
        if not seats:
            break
        seats[0]["purse"], seats[0]["spirit"] = 2, 60
        table.repo.save_user(u)
        r = _finish(table, table(action="deal", bet=0).get_json())
        went = {e["who"]: e["why"] for e in r["events"] if e["t"] == "went"}
        now = {s["id"] for s in r["table"]["seats"]} - {"you"}
        gone |= set(went)
        assert not gone & now and now <= everyone and set(r["table"]["gone"]) == gone
        assert {e["who"] for e in r["events"] if e["t"] == "came"} <= now
        company = {k for k, v in table.repo.get_user("amy").world["company"].items() if v["kind"] == "cards"}
        assert company == now
    assert gone >= set(first) and now == set()                    # all gone in the end: you still play the dealer
    assert _finish(table, table(action="deal", bet=2).get_json())["table"]["hands"][0]["result"]
    table(action="leave")
    r = table(action="sit").get_json()["table"]                   # sitting down again does not bring them back
    assert [s["id"] for s in r["seats"]] == ["you"]
