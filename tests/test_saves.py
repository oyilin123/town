"""Every player has their own world: their own clock (fast forward / slow down / pause),
their own NPC moods, saved in the cloud and loaded again when they log in."""
import time
import uuid

import pytest

from app import create_app, game


# ---------------------------------------------------------------- the clock, pure
def test_new_save_starts_day_1_morning():
    c = game.new_clock(1000.0)
    assert game.clock_now(c, 1000.0) == game.START_MINUTE == 1440 + 8 * 60


def test_speed_changes_how_fast_time_runs():
    c = game.new_clock(0.0)
    assert game.clock_now(c, 60) == game.START_MINUTE + 60            # 1 s = 1 game minute
    c = game.set_speed(c, 20, 60)
    assert game.clock_now(c, 63) == game.START_MINUTE + 60 + 60       # 20x: 3 s = 1 game hour
    c = game.set_speed(c, 0.5, 63)
    assert game.clock_now(c, 73) == game.START_MINUTE + 125
    c = game.set_speed(c, 0, 73)
    assert game.clock_now(c, 10_000) == game.START_MINUTE + 125       # paused
    with pytest.raises(ValueError):
        game.set_speed(c, 3, 80)


def test_time_waits_while_you_are_away():
    c = game.new_clock(0.0)
    c = game.touch_clock(c, 30)                     # playing
    c = game.touch_clock(c, 30 + 3600)              # came back an hour later
    assert game.clock_now(c, 30 + 3600) == game.START_MINUTE + 30
    c = game.touch_clock(c, 30 + 3600 + 50)         # a short gap is just play time
    assert game.clock_now(c, 30 + 3600 + 50) == game.START_MINUTE + 80


# ---------------------------------------------------------------- through the API
@pytest.fixture
def app():
    return create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "test",
                       "MIN_MESSAGE_INTERVAL": 0})


class FakeTime:
    def __init__(self, monkeypatch, t=1_000_000.0):
        self.t = t
        monkeypatch.setattr(time, "time", lambda: self.t)


def register(client, username):
    client.post("/register", data={"username": username, "display_name": username.title(),
                                   "password": "secret1", "confirm": "secret1"})


def test_speed_buttons_are_per_player(app, monkeypatch):
    clock = FakeTime(monkeypatch)
    a, b = app.test_client(), app.test_client()
    register(a, "amy"), register(b, "ben")
    assert a.get("/api/people").get_json()["game_time"] == "08:00"
    r = a.post("/api/clock", json={"speed": 20})
    assert r.status_code == 200 and r.get_json()["game_speed"] == 20
    b.get("/api/people")
    clock.t += 30                                   # 30 real seconds
    amy, ben = a.get("/api/people").get_json(), b.get("/api/people").get_json()
    assert amy["game_time"] == "18:00" and amy["game_day"] == 1   # 600 game minutes
    assert ben["game_time"] == "08:30" and ben["game_speed"] == 1
    assert a.post("/api/clock", json={"speed": 7}).status_code == 400
    assert a.post("/api/clock", json={"speed": True}).status_code == 400


def test_save_and_load_on_next_login(app, monkeypatch):
    clock = FakeTime(monkeypatch)
    c = app.test_client()
    register(c, "amy")
    c.post("/api/clock", json={"speed": 5})
    clock.t += 60                                   # 5 game hours -> 13:00
    r = c.post("/api/save")
    assert r.status_code == 200 and r.get_json()["game_time"] == "13:00" and r.get_json()["saved_at"]
    c.post("/logout")
    assert c.get("/api/me").get_json()["guest"] is True
    clock.t += 24 * 3600                            # a real day later: the town waited
    c.post("/login", data={"username": "amy", "password": "secret1"})
    me = c.get("/api/me").get_json()
    assert (me["game_day"], me["game_time"], me["game_speed"]) == (1, "13:00", 5)
    assert me["saved_at"]


def test_a_new_save_gets_hungry_without_doing_anything(app, monkeypatch):
    """Needs drift from the first minute of a new save, not from the player's first action."""
    clock = FakeTime(monkeypatch)
    c = app.test_client()
    register(c, "amy")
    assert c.get("/api/me").get_json()["needs"]["hunger"] == 20
    c.post("/api/clock", json={"speed": 20})
    clock.t += 30                                   # 600 game minutes standing still
    me = c.get("/api/me").get_json()
    assert me["game_time"] == "18:00" and me["needs"]["hunger"] == 56 and me["needs"]["energy"] < 85
    for _ in range(3):
        clock.t += 30                               # 30 more hours: starving past the old 24 h cap
        c.get("/api/me")
    over = c.get("/api/me").get_json()["game_over"]
    # starving from minute 1166.7 (hunger 90), health going at 0.1 a minute; from minute 1000 (fun 20)
    # misery takes some too (life.decay_player); from 01:43 they lie passed out for four hours
    assert over == {"cause": "hunger", "day": 2, "time": "17:01", "days_lived": 2}
    clock.t += 30
    assert c.get("/api/me").get_json()["game_over"] == over       # the clock runs on, the death stays put


def test_guests_cannot_save_to_the_cloud(app):
    assert app.test_client().post("/api/save").status_code == 401


def test_nobody_else_changes_my_world(app, monkeypatch):
    FakeTime(monkeypatch)
    a, b = app.test_client(), app.test_client()
    register(a, "amy"), register(b, "ben")

    def mood(client):
        return client.get("/api/people/alice").get_json()["mood"]

    start = mood(b)
    for _ in range(2):
        a.post("/api/messages", json={"text": "go to the bakery and give Alice some maple syrup",
                                      "client_msg_id": str(uuid.uuid4())})
    assert mood(a) > start and mood(b) == start


def test_misery_alone_wears_health_down():
    """Well fed and rested but miserable (fun at 0) for days: health goes, about 25 a day."""
    from app import life
    fed = {"hunger": 0.0, "energy": 100.0, "health": 100.0, "fun": 0.0, "sick": False}
    one = dict(fed)
    for _ in range(24 * 60):                        # minute by minute, eating and sleeping well
        one = life.decay_player(dict(one, hunger=0.0, energy=100.0), 1)
    assert 70 < one["health"] < 80
    happy = dict(fed, fun=100.0)
    assert life.decay_player(happy, 600)["health"] == 100


# ---------------------------------------------------------------- saves as Firestore and the local file keep them
def _strict(app):
    from tests.strict_repo import StrictRepository
    app.extensions["repo"] = StrictRepository.from_seed_file("/static/assets")
    return app.extensions["repo"]


def _login(client, username):
    client.post("/login", data={"username": username, "password": "secret1"})


def _look(client):
    """Everything of a save a player would notice."""
    me, ppl, m = (client.get(u).get_json() for u in ("/api/me", "/api/people", "/api/map"))
    return {"me": {k: me[k] for k in ("username", "game_day", "game_time", "money", "bag", "needs", "points")},
            "people": {n["id"]: (n["name"], n["mood"], n.get("affinity")) for n in ppl["npcs"]},
            "places": sorted((l["id"], l["name"], l["x"], l["y"], bool(l.get("ruined"))) for l in m["locations"]),
            "roads": m["roads"], "graves": m["graves"],
            "log": [e["text"] for e in client.get("/api/logs").get_json()["entries"]]}


def _live_a_little(client):
    for text in ("往西延伸一条路", "在新路旁盖一个酒馆", "在新路旁盖三栋房子", "搬来三个新居民", "Bob dies", "图书馆塌了"):
        r = client.post("/api/god", json={"text": text})
        assert r.status_code == 200 and r.get_json()["changed"], text
    where = client.get("/api/people/alice").get_json()["location_id"]
    client.post("/api/player/move", json={"location_id": where})
    r = client.post("/api/messages", json={"text": "Hi Alice, how are you?", "client_msg_id": str(uuid.uuid4())})
    assert r.status_code == 201
    client.post("/api/save")


def test_two_accounts_keep_two_towns(app, monkeypatch):
    """One browser, two accounts: each gets its own town back, written and read as Firestore would."""
    clock = FakeTime(monkeypatch)
    repo, c = _strict(app), app.test_client()
    register(c, "ben")
    c.post("/api/save")
    ben = _look(c)
    c.post("/logout")
    register(c, "amy")
    _live_a_little(c)
    amy = _look(c)
    assert len(amy["people"]) == len(ben["people"]) + 2 and len(amy["places"]) >= len(ben["places"]) + 4
    c.post("/logout")
    clock.t += 24 * 3600
    _login(c, "ben")
    assert _look(c) == ben                           # nothing of amy's
    c.post("/logout")
    _login(c, "amy")
    assert _look(c) == amy
    other = app.test_client()                        # the same account on another computer
    _login(other, "amy")
    assert _look(other) == amy
    assert repo.size("amy") < 100_000


def test_the_starting_town_can_be_written_to_firestore(app):
    from tests.strict_repo import encode
    repo = app.extensions["repo"]
    for x in [*repo.list_locations(), *repo.list_npcs(), *repo.list_relationships()]:
        encode(x.to_dict())
    encode(repo.get_map_settings())


def test_a_long_played_town_still_fits_in_one_document():
    from app.memory import MAX_NOTES, MAX_TEXT
    from app.models import User
    from app.repository.packing import pack_user, unpack_user
    from tests.strict_repo import decode, encode
    note = lambda i, j: {"d": j, "t": "10:30", "k": "talk", "i": "bread", "x": f"{i} {j} {uuid.uuid4()} 我们在酒馆聊了很久".ljust(MAX_TEXT, "好")}
    world = {"rev": 9, "memories": {f"n_{i}_": [note(i, j) for j in range(MAX_NOTES)] for i in range(80)}}
    user = User("amy", "x", "Amy", world=world)
    assert unpack_user(decode(encode(pack_user(user)))) == user


def test_a_save_from_before_packing_still_loads():
    from app.models import User
    from app.repository.packing import unpack_user
    old = User("amy", "x", "Amy", world={"rev": 3}).to_dict()
    assert unpack_user(dict(old, some_old_field=1)).world == {"rev": 3}


def test_the_local_file_survives_a_restart(app, monkeypatch, tmp_path):
    from app.repository.local_repo import LocalRepository
    FakeTime(monkeypatch)
    file = tmp_path / "saves" / "s.json"

    def start():
        a = create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "test", "MIN_MESSAGE_INTERVAL": 0})
        a.extensions["repo"] = LocalRepository.from_seed_file("/static/assets").open(file)
        return a, a.test_client()

    first, c = start()
    register(c, "amy")
    _live_a_little(c)
    amy = _look(c)
    first.extensions["repo"].write()
    again, c = start()
    _login(c, "amy")
    assert _look(c) == amy
    register(again.test_client(), "ben")             # and the next player's save goes in beside it
    again.extensions["repo"].write()
    c = start()[1]
    _login(c, "amy")
    assert _look(c) == amy
