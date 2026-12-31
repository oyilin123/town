"""Time with people changes how the player feels: a chat cheers you up, someone can give you food,
and how willing they are depends on their temperament (app/game.py)."""
import uuid
from dataclasses import replace

import pytest

from app import create_app, game


@pytest.fixture
def app():
    return create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "test", "SHARED_AI": "all",
                       "MIN_MESSAGE_INTERVAL": 0, "FIXED_GAME_TIME": "08:00", "GUEST_MESSAGES": 50})


def world(app, temper="cheerful", hunger=60, fun=40, affinity=0, mood=40):
    r = app.extensions["repo"]
    npcs = {n.id: replace(n, mood=mood) for n in r.list_npcs()}
    w = game.World(locations={l.id: l for l in r.list_locations()}, npcs=npcs,
                   game_time="08:00", player_location="player_home",
                   affinity={"bob": affinity}, tempers={"bob": temper},
                   player_needs={"hunger": hunger, "energy": 80, "health": 100, "fun": fun, "sick": False})
    return replace(w, player_location=w.npc_location("bob"))


def act(w, kind, **params):
    return game.resolve(game.validate_action({"type": kind, "target_id": "bob", "params": params}, w), w)


@pytest.mark.parametrize("text", ["Bob 给我点吃的", "Bob, can I have some food?", "bob could you spare a snack",
                                  "Bob 能不能给我一点面包"])
def test_asking_for_food_is_its_own_action_not_a_gift(app, text):
    assert game.rule_brain(text, world(app))["type"] == "ask_food"


def test_food_from_someone_fills_you_up_once_in_a_while(app):
    w = world(app)
    o = act(w, "ask_food")
    assert o.fed_by == "bob" and o.items == {"sandwich": 1} and o.player_needs["fun"] > 40
    again = act(replace(w, fed=frozenset({"bob"})), "ask_food")   # the same person, a little later
    assert again.fed_by is None and again.player_needs is None
    assert "for later" in act(world(app, hunger=5), "ask_food").reply["text"]    # not hungry: to take along


def test_a_grumpy_stranger_wont_share_but_a_friend_will(app):
    assert act(world(app, temper="grumpy"), "ask_food").fed_by is None
    assert act(world(app, temper="grumpy", affinity=40), "ask_food").fed_by == "bob"
    assert act(world(app, temper="cheerful"), "ask_food").fed_by == "bob"


def test_a_chat_cheers_you_up_more_with_a_cheerful_friend(app):
    fun = lambda **k: act(world(app, **k), "talk").player_needs["fun"] - 40   # noqa: E731
    assert fun(temper="cheerful", affinity=40) > fun(temper="cheerful") > fun(temper="grumpy") >= 1
    assert fun(mood=-20) == 1                                     # a gloomy person doesn't lift you much


def test_a_grumpy_stranger_dodges_a_hug_a_cheerful_one_hugs_back(app):
    assert act(world(app, temper="grumpy", affinity=20), "gesture", gesture="hug").player_needs is None
    hug = act(world(app, temper="cheerful", affinity=20), "gesture", gesture="hug")
    assert hug.gesture == "hug" and hug.player_needs["fun"] > 40


def test_asking_for_food_through_the_page(app):
    c = app.test_client()
    c.post("/register", data={"username": "tess", "display_name": "Tess", "password": "secret1", "confirm": "secret1"})
    where = c.get("/api/people/bob").get_json()["location_id"]
    c.post("/api/player/move", json={"location_id": where})
    before = c.get("/api/me").get_json()["needs"]["hunger"]
    r = c.post("/api/messages", json={"text": "Bob, can I have some food?", "client_msg_id": str(uuid.uuid4())}).get_json()
    after = c.get("/api/me").get_json()["needs"]["hunger"]
    if "gave you" in str(r):
        assert after == before and r["got"][0]["id"] == "sandwich"     # it is in your backpack...
        c.post("/api/player/item", json={"item": "sandwich"})
        assert "sandwich" not in str(c.get("/api/me").get_json()["bag"])   # ...until you eat it
        c.post("/api/player/stop")
        again = c.post("/api/messages", json={"text": "Bob, can I have some food?",
                                              "client_msg_id": str(uuid.uuid4())}).get_json()
        assert "said no" in str(again)            # full now, and Bob already shared
    else:                                                       # this town's Bob would not: still a clear no
        assert "said no" in str(r) and after >= before


def test_getting_close_takes_days_not_an_afternoon(app):
    c = app.test_client()
    c.post("/register", data={"username": "tess", "display_name": "Tess", "password": "secret1", "confirm": "secret1"})
    where = c.get("/api/people/bob").get_json()["location_id"]
    c.post("/api/player/move", json={"location_id": where})
    for _ in range(12):                                         # chat all morning
        r = c.post("/api/messages", json={"text": "Hi Bob, how are you?", "client_msg_id": str(uuid.uuid4())})
    aff = {x.from_id: x.affinity for x in app.extensions["repo"].list_relationships()}
    assert 0 < aff["bob"] <= 5, r.get_json()
