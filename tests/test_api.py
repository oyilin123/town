"""Tests for the JSON API in docs/api.md (app/api.py) and the game rules (app/game.py)."""
import uuid

import pytest

from app import create_app
from app import game


@pytest.fixture
def app():
    return create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "test",
                       "MIN_MESSAGE_INTERVAL": 0, "FIXED_GAME_TIME": "08:00",
                       "ADMIN_USERS": {"boss"}})


@pytest.fixture
def client(app):
    return app.test_client()


def register(client, username="tester", password="secret1"):
    return client.post("/register", data={"username": username, "display_name": "Tester",
                                          "password": password, "confirm": password})


def go_to_npc(client, npc_id):
    """Walk to where someone is right now: you can only talk to people who are here."""
    where = client.get(f"/api/people/{npc_id}").get_json()["location_id"]
    client.post("/api/player/move", json={"location_id": where})


def send(client, text, **extra):
    body = {"text": text, "client_msg_id": str(uuid.uuid4()), **extra}
    return client.post("/api/messages", json=body)


# ---------------------------------------------------------------- §1 me / guest
def test_guest_me(client):
    me = client.get("/api/me").get_json()
    assert me["guest"] is True and me["username"] is None and me["id"].startswith("guest:")
    assert me["guest_messages_left"] == 3 and me["points"] == 0


def test_village_open_to_guests(client):
    assert client.get("/village").status_code == 200
    assert client.get("/").headers["Location"].endswith("/village")


def test_guest_limit_then_login_required(client):
    go_to_npc(client, "alice")
    for left in (2, 1, 0):
        res = send(client, "hi Alice")
        assert res.status_code == 201 and res.get_json()["guest_messages_left"] == left
    res = send(client, "hi Alice")
    assert res.status_code == 401 and res.get_json()["error"]["code"] == "login_required"
    # guest log is kept in the session and readable
    entries = client.get("/api/logs").get_json()["entries"]
    assert len(entries) == 9 and entries[0]["type"] == "npc_reply"


def test_guest_does_not_change_shared_world(client, app):
    before = {n.id: n.mood for n in app.extensions["repo"].list_npcs()}
    send(client, "give Alice maple syrup")
    after = {n.id: n.mood for n in app.extensions["repo"].list_npcs()}
    assert before == after


def test_logged_in_me(client):
    register(client)
    me = client.get("/api/me").get_json()
    assert me.pop("needs") == {"hunger": 20, "energy": 85, "health": 100, "fun": 70, "hygiene": 80, "social": 60,
                               "sick": False, "icons": []}
    assert me.pop("money") == 60 and {i["id"] for i in me.pop("bag")} == {"bread", "maple_syrup"}
    assert me.pop("auto") is True and me.pop("partner") is None and me.pop("birthday")["year"] == 28 and me.pop("bag_size")
    assert me == {"id": "player:tester", "username": "tester", "display_name": "Tester",
                  "guest": False, "points": 0, "current_location": "player_home",
                  "guest_messages_left": None, "admin": False, "saved_at": "", "busy": None, "game_over": None, "ai": "rules",
                  "game_time": "08:00", "game_day": 0, "game_speed": 0,
                  "speeds": list(game.SPEEDS)}


# ---------------------------------------------------------------- §2 map
def test_map(client):
    m = client.get("/api/map").get_json()
    assert m["width"] == 2400 and m["height"] == 1500 and m["version"] == 1
    assert len(m["locations"]) >= 30 and all(l["visible"] for l in m["locations"])
    assert m["roads"] and m["spawn"]["location_id"] == "player_home"
    assert {"water", "districts", "lots", "decorations", "nav"} <= m.keys()
    nav = m["nav"]
    assert set(nav["doors"]) == {l["id"] for l in m["locations"]}
    assert all(a in nav["nodes"] and b in nav["nodes"] for a, b in nav["edges"])
    assert client.get("/api/map?version=1").status_code == 304


def test_moved_building_is_still_walkable(client):
    """Moving a building (or adding one) needs no road edits: its door joins the nearest road."""
    register(client, "boss")
    assert client.patch("/api/map/objects/lot_test", json={"x": 1}).status_code == 404
    assert client.patch("/api/map/objects/chapel", json={"x": 60, "y": 1190}).status_code == 200
    from app.townmap import shortest_path
    nav = client.get("/api/map").get_json()["nav"]
    assert shortest_path(nav, nav["doors"]["player_home"], nav["doors"]["chapel"])


def test_nav_tolerates_old_rectangle_roads():
    from app.townmap import build_nav
    nav = build_nav({"roads": [{"x": 0, "y": 300, "width": 2000, "height": 60}]},
                    [{"id": "a", "x": 0, "y": 0, "width": 10, "height": 10}])
    assert nav["doors"] == {"a": "door:a"} and nav["edges"] == []


def test_people_have_anim(client):
    npcs = client.get("/api/people").get_json()["npcs"]
    assert all(n["anim"] for n in npcs)


# ---------------------------------------------------------------- §3 people
def test_people_follow_schedule(client):
    data = client.get("/api/people").get_json()
    assert data["game_time"] == "08:00"
    alice = next(n for n in data["npcs"] if n["id"] == "alice")
    assert alice["location_id"] == "bakery" and alice["activity"] == "Baking and opening the shop"
    assert data["player"]["location_id"] == "player_home"
    detail = client.get("/api/people/alice").get_json()
    assert detail["name"] == "Alice" and detail["background"] == ""
    hidden = {"schedule", "backstory", "likes", "dislikes", "personality", "traits", "affinity"}
    assert not hidden & set(detail), "private character data leaked"
    assert client.get("/api/people/nobody").status_code == 404


# ---------------------------------------------------------------- §4 messages
def test_gift_walks_over_and_scores(client, app):
    register(client)
    res = send(client, "go to the bakery and give Alice some maple syrup")
    assert res.status_code == 201
    d = res.get_json()
    assert d["action"] == {"type": "gift", "actor_id": "player:tester", "target_id": "alice",
                           "params": {"item": "maple syrup", "go_to": "bakery"}}
    assert d["changes"]["player"]["location_id"] == "bakery"
    assert d["changes"]["player"]["points_delta"] == 5 and d["changes"]["player"]["points"] == 5
    assert d["changes"]["npcs"][0]["affinity_delta"] == 5            # a liked gift is worth 8, but nobody warms up more than 5 a day
    assert d["reply"]["speaker_id"] == "alice" and "maple syrup" in d["reply"]["text"]
    assert [e["type"] for e in d["log"]] == ["player_command", "action", "npc_reply"]
    assert d["world_version"] == 2
    # saved in this player's own save: points, place, Alice's mood; plus relationship and logs
    r = app.extensions["repo"]
    assert r.get_user("tester").points == 5 and r.get_user("tester").current_location == "bakery"
    assert r.get_user("tester").moods == {"alice": 70}
    assert next(n for n in r.list_npcs() if n.id == "alice").mood == 60   # the shared town is untouched
    assert r.list_relationships() and any(x.affinity == 5 for x in r.list_relationships() if x.from_id == "alice")
    assert client.get("/api/me").get_json()["points"] == 5


def test_move_and_ignore(client):
    register(client)
    d = send(client, "walk to the library").get_json()
    assert d["action"]["type"] == "move" and d["changes"]["player"]["location_id"] == "library"
    assert d["reply"] is None
    d = send(client, "what a nice day").get_json()      # nobody named, nobody in the library at 08:00
    assert d["action"]["type"] == "ignore"


def test_brain_names_win_over_places(app):
    r = app.extensions["repo"]
    w = game.World(locations={l.id: l for l in r.list_locations()},
                   npcs={n.id: n for n in r.list_npcs()},
                   game_time="08:00", player_location="player_home")
    a = game.rule_brain("Go to the cafe and chat with Bob", w)
    assert a["type"] == "talk" and a["target_id"] == "bob"
    a = game.rule_brain("go see Alice's house", w)
    assert a == {"type": "move", "target_id": None, "params": {"location_id": "alice_home"}}
    assert game.rule_brain("go home", w)["params"]["location_id"] == "player_home"
    assert game.rule_brain("head to the square", w)["params"]["location_id"] == "square"
    # chosen target in the dropdown + a place = still just walk there
    assert game.rule_brain("go to the library", w, target_id="carol")["type"] == "move"
    # "go" must be a whole word: "good" is not a move
    assert game.rule_brain("good morning Bob", w)["type"] == "talk"
    # flowers are not "wilted flowers"
    g = game.rule_brain("give Ivy flowers", w)
    g["params"]["go_to"] = w.npc_location("ivy")
    assert game.resolve(game.validate_action(g, w), w).npc_changes[0]["affinity_delta"] > 0


def test_talk_party_grudge(client):
    register(client)
    go_to_npc(client, "bob")
    assert send(client, "Good morning Bob").get_json()["action"]["type"] == "talk"
    go_to_npc(client, "jack")
    d = send(client, "invite Jack to a party at the square").get_json()
    assert d["action"]["type"] == "invite_party" and "said yes" in d["log"][1]["text"]
    go_to_npc(client, "carol")
    d = send(client, "Carol you are so stupid").get_json()
    assert d["action"]["type"] == "hold_grudge" and d["changes"]["npcs"][0]["affinity_delta"] == -20


def test_message_validation(client):
    register(client)
    assert send(client, "   ").status_code == 400
    assert send(client, "x" * 501).status_code == 400
    assert client.post("/api/messages", json={"text": "hi"}).status_code == 400   # no client_msg_id
    assert send(client, "hi", target_id="ghost").status_code == 400


def test_retry_is_not_run_twice(client, app):
    register(client)
    body = {"text": "go to the bakery and give Alice maple syrup", "client_msg_id": "same-id"}
    first = client.post("/api/messages", json=body).get_json()
    second = client.post("/api/messages", json=body).get_json()
    assert first == second
    assert app.extensions["repo"].get_user("tester").points == 5


def test_too_fast(app):
    app.config["MIN_MESSAGE_INTERVAL"] = 60
    c = app.test_client()
    register(c)
    assert send(c, "hi Bob").status_code == 201
    res = send(c, "hi Bob")
    assert res.status_code == 429 and res.get_json()["error"]["code"] == "too_fast"


def test_you_can_only_talk_to_people_who_are_here(client, app):
    register(client)
    d = send(client, "give Alice maple syrup").get_json()          # you are at home, Alice is at the bakery
    assert d["reply"] is None and d["changes"]["npcs"] == []
    assert "Alice isn't here" in d["log"][1]["text"] and "the Bakery" in d["log"][1]["text"]
    assert d["changes"]["player"]["location_id"] == "player_home"   # nobody walked anywhere
    assert app.extensions["repo"].get_user("tester").moods == {}
    d = send(client, "go to the bakery and give Alice maple syrup").get_json()
    assert d["reply"]["speaker_id"] == "alice" and d["changes"]["player"]["location_id"] == "bakery"
    d = send(client, "go to the library and say hi to Alice").get_json()   # wrong place
    assert d["reply"] is None and d["changes"]["player"]["location_id"] == "library"


# ---------------------------------------------------------------- §5 logs
def test_logs_paging_and_privacy(client):
    register(client, "alice1")
    go_to_npc(client, "bob")
    for i in range(3):
        send(client, f"hi Bob, number {i}")
    page1 = client.get("/api/logs?limit=4").get_json()
    assert len(page1["entries"]) == 4 and page1["next_before"]
    ids = [e["id"] for e in page1["entries"]]
    assert ids == sorted(ids, reverse=True)
    page2 = client.get(f"/api/logs?limit=50&before={page1['next_before']}").get_json()
    assert len(page2["entries"]) == 5 and page2["next_before"] is None
    assert client.get("/api/logs?limit=0").status_code == 400
    client.post("/logout")
    register(client, "bob1")
    assert client.get("/api/logs").get_json()["entries"] == []


# ---------------------------------------------------------------- §6 map changes
def test_player_move(client):
    d = client.post("/api/player/move", json={"location_id": "cafe"}).get_json()
    assert d["changes"]["player"]["location_id"] == "cafe"
    assert client.get("/api/me").get_json()["current_location"] == "cafe"
    assert client.post("/api/player/move", json={"location_id": "moon"}).status_code == 400


def test_hiding_a_building_only_changes_your_own_town(client):
    assert client.patch("/api/map/objects/cafe", json={"visible": False}).status_code == 401
    register(client, "normal")
    res = client.patch("/api/map/objects/cafe", json={"visible": False})
    assert res.status_code == 200 and res.get_json()["object"]["visible"] is False
    cafe = next(l for l in client.get("/api/map").get_json()["locations"] if l["id"] == "cafe")
    assert cafe["visible"] is False
    # hidden places can't be walked to
    assert client.post("/api/player/move", json={"location_id": "cafe"}).status_code == 400
    # moving buildings is for admins; nonsense is refused
    assert client.patch("/api/map/objects/cafe", json={"x": 5}).status_code == 403
    assert client.patch("/api/map/objects/nope", json={"visible": True}).status_code == 404
    # someone else still has their cafe
    client.post("/logout")
    register(client, "boss")
    cafe = next(l for l in client.get("/api/map").get_json()["locations"] if l["id"] == "cafe")
    assert cafe["visible"] is True
    assert client.patch("/api/map/objects/cafe", json={"x": -99999}).status_code == 400


# ---------------------------------------------------------------- game rules
def test_validator_rejects_bad_llm_output(app):
    r = app.extensions["repo"]
    w = game.World(locations={l.id: l for l in r.list_locations()},
                   npcs={n.id: n for n in r.list_npcs()},
                   game_time="08:00", player_location="player_home")
    bad = [None, "move", {"type": "fly"}, {"type": "talk", "target_id": "ghost"},
           {"type": "move", "params": {"location_id": "moon"}},
           {"type": "gift", "target_id": "alice", "params": {"item": ""}},
           {"type": "gift", "target_id": "alice", "params": "flowers"}]
    for a in bad:
        with pytest.raises(game.InvalidAction):
            game.validate_action(a, w)
    ok = game.validate_action({"type": "move", "target_id": "alice", "extra": 1,
                               "params": {"location_id": "cafe", "evil": True}}, w)
    assert ok == {"type": "move", "target_id": None, "params": {"location_id": "cafe"}}


def test_clock():
    assert game.fmt_hhmm(game.game_minutes(0)) == "00:00"
    assert game.fmt_hhmm(game.game_minutes(8 * 60)) == "08:00"
    assert game.game_minutes(24 * 60 + 5) == 5
    a, b = game.new_id("l"), game.new_id("l")
    assert a < b


# ---------------------------------------------------------------- register page helpers
def test_username_check_and_auth_pages(client):
    assert client.get("/api/username?u=ab").get_json() == {"valid": False, "available": False}
    assert client.get("/api/username?u=newbie").get_json() == {"valid": True, "available": True}
    register(client, "newbie")
    assert client.get("/api/username?u=newbie").get_json()["available"] is False
    client.post("/logout")
    page = client.get("/register").data.decode()
    assert "Maple Creek" in page and "Did you hear?" in page      # town name + Bob's catchphrase
    assert "Welcome back" in client.get("/login").data.decode()


def test_write_a_background_in_chat(client):
    register(client)
    d = send(client, "Alice's background: she grew up on the farm with Dave").get_json()
    assert d["action"]["type"] == "describe" and d["action"]["target_id"] == "alice"
    assert d["action"]["params"]["text"] == "she grew up on the farm with Dave"
    assert d["changes"]["player"]["location_id"] == "player_home"      # no walking for this
    send(client, "Alice backstory - she wants to open a second shop")
    bg = client.get("/api/people/alice").get_json()["background"]
    assert bg == "she grew up on the farm with Dave she wants to open a second shop"
    # it is this player's own: another player does not see it
    client.get("/logout")
    register(client, "other")
    assert client.get("/api/people/alice").get_json()["background"] == ""


def test_every_building_has_an_inside_and_the_town_has_land_around_it(client):
    """Indoor places open a room picture when you walk in; open-air places a close-up scene
    (scripts/make_interiors_ai.py SCENES).
    The town is the middle of a 3 x 3 grid: /api/map sends the picture of the land around it."""
    rooms = {l.id: l.room for l in client.application.extensions["repo"].list_locations()}
    m = client.get("/api/map").get_json()
    assert m["outskirts_url"] and "map/outskirts.webp" in m["outskirts_url"]
    for loc in m["locations"]:
        if loc["indoor"]:               # a house of its own style (seed "room") or the place's own picture
            assert "interiors/" + (rooms.get(loc["id"]) or loc["id"]) + ".jpg" in loc["interior_url"], loc["id"]
        else:                       # open air: a close-up scene of its own (the pool, the fair ground...)
            assert "interiors/" + loc["id"] + ".jpg" in loc["interior_url"], loc["id"]
            assert "interiors/" + loc["id"] + "_walk.png" in loc["floor_url"], loc["id"]


def test_roads_are_sent_as_curves_and_people_have_walk_animations(client):
    """You walk only on roads, so the page needs their real curves; characters with a walk
    sheet move with it, and rooms with a floor grid keep people off the furniture."""
    m = client.get("/api/map").get_json()
    assert all(len(r["path"]) > 1 for r in m["roads"])
    assert any(l["floor_url"] for l in m["locations"])
    people = client.get("/api/people").get_json()
    assert all("walk_url" in n for n in people["npcs"]) and "walk_url" in people["player"]


def test_you_can_stop_someone_on_the_street_for_a_chat(client, app):
    register(client)
    res = client.post("/api/messages", json={"text": "give Alice maple syrup", "client_msg_id": "street-1",
                                             "nearby": ["alice", "nobody_such", 5]})
    d = res.get_json()
    assert res.status_code == 201
    assert d["reply"]["speaker_id"] == "alice"                    # she is right next to you on the road
    assert d["changes"]["player"]["location_id"] == "player_home"  # you did not go anywhere


def test_nearby_must_be_a_list(client):
    register(client)
    res = client.post("/api/messages", json={"text": "hi Alice", "client_msg_id": "street-2", "nearby": "alice"})
    assert res.status_code == 201 and res.get_json()["reply"] is None


def test_the_person_you_stopped_answers_before_the_people_inside(client, app):
    register(client)
    send(client, "go to the bakery")                                # Alice is in there
    app.config["MIN_MESSAGE_INTERVAL"] = 0
    d = send(client, "hello there!", nearby=["henry"]).get_json()   # Henry walks by the door
    assert d["reply"]["speaker_id"] == "henry"
    d = send(client, "hello there!", nearby=["henry"], target_id="alice").get_json()   # her card is open
    assert d["reply"]["speaker_id"] == "alice"


# ---------------------------------------------------------------- you can walk while the AI thinks
def test_walking_through_a_door_does_not_wait_for_the_ai(app):
    """Someone takes seconds to answer: meanwhile the player walks into the library at once, and the
    answer, when it comes, does not pull them back."""
    import threading
    import time
    from app import brain

    started, go = threading.Event(), threading.Event()

    class Slow(brain.RuleBrain):
        def decide(self, *a, **k):
            started.set()
            assert go.wait(10)
            return super().decide(*a, **k)

    a, b = app.test_client(), app.test_client()
    register(a)
    with a.session_transaction() as s:
        name = s["username"]
    with b.session_transaction() as s:
        s["username"] = name
    app.config["SHARED_AI"] = "all"
    app.extensions["brain"] = Slow()
    a.post("/api/player/move", json={"location_id": "bakery"})
    out = {}
    t = threading.Thread(target=lambda: out.update(r=a.post("/api/messages", json={"text": "hello Alice", "client_msg_id": "m-slow", "target_id": "alice"})))
    t.start()
    assert started.wait(10)
    t0 = time.time()
    r = b.post("/api/player/move", json={"location_id": "square"})
    assert r.status_code == 200 and time.time() - t0 < 3
    go.set()
    t.join(10)
    assert out["r"].status_code == 201
    assert out["r"].get_json()["changes"]["player"]["location_id"] == "square"
    assert b.get("/api/people").get_json()["player"]["location_id"] == "square"


def test_words_that_name_nobody_are_for_who_stands_beside_you(app):
    c = app.test_client()
    register(c)
    c.post("/api/player/move", json={"location_id": "bakery"})
    here = [n["id"] for n in c.get("/api/people").get_json()["npcs"] if n["location_id"] == "bakery"]
    r = c.post("/api/messages", json={"text": "hello there!", "client_msg_id": "b1", "beside": ["nobody", here[-1]], "doing": {here[-1]: "guitar", "x": 1}})
    assert r.status_code == 201 and r.get_json()["reply"]["speaker_id"] == here[-1]


def test_you_do_not_cut_into_a_conversation(app):
    c = app.test_client()
    register(c)
    c.post("/api/player/move", json={"location_id": "bakery"})
    here = [n["id"] for n in c.get("/api/people").get_json()["npcs"] if n["location_id"] == "bakery"]
    who = here[0]
    r = c.post("/api/messages", json={"text": "hello", "target_id": who, "client_msg_id": "t1", "talking": [who, "bob"]})
    assert r.status_code == 409 and r.get_json()["error"]["code"] == "in_conversation"
    import time
    time.sleep(app.config["MIN_MESSAGE_INTERVAL"])
    assert c.post("/api/messages", json={"text": "hello", "target_id": who, "client_msg_id": "t2"}).status_code == 201
