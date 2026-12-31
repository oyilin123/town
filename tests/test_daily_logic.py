"""The rules that make a day add up: opening hours, sleep, exhaustion, meals, parties people really
come to, moods that heal, and things you can't do when it makes no sense (app/life.py, app/game.py)."""
import uuid
from dataclasses import replace

import pytest

from app import create_app, game, life, weather
from app.api import DAILY_BOND  # noqa: F401  (the module must import on its own)


class FakeTime:
    def __init__(self, monkeypatch):
        self.t = 1_000_000.0
        from app import api
        monkeypatch.setattr(api.time, "time", lambda: self.t)


@pytest.fixture
def app():
    return create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "t", "MIN_MESSAGE_INTERVAL": 0})


@pytest.fixture
def play(app, monkeypatch):
    clock = FakeTime(monkeypatch)
    c = app.test_client()
    c.post("/register", data={"username": "amy", "display_name": "Amy", "password": "secret1", "confirm": "secret1"})
    c.post("/api/clock", json={"speed": 20})

    class Play:
        client = c
        repo = app.extensions["repo"]

        def until(self, day, hhmm):
            """Let the clock run (in steps, as an open page does) to a day and time."""
            goal = day * 1440 + life._hm(hhmm)
            while True:
                me = c.get("/api/me").get_json()
                now = me["game_day"] * 1440 + life._hm(me["game_time"])
                if now >= goal:
                    return me
                clock.t += min(60, (goal - now) / 20)

        def needs(self, **k):
            u = self.repo.get_user("amy")
            me = c.get("/api/me").get_json()
            u.needs = dict(life.fresh_needs(), **k)
            u.needs_t = me["game_day"] * 1440 + life._hm(me["game_time"])
            self.repo.save_user(u)

        def say(self, text, target=None):
            r = c.post("/api/messages", json={"text": text, "client_msg_id": str(uuid.uuid4()), "target_id": target})
            assert r.status_code == 201, r.get_json()
            return r.get_json()

        def use(self, loc, fn):
            return c.post("/api/player/use", json={"location_id": loc, "function": fn}).get_json()

        def go(self, loc):
            return c.post("/api/player/move", json={"location_id": loc})

        def people(self):
            return {n["id"]: n for n in c.get("/api/people").get_json()["npcs"]}
    return Play()


def world(app, at="13:00", day=0, **k):
    r = app.extensions["repo"]
    npcs, locs = {n.id: n for n in r.list_npcs()}, {l.id: l for l in r.list_locations()}
    base = dict(locations=locs, npcs=npcs, game_time=at, player_location="player_home",
                days=life.simulate_day(npcs, locs, day, life._hm(at)))
    return game.World(**{**base, **k})


def use(w, loc, fn):
    return game.resolve(game.validate_action({"type": "use", "params": {"location_id": loc, "function": fn}}, w), w)


# ---------------------------------------------------------------- opening hours
def test_every_hour_is_a_real_time_and_the_tavern_is_open_past_midnight(app):
    for a, b in list(life.HOURS.values()) + list(life.FN_HOURS.values()):
        assert game.valid_hhmm(a) and game.valid_hhmm(b)
    assert set(life.HOURS) <= set(life.TYPE_FUNCTIONS) and set(life.FN_HOURS) <= set(life.FUNCTIONS)
    tavern = world(app).locations["tavern"]
    assert [life.is_open(tavern, t) for t in ("10:59", "11:00", "23:59", "01:59", "02:00")] == [False, True, True, True, False]


def test_a_shop_is_closed_at_night(play):
    play.until(1, "23:00")
    r = play.go("bakery")
    assert r.status_code == 409 and r.get_json()["error"]["code"] == "closed" and "06:00" in r.get_json()["error"]["message"]
    play.needs()
    d = play.use("cinema", "movie")
    assert d["changes"]["player"]["busy"], "the last film is on until midnight"
    play.until(2, "03:00")
    d = play.use("library", "read")
    assert d["changes"]["player"]["busy"] is None and "closed" in d["log"][0]["text"]


def test_hungry_at_night_finds_a_place_that_is_open(app):
    w = world(app, "23:00", player_location="bakery")
    a = game.rule_brain("I'm hungry", w)
    assert life.is_open(w.locations[a["params"]["location_id"]], "23:00")


def test_nobody_walks_in_on_people_asleep(app):
    assert "asleep" in game.door_shut(world(app, "23:30"), "alice_home")
    assert game.door_shut(world(app, "21:30"), "alice_home") is None         # she is in and up
    assert "nobody is home" in game.door_shut(world(app, "22:30"), "bob_home")   # still at the tavern


def test_townspeople_are_never_sent_to_eat_where_it_is_closed(app):
    r = app.extensions["repo"]
    npcs, locs = {n.id: n for n in r.list_npcs()}, {l.id: l for l in r.list_locations()}
    for day in range(6):
        for minute in range(0, 1440, 30):
            for d in life.simulate_day(npcs, locs, day, minute).values():
                if d.errand == "eat":
                    assert life.is_open(locs[d.location], life._hhmm(minute)) or minute % 1440 == 0


# ---------------------------------------------------------------- your body
def test_things_you_cannot_do_as_you_are(app):
    n = life.fresh_needs()
    no = lambda loc, fn, at="13:00", **k: use(world(app, at, player_needs=dict(n, **k)), loc, fn)   # noqa: E731
    assert "too full" in no("bakery", "buy_bread", hunger=3).narration
    assert "wide awake" in no("player_home", "sleep", energy=95).narration
    assert "too tired" in no("gym", "workout", energy=10).narration
    assert "too ill" in no("farm", "farm_work", sick=True).narration
    assert "no festival" in no("festival_ground", "fair_stalls").narration
    assert "nobody answers" in no("alice_home", "visit").narration
    assert no("gym", "workout").busy and no("bakery", "buy_bread").busy


def test_a_night_in_bed_does_not_make_you_ill(play):
    """Going to bed tired used to count the hours asleep as hours without sleep: you woke up sick."""
    play.until(1, "22:00")
    play.needs(energy=20.0)
    busy = play.use("player_home", "sleep")["changes"]["player"]["busy"]
    assert busy["minutes"] == 550
    me = play.until(2, "07:20")
    assert not me["needs"]["sick"] and me["needs"]["energy"] >= 98 and me["needs"]["health"] == 100


def test_you_can_get_up_early_and_keep_what_you_slept(play):
    play.needs(energy=20.0)
    play.use("player_home", "sleep")
    play.until(1, "10:00")
    d = play.client.post("/api/player/stop").get_json()
    assert d["busy"] is None and 32 <= d["needs"]["energy"] <= 42
    assert play.go("park").status_code == 200
    assert play.client.post("/api/player/stop").status_code == 400


def test_out_of_energy_you_pass_out_and_come_round(play):
    play.go("park")
    play.needs(energy=8.0)
    me = play.until(1, "10:00")
    assert me["busy"]["function"] == "pass_out" and me["busy"]["location_id"] == "park"
    assert play.client.post("/api/player/stop").status_code == 409
    me = play.until(1, "14:00")
    assert me["busy"] is None and 20 <= me["needs"]["energy"] <= 36
    assert any("pass out" in e["text"] for e in play.client.get("/api/logs").get_json()["entries"])


def test_the_doctor_comes_at_night(play):
    play.until(1, "23:30")
    play.needs(sick=True, health=60.0)
    d = play.use("clinic", "see_doctor")
    assert "night bell" in d["log"][0]["text"] and d["reply"]["speaker_id"] == "eve"
    eve = play.people()["eve"]
    assert eve["location_id"] == "clinic" and eve["anim"] != "sleep"
    me = play.until(2, "00:40")
    assert not me["needs"]["sick"]


# ---------------------------------------------------------------- townspeople
def test_everyone_sleeps_eats_and_nobody_heads_home_at_home(app):
    r = app.extensions["repo"]
    npcs, locs = {n.id: n for n in r.list_npcs()}, {l.id: l for l in r.list_locations()}
    slept, ate = dict.fromkeys(npcs, 0), dict.fromkeys(npcs, 0)
    for minute in range(0, 1440, 10):
        for i, d in life.simulate_day(npcs, locs, 1, minute).items():
            slept[i] += d.anim == "sleep"
            ate[i] += d.anim == "eat" or life._is_meal(d.activity)
            assert not ("heading home" in d.activity.lower() and d.location == npcs[i].home)
    assert min(slept.values()) >= 6 * 6 and min(ate.values()) >= 4, (slept, ate)


def test_someone_asleep_only_mumbles(app):
    w = world(app, "23:30", player_location="alice_home")
    for kind, p in (("talk", {}), ("gift", {"item": "roses"}), ("gesture", {"gesture": "hug"})):
        o = game.resolve(game.validate_action({"type": kind, "target_id": "alice", "params": p}, w), w)
        assert o.asleep and o.npc_changes[0]["mood_delta"] < 0 and o.player_needs is None


def test_the_same_chat_and_a_second_present_wear_off(app):
    w = world(app, player_location="bakery")
    talk = game.validate_action({"type": "talk", "target_id": "alice"}, w)
    fun = lambda w: game.resolve(talk, w).player_needs["fun"] - w.player_needs["fun"]   # noqa: E731
    assert fun(w) > fun(replace(w, talks={"alice": game.CHATS_FRESH})) == 0
    gift = game.validate_action({"type": "gift", "target_id": "alice", "params": {"item": "roses"}}, w)
    assert game.resolve(gift, replace(w, gifted=frozenset({"alice"}))).npc_changes[0]["affinity_delta"] == 0


# ---------------------------------------------------------------- parties
def test_people_who_say_yes_come_to_the_party(play):
    play.go("bakery")
    d = play.say("I'm having a party at the square, will you come, Alice?", "alice")
    assert d["action"]["type"] == "invite_party" and "19:00" in d["log"][1]["text"]
    play.go("square")
    play.until(1, "19:10")
    alice = play.people()["alice"]
    assert alice["location_id"] == "square" and alice["activity"] == "At your party" and alice["with_you"] == "party"
    before = {r.from_id: r.affinity for r in play.repo.list_relationships() if r.to_id == "player:amy"}
    play.until(1, "22:10")
    assert play.people()["alice"]["activity"] == "Sleeping"
    after = {r.from_id: r.affinity for r in play.repo.list_relationships() if r.to_id == "player:amy"}
    assert after["alice"] >= before["alice"]


def test_not_showing_up_at_your_own_party_hurts(play):
    play.go("bakery")
    play.say("I'm having a party at the square, will you come, Alice?", "alice")
    play.go("player_home")
    before = {r.from_id: r.affinity for r in play.repo.list_relationships() if r.to_id == "player:amy"}["alice"]
    play.until(1, "22:10")
    play.people()
    after = {r.from_id: r.affinity for r in play.repo.list_relationships() if r.to_id == "player:amy"}["alice"]
    assert after == before - 5


@pytest.mark.parametrize("now,when", [("08:00", (0, "19:00", "22:00")), ("18:42", (0, "19:20", "22:20")),
                                      ("21:30", (1, "19:00", "22:00")), ("00:30", (0, "19:00", "22:00"))])
def test_when_the_party_is(now, when):
    assert game.party_time(now) == when


# ---------------------------------------------------------------- time heals
def test_an_insulted_person_gets_over_it(play):
    u = play.repo.get_user("amy")
    u.moods = {"carol": -80}
    play.repo.save_user(u)
    play.until(1, "12:00")
    play.client.post("/api/chatter", json={})
    for day in range(2, 6):
        play.needs()                                      # you look after yourself meanwhile
        play.until(day, "09:00")
        play.client.post("/api/chatter", json={})
    assert play.repo.get_user("amy").moods["carol"] > -20


# ---------------------------------------------------------------- rain
def test_an_open_air_festival_waits_for_the_rain_to_stop(app, monkeypatch):
    from app import api, festivals
    with app.test_request_context("/api/people"):
        from flask import g
        g.user = None
        w = world(app, "13:00")
        day = next(d for d in range(1, 60) if (f := festivals.on_day(d, w.locations))
                   and w.locations[f["venue"]].type in life.OPEN_AIR_TYPES)
        f = festivals.on_day(day, w.locations)
        clock = (day - 1) * 1440 + life._hm(f["from"]) + 90
        for wet in (False, True):
            monkeypatch.setattr(weather, "weather_at", lambda d, m, wet=wet: {"outdoor_ok": not wet})
            out = api.add_town_life(world(app, "13:00"), clock)
            assert bool(out.at_festival) != wet and bool(out.festival.get("rained_off")) == wet


def test_people_who_do_something_together_are_in_the_same_place(app):
    """"Reading with Carol" means Carol is there (Eve used to read with her while she was home at dinner)."""
    r = app.extensions["repo"]
    npcs, locs = {n.id: n for n in r.list_npcs()}, {l.id: l for l in r.list_locations()}
    apart = {}
    for minute in range(0, 1440, 10):
        plan = {i: (life.planned_place(e := life._schedule_entry(n, life._hhmm(minute)), minute), e.get("activity", ""))
                for i, n in npcs.items() if not life.sleep_time(n, life._hhmm(minute))}
        for i, (place, act) in plan.items():
            for j, n in npcs.items():
                if j != i and f" {n.name}" in act and plan.get(j, ("",))[0] != place:
                    apart[(i, act)] = apart.get((i, act), 0) + 10
    assert not {k: v for k, v in apart.items() if v > 20}, apart
