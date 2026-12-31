"""Every building has a job, and the needs system uses those jobs.

The EXPECTED table is the reviewed list: what each of the 33 places is for.
If someone changes a building's type or the function catalog, this test says
which building no longer does what its name promises."""
import json
import uuid
from pathlib import Path

import pytest

from app import create_app, game, life, weather
from app.models import NPC, Location
from app.repository.seed import load_seed

SEED = json.loads((Path(__file__).resolve().parents[1] / "data" / "world_seed.json").read_text(encoding="utf-8"))
LOCS, NPCS, _, _ = load_seed("/static/assets")
L = {l.id: l for l in LOCS}
N = {n.id: n for n in NPCS}

# place -> its main function (the first one on its card)
EXPECTED = {
    "player_home": "sleep", "alice_home": "sleep", "bob_home": "sleep", "carol_home": "sleep",
    "grace_home": "sleep", "eve_home": "sleep", "frank_home": "sleep", "apartment": "sleep",
    "bakery": "buy_bread", "cafe": "cafe_meal", "tavern": "hot_dinner", "general_store": "buy_snack",
    "farm": "fresh_food", "hotel": "inn_room", "clinic": "see_doctor", "chapel": "pray",
    "gym": "workout", "pool": "swim", "library": "read", "salon": "haircut",
    "flower_shop": "buy_flowers", "square": "fountain", "post_office": "send_letter",
    "cinema": "movie", "park": "stroll", "museum": "exhibits", "music_hall": "concert",
    "festival_ground": "fair_stalls", "workshop": "repairs", "school": "take_class",
    "town_hall": "festival_signup", "sasha_home": "sleep", "rhonda_home": "sleep",
}


def test_every_building_is_reviewed():
    assert set(EXPECTED) == set(L), "add new buildings to EXPECTED with their main function"


@pytest.mark.parametrize("loc_id", sorted(EXPECTED))
def test_building_main_function(loc_id):
    fns = life.functions_for(L[loc_id])
    assert fns, f"{loc_id} does nothing"
    assert fns[0]["id"] == EXPECTED[loc_id]


def test_function_catalog_is_sane():
    kinds = {"eat", "sleep", "heal", "fun", "work", "visit", "wash"}
    seen_words = {}
    for fid, f in life.FUNCTIONS.items():
        assert f["kind"] in kinds and f["label"] and f["icon"] and f["minutes"] > 0, fid
        assert f["effects"] and set(f["effects"]) <= set(life.STATS), fid
        assert all(v != 0 for v in f["effects"].values()), fid
        for w in f["words"]:
            assert w not in seen_words, f"{w!r} is used by {fid} and {seen_words[w]}"
            seen_words[w] = fid
    assert set(life.DID) == set(life.FUNCTIONS), "every function needs a log sentence"
    for t, ids in life.TYPE_FUNCTIONS.items():
        assert ids and all(i in life.FUNCTIONS for i in ids), t
    assert {l.type for l in LOCS} <= set(life.TYPE_FUNCTIONS)


def test_every_need_has_a_place():
    public = [f for l in LOCS for f in life.functions_for(l) if not f.get("owner")]
    assert any(f["effects"].get("hunger", 0) < 0 for f in public), "nowhere to eat"
    assert any(f["effects"].get("energy", 0) > 0 and f["kind"] == "sleep" for f in public), "no inn"
    assert any(f.get("cures") for f in public), "nowhere to get cured"
    assert any(f["effects"].get("fun", 0) > 0 for f in public), "nothing fun"
    assert any(f.get("points") for f in public), "no way to earn points by working"


# ---------------------------------------------------------------- NPCs
def test_npcs_stay_in_range_and_sleep_at_home():
    for day in range(5):
        days = life.simulate_day(N, L, day, 23 * 60 + 50)
        for npc_id, d in days.items():
            assert all(0 <= d.needs[k] <= 100 for k in life.STATS)
            if not d.errand:
                assert d.location == N[npc_id].home, f"{npc_id} is not home at night"


def test_hungry_npc_goes_to_eat():
    bookworm = NPC(id="ned", name="Ned", occupation="Reader", personality="", mood=50,
                   current_location="library", avatar_url="", home="carol_home",
                   schedule=[{"time": "00:00", "location": "library", "activity": "Reading all day"}])
    for minute in range(8 * 60, 20 * 60, 10):
        d = life.simulate_day({"ned": bookworm}, L, 0, minute)["ned"]
        if d.errand == "eat":
            assert any(f["kind"] == "eat" for f in life.functions_for(L[d.location]))
            assert d.activity.startswith("Grabbing a bite")
            break
    else:
        pytest.fail("Ned never went to eat")
    end = life.simulate_day({"ned": bookworm}, L, 0, 21 * 60)["ned"]
    assert end.needs["hunger"] < 90


def test_sick_npcs_see_the_doctor():
    visits = 0
    for day in range(40):
        for hour in range(7, 21):
            for npc_id, d in life.simulate_day(N, L, day, hour * 60).items():
                if d.errand == "heal":
                    visits += 1
                    assert d.location == "clinic" and d.anim == "sick"
                    later = life.simulate_day(N, L, day, hour * 60 + 60)[npc_id]
                    assert not later.needs["sick"] or later.errand == "heal"
    assert visits, "in 40 days nobody got sick"


# ---------------------------------------------------------------- player
def test_player_gets_hungry_then_sick():
    n = life.decay_player(life.fresh_needs(), 30 * 60)
    assert n["hunger"] == 100 and n["sick"] and n["health"] < 100
    assert not life.decay_player(life.fresh_needs(), 60)["sick"]


@pytest.fixture
def client():
    app = create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "t",
                      "MIN_MESSAGE_INTERVAL": 0, "FIXED_GAME_TIME": "10:00"})
    c = app.test_client()
    pw = "secret1"
    c.post("/register", data={"username": "eater", "display_name": "E", "password": pw, "confirm": pw})
    return c


def say(client, text):
    r = client.post("/api/messages", json={"text": text, "client_msg_id": str(uuid.uuid4())})
    assert r.status_code == 201, r.get_json()
    return r.get_json()


@pytest.mark.parametrize("text,place,fn", [
    ("watch a movie", "cinema", "movie"),
    ("I want to go for a swim", "pool", "swim"),
    ("eat at the tavern", "tavern", "hot_dinner"),
    ("some fresh bread please", "bakery", "buy_bread"),
    ("I'm so tired", "player_home", "sleep"),
    ("I need to see a doctor", "clinic", "see_doctor"),
    ("help in the fields", "farm", "farm_work"),
])
def test_chat_uses_buildings(client, text, place, fn):
    later(client, "13:00")                              # everything is open
    d = say(client, text)
    assert d["action"]["type"] == "use"
    assert d["action"]["params"] == {"location_id": place, "function": fn}
    assert d["changes"]["player"]["location_id"] == place


def later(client, hhmm):
    """Move the frozen test clock forward."""
    client.application.config["FIXED_GAME_TIME"] = hhmm


def test_hungry_goes_to_nearest_food(client):
    d = say(client, "I'm hungry")
    p = d["action"]["params"]
    assert any(f["kind"] == "eat" for f in life.functions_for(L[p["location_id"]]))
    assert d["changes"]["player"]["needs"]["hunger"] == 20          # still eating
    assert d["changes"]["player"]["busy"]["function"] == p["function"]
    later(client, "11:00")
    assert client.get("/api/me").get_json()["needs"]["hunger"] < 20  # done: fed


def test_doing_something_takes_time(client):
    """You can't click a button 30 times in a row: one thing at a time, and it takes time."""
    d = client.post("/api/player/use", json={"location_id": "farm", "function": "farm_work"}).get_json()
    busy = d["changes"]["player"]["busy"]
    assert busy["until"] == "12:00" and busy["minutes_left"] == 120 and busy["minutes"] == 120
    again = client.post("/api/player/use", json={"location_id": "farm", "function": "farm_work"})
    assert again.status_code == 409 and again.get_json()["error"]["code"] == "busy"
    assert client.post("/api/player/move", json={"location_id": "bakery"}).status_code == 409
    r = client.post("/api/messages", json={"text": "go to the bakery", "client_msg_id": "x1"})
    assert r.status_code == 409
    later(client, "11:00")
    assert client.get("/api/me").get_json()["busy"]["minutes_left"] == 60
    later(client, "12:00")
    me = client.get("/api/me").get_json()
    assert me["busy"] is None
    logs = [e["text"] for e in client.get("/api/logs").get_json()["entries"]]
    assert any(t.startswith("You helped in the fields") for t in logs), logs
    assert client.post("/api/player/move", json={"location_id": "bakery"}).status_code == 200


def test_sleep_restores_energy_after_the_night(client):
    say(client, "I'm so tired")
    busy = client.get("/api/me").get_json()["busy"]
    assert busy["minutes"] == 110                       # only a little tired: a nap, not eight hours
    later(client, "11:00")
    assert 90 < client.get("/api/me").get_json()["needs"]["energy"] < 100     # it fills up as you sleep
    later(client, "11:50")
    assert client.get("/api/me").get_json()["needs"]["energy"] == 100
    d = client.post("/api/player/use", json={"location_id": "player_home", "function": "sleep"}).get_json()
    assert d["changes"]["player"]["busy"] is None and "wide awake" in d["log"][0]["text"]


def test_going_somewhere_is_still_a_move(client):
    assert say(client, "go to the music hall")["action"]["type"] == "move"
    assert say(client, "go to the clinic")["action"]["type"] == "move"


def test_work_earns_points_and_tires(client):
    d = client.post("/api/player/use", json={"location_id": "farm", "function": "farm_work"}).get_json()
    assert d["changes"]["player"]["points_delta"] == 3
    later(client, "12:00")
    assert client.get("/api/me").get_json()["needs"]["energy"] == 55   # 85, -10 over 2 h, -20 for the work
    assert client.get("/api/me").get_json()["points"] == 3


def test_only_residents_sleep_at_home(client):
    assert client.post("/api/player/use", json={"location_id": "alice_home", "function": "sleep"}).status_code == 400
    assert client.post("/api/player/use", json={"location_id": "cafe", "function": "swim"}).status_code == 400
    assert client.post("/api/player/use", json={"location_id": "alice_home", "function": "visit"}).status_code == 200


def test_doctor_cures(client):
    user = client.application.extensions["repo"].get_user("eater")
    user.needs, user.needs_t = dict(life.fresh_needs(), sick=True, health=40.0), 600
    d = say(client, "see a doctor")
    assert d["action"]["params"]["location_id"] == "clinic"
    later(client, "11:00")
    me = client.get("/api/me").get_json()
    assert me["needs"]["sick"] is False and me["needs"]["health"] > 40
    logs = [e["text"] for e in client.get("/api/logs").get_json()["entries"]]
    assert any("sickness is gone" in t for t in logs)


def test_map_lists_functions(client):
    locs = {l["id"]: l for l in client.get("/api/map").get_json()["locations"]}
    assert locs["clinic"]["functions"][0]["cures"] is True
    assert locs["alice_home"]["functions"][0]["owner_only"] is True


# ---------------------------------------------------------------- weather
def test_weather_is_stable_and_valid():
    from app import weather
    kinds = set()
    for day in range(60):
        for minute in range(0, 1440, 30):
            w = weather.weather_at(day, minute)
            assert w == weather.weather_at(day, minute)          # same for every request
            assert w["kind"] in weather.LABEL and -10 < w["temp_c"] < 30
            kinds.add(w["kind"])
    assert kinds == set(weather.LABEL), f"in 60 days we never saw {set(weather.LABEL) - kinds}"


def test_people_stay_in_when_it_pours():
    from app import weather
    walker = NPC(id="pat", name="Pat", occupation="Walker", personality="", mood=50,
                 current_location="park", avatar_url="", home="carol_home",
                 schedule=[{"time": "00:00", "location": "park", "activity": "Walking in the park"}])
    for day in range(60):
        for minute in range(8 * 60, 20 * 60, 30):
            if not weather.weather_at(day, minute)["outdoor_ok"]:
                d = life.simulate_day({"pat": walker}, L, day, minute)["pat"]
                if not d.errand:
                    assert d.location == "carol_home" and d.sheltering
                    assert "rain" in d.activity
                return
    pytest.fail("no rain in 60 days")


def test_api_sends_weather_and_creek_path(client):
    p = client.get("/api/people").get_json()
    assert {"kind", "label", "icon", "temp_c"} <= set(p["weather"])
    creek = client.get("/api/map").get_json()["water"][0]
    assert len(creek["path"]) > 20


def test_normal_routine_never_kills_anyone():
    """Rule from the design: an NPC who just lives their normal day never comes close to dying.
    Death (later) only happens when something pushes them off their routine."""
    lowest = 100.0
    for day in range(60):
        for hour in range(24):
            for d in life.simulate_day(N, L, day, hour * 60 + 50).values():
                lowest = min(lowest, d.needs["health"])
    assert lowest >= 50, f"health fell to {lowest:.0f} on a normal day"


def test_map_says_which_places_have_a_roof(client):
    locs = {l["id"]: l for l in client.get("/api/map").get_json()["locations"]}
    assert locs["bakery"]["indoor"] and locs["clinic"]["indoor"] and locs["alice_home"]["indoor"]
    assert not any(locs[i]["indoor"] for i in ("square", "park", "festival_ground", "pool", "farm"))


def test_most_sleep_at_night_night_owls_differ():
    at3 = life.simulate_day(N, L, 0, 3 * 60)
    asleep = [k for k, d in at3.items() if d.activity == "Sleeping" and d.anim == "sleep"]
    assert len(asleep) >= 8, f"only {asleep} asleep at 03:00"
    at1 = life.simulate_day(N, L, 0, 60)
    assert at1["henry"].activity != "Sleeping" and at1["alice"].activity == "Sleeping"   # Henry runs the tavern late
    assert life.simulate_day(N, L, 0, 9 * 60)["henry"].activity == "Sleeping"           # ...and sleeps in
    assert life.simulate_day(N, L, 0, 23 * 60)["bob"].activity != "Sleeping"            # Bob is a late sleeper too


def test_what_npcs_do_changes_how_they_feel():
    """A morning in the fields tires you more and makes you hungrier than a morning at home."""
    def person(place):
        return NPC(id="pat", name="Pat", occupation="Helper", personality="", mood=50,
                   current_location=place, avatar_url="", home="carol_home",
                   schedule=[{"time": "00:00", "location": "carol_home", "activity": "Home"},
                             {"time": "07:00", "location": place, "activity": "Busy"}])
    farm = life.simulate_day({"pat": person("farm")}, L, 0, 11 * 60)["pat"].needs
    home = life.simulate_day({"pat": person("carol_home")}, L, 0, 11 * 60)["pat"].needs
    assert farm["energy"] < home["energy"] - 10
    assert farm["hunger"] > home["hunger"] or farm["hunger"] < 50   # or they already went to eat
    fun = life.simulate_day({"pat": person("cinema")}, L, 0, 11 * 60)["pat"].needs
    assert fun["fun"] > home["fun"]


def test_death_is_game_over_then_start_over(client):
    """The player's own character can die: health 0 = game over, then a fresh save."""
    repo = client.application.extensions["repo"]
    user = repo.get_user("eater")
    user.needs, user.needs_t = dict(life.fresh_needs(), hunger=100.0, health=5.0), 600
    user.moods, user.notes = {"alice": 90}, {"alice": "my friend"}
    assert client.get("/api/me").get_json()["game_over"] is None      # still alive at 10:00
    later(client, "14:00")                                               # four more hours starving
    me = client.get("/api/me").get_json()
    assert me["game_over"]["cause"] == "hunger" and me["needs"]["health"] == 0
    assert me["game_over"]["time"] == "10:50"                           # health 5 at 0.1 a minute: the moment of death
    later(client, "18:00")                                               # the clock runs on, the date of death stays
    assert client.get("/api/me").get_json()["game_over"]["time"] == "10:50"
    assert client.get("/api/people").get_json()["player"]["game_over"]["cause"] == "hunger"
    # nothing works any more
    r = client.post("/api/player/use", json={"location_id": "bakery", "function": "buy_bread"})
    assert r.status_code == 409 and r.get_json()["error"]["code"] == "game_over"
    assert client.post("/api/player/move", json={"location_id": "bakery"}).status_code == 409
    r = client.post("/api/messages", json={"text": "buy bread", "client_msg_id": "dead1"})
    assert r.status_code == 409
    # start over: everything back to the beginning
    me = client.post("/api/new_game").get_json()
    assert me["game_over"] is None and me["needs"]["health"] == 100 and me["needs"]["hunger"] == 20
    user = repo.get_user("eater")
    assert user.moods == {} and user.notes == {} and user.current_location == "player_home"
    assert client.get("/api/logs").get_json()["entries"] == []
    assert client.post("/api/player/move", json={"location_id": "park"}).status_code == 200


def test_guest_can_die_and_start_over(client):
    guest = client.application.test_client()
    guest.get("/api/me")
    with guest.session_transaction() as s:
        s["guest_needs"] = dict(life.fresh_needs(), health=0.0, energy=0.0)
        s["guest_needs_t"] = 600
    assert guest.get("/api/me").get_json()["game_over"]["cause"] == "exhaustion"
    assert guest.post("/api/new_game").get_json()["game_over"] is None


def test_routes_walk_from_stop_to_stop():
    entry = {"time": "09:00", "location": "a", "route": ["a", "b", "c"], "stop": 40, "activity": "x"}
    assert [life.planned_place(entry, 9 * 60 + m) for m in (0, 39, 40, 80, 120)] == ["a", "a", "b", "c", "a"]
    assert life.planned_place({"time": "09:00", "location": "z", "activity": "x"}, 600) == "z"
    assert life.planned_place(dict(entry, stop=15), 9 * 60 + 29) == "a"        # nobody rushes: half an hour at least


def test_town_is_lively_in_the_daytime():
    """Not everyone hides indoors all day: from 9 to 18 there are always people outside or on the way
    (unless it rains: then staying in is right)."""
    from app import weather
    for day in range(10):
        for m in range(9 * 60, 18 * 60, 30):
            if not weather.weather_at(day, m)["outdoor_ok"]:
                continue
            now, before = life.simulate_day(N, L, day, m), life.simulate_day(N, L, day, m - 10)
            out = sum(L[d.location].type in life.OPEN_AIR_TYPES for d in now.values())
            walking = sum(now[k].location != before[k].location for k in now)
            assert out + walking >= 2, f"day {day} {m // 60}:{m % 60:02d}: only {out} outside, {walking} walking"


# ---------------------------------------------------------------- room for everyone
def _crowd(n, place, home="carol_home"):
    return {f"p{i}": NPC(id=f"p{i}", name=f"P{i}", occupation="Visitor", personality="", mood=50,
                         current_location=home, avatar_url="", home=home,
                         schedule=[{"time": "00:00", "location": home, "activity": "Home"},
                                   {"time": "09:00", "location": place, "activity": "Busy"},
                                   {"time": "12:00", "location": home, "activity": "Lunch at home"}])
            for i in range(n)}


def test_full_places_let_nobody_else_in():
    cap = life.capacity(L["gym"])
    crowd = _crowd(cap + 3, "gym")
    day = next(d for d in range(30) if all(weather.weather_at(d, m)["outdoor_ok"] for m in range(540, 720, 10)))
    at = life.simulate_day(crowd, L, day, 10 * 60)
    inside = [k for k, d in at.items() if d.location == "gym"]
    assert len(inside) == cap
    others = [d for d in at.values() if d.location != "gym"]
    assert len(others) == 3
    for d in others:   # they went somewhere else at random instead, not home, not into a crowd
        assert d.location not in ("carol_home", "gym") and "Gym was full" in d.activity
        assert L[d.location].type not in life.NOT_A_STANDIN
    # random but the same every time; and the stand-in lasts only for that part of the day
    assert {k: d.location for k, d in life.simulate_day(crowd, L, day, 10 * 60).items()} == \
           {k: d.location for k, d in at.items()}
    assert all(d.location == "carol_home" for d in life.simulate_day(crowd, L, day, 12 * 60 + 30).values())
    assert all(p.schedule[1]["location"] == "gym" for p in crowd.values())   # schedule untouched


def test_the_player_takes_up_room_too():
    cap = life.capacity(L["gym"])
    day = next(d for d in range(30) if all(weather.weather_at(d, m)["outdoor_ok"] for m in range(540, 720, 10)))
    at = life.simulate_day(_crowd(cap, "gym"), L, day, 10 * 60, reserved={"gym": 1})
    assert sum(d.location == "gym" for d in at.values()) == cap - 1


def test_the_big_places_hold_the_whole_town():
    """Everybody comes to a funeral or a festival: the square, the fair ground and the cemetery take them all."""
    for kind in ("cemetery", "plaza", "fair"):
        assert life.CAPACITY[kind] >= 60


def test_people_go_home_even_if_it_is_full():
    crowd = _crowd(life.capacity(L["carol_home"]) + 4, "park")
    at = life.simulate_day(crowd, L, 0, 3 * 60)
    assert all(d.location == "carol_home" for d in at.values())


def test_player_cannot_walk_into_a_full_place(client, monkeypatch):
    from app import game as g
    monkeypatch.setattr(g.World, "is_full", lambda self, loc: loc == "farm")
    r = client.post("/api/player/move", json={"location_id": "farm"})
    assert r.status_code == 409 and r.get_json()["error"]["code"] == "full"
    d = client.post("/api/player/use", json={"location_id": "farm", "function": "farm_work"}).get_json()
    assert d["changes"]["player"]["location_id"] == "player_home" and d["changes"]["player"]["busy"] is None
    assert "full" in d["log"][0]["text"]
    assert client.post("/api/player/move", json={"location_id": "bakery"}).status_code == 200
