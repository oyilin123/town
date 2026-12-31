"""The life-sim side: backpack and money, washing and company, a character who looks after
themselves, being shown around, locked doors, birthdays, love and marriage."""
from dataclasses import replace

import pytest

from app import autopilot, bag, brain, festivals, game, life, love
from tests.test_daily_logic import app, play  # noqa: F401  (fixtures)


def me(play):
    return play.client.get("/api/me").get_json()


def has(play):
    return {i["id"]: i["count"] for i in me(play)["bag"]}


def setw(play, **k):
    u = play.repo.get_user("amy")
    u.world = dict(u.world or {}, **k)
    play.repo.save_user(u)


def affinity(play, npc, v, mood=60):
    from app.models import Relationship
    play.repo.save_relationship(Relationship(npc, "player:amy", v))
    u = play.repo.get_user("amy")
    u.moods = dict(u.moods, **{npc: mood})
    play.repo.save_user(u)


def meet(play, npc):
    """Go to where they are."""
    loc = play.people()[npc]["location_id"]
    play.go(loc)
    return loc


def idle(play, minutes=600):
    return play.client.get(f"/api/people?idle={minutes}").get_json()


# ---------------------------------------------------------------- backpack and money
def test_shopping_eating_and_running_out_of_money(play):
    r = play.client.post("/api/player/buy", json={"location_id": "bakery", "item": "cake"}).get_json()
    assert r["did"] and r["got"][0]["id"] == "cake" and me(play)["money"] == 51 and has(play)["cake"] == 1
    play.needs(hunger=60)
    r = play.client.post("/api/player/item", json={"item": "cake"}).get_json()
    assert r["changes"]["player"]["busy"]["label"] == "Eating cake" and "cake" not in has(play)
    play.until(1, "09:00")
    assert me(play)["needs"]["hunger"] < 45
    setw(play, money=3)
    r = play.client.post("/api/player/buy", json={"location_id": "bakery", "item": "cake"}).get_json()
    assert not r["did"] and "can't afford" in r["log"][0]["text"] and me(play)["money"] == 3
    assert "can't afford" in play.use("cafe", "cafe_meal")["log"][0]["text"]
    assert play.use("player_home", "cook")["did"]                 # but nobody starves at their own stove
    assert me(play)["money"] == 0


def test_work_pays_and_leaving_early_pays_a_part(play):
    play.use("cafe", "shift")
    until = me(play)["busy"]["until"]
    play.until(1, until)
    assert me(play)["money"] == 60 + 36
    play.use("cafe", "shift")
    b = me(play)["busy"]
    play.until(1, game.fmt_hhmm(life._hm(b["until"]) - 90))
    play.client.post("/api/player/stop")
    assert 60 + 36 + 15 <= me(play)["money"] <= 60 + 36 + 20


def test_you_can_only_give_what_you_have(play):
    meet(play, "alice")
    d = play.say("give Alice roses", "alice")
    assert d["reply"] is None and "have no roses" in d["log"][1]["text"] and "Flower" in d["log"][1]["text"]
    d = play.say("give Alice the maple syrup", "alice")
    assert d["reply"] and "maple_syrup" not in has(play)
    assert play.say("送给Alice一块面包", "alice")["action"]["type"] == "gift" and "bread" not in has(play)
    assert play.say("I give Alice a drawing", "alice")["reply"]   # made by hand


def test_the_backpack_is_not_bottomless():
    b, left = bag.change({"bread": 19}, {"cake": 3})
    assert b == {"bread": 19, "cake": 1} and left == {"cake": 2}
    assert bag.change({"bread": 1}, {"bread": -1}) == ({}, {})
    assert bag.find("一束玫瑰") == "roses" and bag.find("tease") is None and bag.find("some hot tea") == "tea"


def test_food_from_a_townsperson_can_be_eaten_later(play):
    affinity(play, "alice", 40)
    meet(play, "alice")
    play.needs(hunger=50)
    d = play.say("Alice 给我点面包吃", "alice")
    assert d["action"]["type"] == "ask_food" and has(play)["bread"] == 2, d["log"]
    d = play.say("吃面包")
    assert d["action"]["type"] == "use_item" and d["changes"]["player"]["busy"]["function"] == "eat_item"


# ---------------------------------------------------------------- hygiene and company
def test_washing_and_company_matter(play, app):  # noqa: F811
    play.needs(hygiene=10, social=10)
    meet(play, "alice")
    d = play.say("Hi Alice, how are you?", "alice")
    assert "wash" in d["log"][1]["text"] and d["changes"]["npcs"][0]["affinity_delta"] == 0
    assert d["changes"]["player"]["needs"]["social"] > 10
    play.use("player_home", "shower")
    play.until(1, "09:30")
    assert me(play)["needs"]["hygiene"] > 85
    lonely, fine = (life.decay_player(dict(life.fresh_needs(), social=s), 600)["fun"] for s in (0, 100))
    assert lonely < fine - 5


def test_an_old_save_without_the_new_needs_still_works():
    old = {"hunger": 20.0, "energy": 85.0, "health": 100.0, "fun": 70.0, "sick": False}
    n = life.decay_player(old, 60)
    assert 0 < n["hygiene"] <= 100 and 0 < n["social"] <= 100
    assert life.apply_effects(old, life.FUNCTIONS["shower"])["hygiene"] == 100


def test_townspeople_wash_and_are_not_filthy(app):  # noqa: F811
    r = app.extensions["repo"]
    npcs, locs = {n.id: n for n in r.list_npcs()}, {l.id: l for l in r.list_locations()}
    for day in range(1, 4):
        for h in (9, 14, 21):
            for i, d in life.simulate_day(npcs, locs, day, h * 60).items():
                assert d.needs["hygiene"] > 15, (i, day, h)


# ---------------------------------------------------------------- the character's own initiative
def test_left_alone_they_look_after_themselves_for_a_week(play):
    """Nobody touches the keys for seven days: they eat, sleep, wash, earn and stay well."""
    did, low = set(), 100
    for step in range(7 * 24):
        play.until(1 + (8 + step) // 24, f"{(8 + step) % 24:02d}:59")
        p = idle(play, 60 * step + 59)["player"]
        assert not p["game_over"], step
        if p["busy"]:
            did.add(p["busy"]["function"])
        low = min(low, p["needs"]["health"])
        assert p["needs"]["hunger"] < 90 and p["needs"]["energy"] > 5 and p["needs"]["hygiene"] > 10, (step, p["needs"])
    assert low > 60 and "sleep" in did and "pass_out" not in did
    lines = [e["text"] for e in play.repo.list_logs("amy", 200) if e["text"].startswith("On your own")]
    logs = " ".join(lines)
    assert "took a bath" in logs and "coins" in logs and "hunger -" in logs, logs[:500]
    assert len(lines) <= 7 * 8                       # a quiet life: a handful of things a day, not a rush
    out = sum(any(w in x for w in ("fountain", "Museum", "Library", "Park", "Cinema", "Music Hall", "shift", "Salon", "fields")) for x in lines)
    assert out <= 7 * autopilot.OUTINGS_A_DAY


def test_the_bread_in_the_bag_is_eaten_first_and_any_input_takes_over(play):
    play.needs(hunger=75)
    p = idle(play, 70)["player"]
    assert p["busy"]["function"] == "eat_item" and p["busy"]["auto"] and "bread" not in has(play)
    assert play.go("library").status_code == 200                       # you walk: no "you are busy"
    assert me(play)["busy"] is None


def test_they_do_nothing_while_you_play_or_when_it_is_switched_off(play):
    play.needs(hunger=75)
    assert idle(play, 5)["player"]["busy"] is None
    play.client.post("/api/player/auto", json={"on": False})
    assert idle(play, 900)["player"]["busy"] is None and me(play)["auto"] is False
    play.client.post("/api/player/auto", json={"on": True})
    assert idle(play, 900)["player"]["busy"]


def test_what_presses_most(app):  # noqa: F811
    L = {l.id: l for l in app.extensions["repo"].list_locations()}
    fresh = dict(life.fresh_needs())
    ask = lambda at="13:00", b=None, money=60, **n: autopilot.choose(dict(fresh, **n), at, b or {}, money, L, "square", "player_home")  # noqa: E731
    assert ask() is None
    assert ask(hunger=80, b={"bread": 1})["fn"] == "eat_item"
    assert ask(hunger=80)["fn"] not in ("cook", "eat_item") and ask(hunger=80, money=0)["fn"] == "cook"
    assert ask(at="03:00", hunger=80)["fn"] == "cook"                  # everything is closed
    assert ask(energy=10)["fn"] == "sleep" and ask(at="23:00", energy=60)["fn"] == "sleep"
    assert ask(sick=True)["fn"] == "see_doctor" and ask(hygiene=20)["fn"] == "shower"
    assert life.FUNCTIONS[ask(money=0)["fn"]]["wage"] and ask(social=10) and ask(fun=10)


# ---------------------------------------------------------------- shown around, and locked doors
def test_someone_takes_you_there(play):
    affinity(play, "bob", 50)
    meet(play, "bob")
    d = play.say("Bob, take me to the library", "bob")
    assert d["action"]["type"] == "lead" and d["changes"]["player"]["location_id"] == "library", d["log"]
    assert play.people()["bob"]["location_id"] == "library" and play.people()["bob"]["with_you"] == "lead"
    d = play.say("Bob 带我去公园", "bob")
    assert d["changes"]["player"]["location_id"] == "park"
    d = play.say("Bob 带我逛逛", "bob")
    assert d["action"]["type"] == "lead" and d["changes"]["player"]["location_id"] != "park"


def test_doors_are_locked_at_night_and_you_are_shown_out(play):
    assert "carol_home" not in idle(play, 0)["shut"]
    play.until(1, "21:00")
    play.go("carol_home")
    play.until(1, "23:30")
    p = idle(play, 0)
    assert "locked" in p["shut"]["carol_home"]                         # even though you are still inside
    assert "locked" in p["shut"].get("apartment", "locked") and "closed" in p["shut"]["bakery"] and "player_home" not in p["shut"]
    assert play.go("eve_home").status_code == 409
    play.until(2, "01:00")
    assert "everyone is asleep" in idle(play, 0)["shut"]["apartment"]


# ---------------------------------------------------------------- birthdays
def test_a_birthday_is_worth_remembering(play):
    day = love.birthday("bob")
    u = play.repo.get_user("amy")
    u.clock = dict(u.clock, game=day * 1440 + 9 * 60)                  # (game day `day` on the page is day - 1 + 1)
    play.repo.save_user(u)
    today = u.clock["game"] // 1440 + 1
    if not love.is_birthday("bob", today):
        u.clock = dict(u.clock, game=(day - 1) * 1440 + 9 * 60)
        play.repo.save_user(u)
    play.needs()
    assert play.people()["bob"]["birthday"] is True
    meet(play, "bob")
    d = play.say("Happy birthday Bob!", "bob")
    assert "happy birthday" in d["log"][1]["text"] and d["changes"]["npcs"][0]["affinity_delta"] >= 3
    again = play.say("Happy birthday Bob!", "bob")
    assert "🎂" not in again["log"][1]["text"]


# ---------------------------------------------------------------- love
def test_strangers_do_not_fall_for_you(play):
    meet(play, "alice")
    d = play.say("Alice, I love you", "alice")
    assert d["action"]["type"] == "flirt" and "falls flat" in d["log"][1]["text"]
    assert "said no" in play.say("Alice, be my girlfriend", "alice")["log"][1]["text"]
    assert "said no" in play.say("Alice, will you marry me?", "alice")["log"][1]["text"]
    assert me(play)["partner"] is None


def test_from_a_flirt_to_the_altar(play):
    affinity(play, "alice", 80)
    meet(play, "alice")
    for _ in range(5):
        play.say("Alice, 你真漂亮", "alice")
    assert play.repo.get_user("amy").world["love"]["alice"]["romance"] == 4       # two a day count
    setw(play, love={"alice": {"stage": "", "romance": 70}})
    d = play.say("Alice, 做我女朋友好吗", "alice")
    assert d["action"]["type"] == "ask_out" and me(play)["partner"]["stage"] == "dating", d["log"]
    assert "no ring" in play.say("Alice, will you marry me?", "alice")["log"][1]["text"]
    setw(play, bag={"ring": 1})
    assert "too soon" in play.say("Alice, will you marry me?", "alice")["log"][1]["text"]
    setw(play, love={"alice": {"stage": "dating", "romance": 90, "since": -15}})
    d = play.say("Alice, will you marry me?", "alice")
    p = me(play)["partner"]
    assert p["stage"] == "engaged" and p["wedding"] >= 6 and "ring" not in has(play), d["log"]
    assert festivals.number(p["wedding"]) is None                      # never on a festival day
    play.until(p["wedding"] - 1, "13:00")
    play.needs()
    ev = idle(play, 0)["festival"]
    assert ev["id"] == "wedding" and ev["in_days"] == 0
    play.go("chapel")
    play.until(p["wedding"] - 1, "14:40")
    r = idle(play, 0)
    assert any("are married" in n["text"] for n in r["news"] + play.repo.list_logs("amy", 20))
    assert me(play)["partner"]["stage"] == "married"
    assert play.people()["alice"]["location_id"] == "chapel" and len([n for n in play.people().values() if n["location_id"] == "chapel"]) >= 6
    play.until(p["wedding"] - 1, "23:50")                              # and she comes home with you
    a = play.people()["alice"]
    assert a["location_id"] == "player_home" and a["anim"] == "sleep"
    d = play.client.get("/api/people/alice").get_json()
    assert d["home"] == "player_home" and d["tie"] == "Married"
    play.until(p["wedding"], "10:00")
    assert play.people()["alice"]["location_id"] == "bakery"           # still a baker
    play.client.post("/api/player/stop")
    play.needs()
    play.until(p["wedding"], "11:10")
    play.needs()
    u = play.repo.get_user("amy")
    u.busy = {}
    play.repo.save_user(u)
    play.go("bakery")
    d = play.say("Alice, I want a divorce", "alice")
    assert me(play)["partner"] is None and play.client.get("/api/people/alice").get_json()["home"] == "alice_home"


def test_love_takes_its_time(play):
    """Somebody who does everything right, every single day: weeks to a couple, over a month to the altar."""
    asked = engaged = None
    for day in range(1, 61):
        play.until(day, "10:00")
        play.needs()
        u = play.repo.get_user("amy")
        u.moods, u.busy = dict(u.moods, alice=60), {}
        play.repo.save_user(u)
        setw(play, bag={"roses": 1, "ring": 1})
        meet(play, "alice")
        for text in ("Hi Alice", "How are you, Alice?", "give Alice roses", "Alice, you are beautiful", "Alice, I love you"):
            play.say(text, "alice")
        if not asked:
            play.say("Alice, be my girlfriend", "alice")
            asked = day if me(play)["partner"] else None
        else:
            play.say("Alice, will you marry me?", "alice")
            if me(play)["partner"]["stage"] == "engaged":
                engaged = day
                break
    print("couple on day", asked, "engaged on day", engaged, "wedding on day", me(play)["partner"]["wedding"])
    assert 10 <= asked <= 20 and engaged - asked >= 14 and 30 <= me(play)["partner"]["wedding"] <= 50


def test_presents_and_flirts_share_one_daily_limit(play):
    affinity(play, "alice", 80)
    setw(play, love={"alice": {"stage": "", "romance": 10}}, bag={"roses": 3})
    meet(play, "alice")
    for text in ("Alice, you are beautiful", "give Alice roses", "Alice, I love you"):
        play.say(text, "alice")
    assert play.repo.get_user("amy").world["love"]["alice"]["romance"] == 10 + love.ROMANCE_A_DAY


def test_left_at_the_altar(play):
    setw(play, love={"bob": {"stage": "engaged", "romance": 90, "since": 1}}, wedding={"npc": "bob", "name": "Bob", "day": 2})
    affinity(play, "bob", 80)
    play.until(1, "17:10")
    idle(play, 0)
    assert me(play)["partner"]["stage"] == "dating"
    assert "never came" in " ".join(e["text"] for e in play.repo.list_logs("amy", 20))


def test_a_partner_does_not_like_it_when_you_flirt_with_others(play):
    setw(play, love={"carol": {"stage": "dating", "romance": 80, "since": 1}})
    affinity(play, "carol", 60)
    affinity(play, "alice", 60)
    meet(play, "alice")
    play.say("Alice, you are beautiful", "alice")
    assert "you are with Carol" in play.say("Alice, be my girlfriend", "alice")["log"][1]["text"]
    w = play.repo.get_user("amy").world
    assert w["love"]["carol"]["romance"] == 70 and "alice" in w["love"]


@pytest.mark.parametrize("change", [dict(personality="A curious 9-year-old who loves frogs"), dict(occupation="Schoolgirl"),
                                    dict(appearance="A 16-year-old with a red cap"), dict(personality="一个12岁的小孩")])
def test_children_are_never_part_of_it(app, change):  # noqa: F811
    r = app.extensions["repo"]
    npcs = {n.id: n for n in r.list_npcs()}
    npcs["bob"] = replace(npcs["bob"], mood=90, **change)
    w = game.World(locations={l.id: l for l in r.list_locations()}, npcs=npcs, game_time="10:00", player_location="cafe",
                   affinity={"bob": 100}, love={"bob": {"stage": "", "romance": 100}}, bag={"ring": 1})
    w = replace(w, player_location=w.npc_location("bob"))
    for kind in ("flirt", "ask_out", "propose"):
        o = game.resolve(game.validate_action({"type": kind, "target_id": "bob"}, w), w)
        assert o.love is None and not o.npc_changes
    assert "friends only" in brain.situation("hi", w, "bob", [], {})


def test_everyone_but_the_three_children_is_grown_up(app):  # noqa: F811
    assert {n.id for n in app.extensions["repo"].list_npcs() if not love.adult(n)} == {"finn", "poppy", "theo"}
    alice = next(n for n in app.extensions["repo"].list_npcs() if n.id == "alice")
    assert love.adult(alice, "As a child she lived on the farm") and not love.adult(alice, "she is 15 years old")


def test_every_live_in_worker_can_move_in_and_still_work(app):  # noqa: F811
    r = app.extensions["repo"]
    npcs, locs = {n.id: n for n in r.list_npcs()}, {l.id: l for l in r.list_locations()}
    for i, n in npcs.items():
        work = life.workplace(n)
        m = love.moved_in(n, "player_home", work)
        for day in (1, 2):
            at = {h: life.simulate_day(dict(npcs, **{i: m}), locs, day, h * 60)[i] for h in range(24)}
            asleep = [h for h, d in at.items() if d.anim == "sleep"]
            assert len(asleep) >= 6 and all(at[h].location == "player_home" for h in asleep), (i, asleep)
            assert life.workplace(m) == work, i


# ---------------------------------------------------------------- the model's side
def test_the_model_can_only_hand_over_what_they_have(app):  # noqa: F811
    r = app.extensions["repo"]
    npcs = {n.id: replace(n, mood=60) for n in r.list_npcs()}
    w = game.World(locations={l.id: l for l in r.list_locations()}, npcs=npcs, game_time="10:00", player_location="bakery",
                   affinity={"alice": 60}, bag={}, tempers={"alice": "calm"})
    a = game.validate_action({"type": "talk", "target_id": "alice"}, w)
    say = lambda gives, world: brain.voice(game.resolve(a, world), a, brain.Decision(a, "Here you go!", source="gemini", gives=gives))  # noqa: E731
    assert say("bread", w).items == {"bread": 1} and say("bread", w).from_npc == "alice"
    assert say("ring", w).items == {} and say(None, w).items == {}
    assert say("bread", replace(w, gave=frozenset({"alice"}))).items == {}
    assert say("bread", replace(w, affinity={})).items == {}
