"""Temperaments, walking with the player and gestures (app/temper.py, app/game.py, app/brain.py)."""
import json
import uuid
from types import SimpleNamespace

import pytest

from app import brain, create_app, game, temper


@pytest.fixture
def app():
    return create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "test", "SHARED_AI": "all",
                       "MIN_MESSAGE_INTERVAL": 0, "FIXED_GAME_TIME": "08:00", "GUEST_MESSAGES": 50})


@pytest.fixture
def client(app):
    c = app.test_client()
    c.post("/register", data={"username": "tester", "display_name": "Tester",
                              "password": "secret1", "confirm": "secret1"})
    return c


def send(c, text, **extra):
    return c.post("/api/messages", json={"text": text, "client_msg_id": str(uuid.uuid4()), **extra}).get_json()


def meet(c, npc_id):
    where = c.get(f"/api/people/{npc_id}").get_json()["location_id"]
    c.post("/api/player/move", json={"location_id": where})
    return where


def world_of(app):
    from flask import g
    from app import api
    with app.test_request_context():
        g.user = None                                   # a guest's town
        return api.snapshot()


# ---------------------------------------------------------------- 1. temperaments
def test_every_temperament_is_complete():
    for kind, t in temper.TEMPERS.items():
        assert t["label"] and t["tone"]
        assert set(t["gait"]) == {"speed", "bounce", "lean", "stride"}
        assert t["gestures"] and set(t["gestures"]) <= set(temper.GESTURES)
        for which in ("hi", "busy", "low", "yes", "no"):
            assert temper.line(kind, which, doing="baking")
    assert set(temper.PAIR_GESTURES) == {"hug", "handshake", "high_five"}


def test_temperaments_are_random_but_stable_per_player():
    a = [temper.temper_of("p1", f"npc{i}") for i in range(40)]
    assert a == [temper.temper_of("p1", f"npc{i}") for i in range(40)]      # the same every time
    assert set(a) <= set(temper.KINDS) and len(set(a)) >= 4                 # only a few kinds, all used
    b = [temper.temper_of("p2", f"npc{i}") for i in range(40)]
    assert a != b                                                            # another player, another town


def test_people_list_shows_temper_and_gait(client):
    for n in client.get("/api/people").get_json()["npcs"]:
        assert n["temper"] in temper.KINDS
        assert n["gait"] == temper.TEMPERS[n["temper"]]["gait"]
        assert n["with_you"] is None
    card = client.get("/api/people/alice").get_json()
    assert card["temper_label"] == temper.TEMPERS[card["temper"]]["label"]


# ---------------------------------------------------------------- 2. the keyword rules understand it
@pytest.mark.parametrize("text, kind", [
    ("Alice, follow me", "follow"),
    ("Alice 跟我走吧", "follow"),
    ("Alice, come with me to the park", "follow"),
    ("Alice, come here!", "come_here"),
    ("Alice you can go now", "stop_follow"),
    ("I hug Alice", "gesture"),
    ("*waves at Alice*", "gesture"),
])
def test_rule_brain_new_actions(app, text, kind):
    w = world_of(app)
    w.player_location = w.npc_location("alice")
    if kind == "stop_follow":
        w.company["alice"] = {"kind": "follow", "place": w.player_location, "until": 10 ** 9}
    action = game.validate_action(game.rule_brain(text, w), w)
    assert action["type"] == kind and action["target_id"] == "alice"


def test_unknown_gesture_is_rejected(app):
    w = world_of(app)
    with pytest.raises(game.InvalidAction):
        game.validate_action({"type": "gesture", "target_id": "alice", "params": {"gesture": "backflip"}}, w)


# ---------------------------------------------------------------- 3. the game decides
def test_willing_depends_on_fondness_work_and_sleep(app):
    w = world_of(app)
    w.player_location = w.npc_location("alice")            # 08:00: Alice is at work in the bakery
    w.affinity["alice"] = -50
    assert game.willing(w, "alice") == (False, "busy at work")
    w.affinity["alice"] = 100
    assert game.willing(w, "alice")[0]


def test_follow_and_stop(app):
    w = world_of(app)
    w.player_location = w.npc_location("alice")
    w.affinity["alice"] = 100
    act = {"type": "follow", "target_id": "alice", "params": {}}
    out = game.resolve(act, w)
    assert out.company["kind"] == "follow" and out.reply
    w.affinity["alice"] = -100
    no = game.resolve(act, w)
    assert no.company is None and no.reply          # they say no, in their own way
    w.company["alice"] = {"kind": "follow", "place": w.player_location, "until": 10 ** 9}
    w.player_location = "park"
    assert w.npc_location("alice") == "park"        # walking with you: wherever you are
    bye = game.resolve({"type": "stop_follow", "target_id": "alice", "params": {}}, w)
    assert bye.company == {"npc_id": "alice", "kind": "stop"}


def test_come_here_works_from_anywhere(app):
    w = world_of(app)
    w.player_location = "park"
    w.affinity["bob"] = 100
    out = game.resolve({"type": "come_here", "target_id": "bob", "params": {}}, w)
    assert out.company["kind"] == "come" and out.company["place"] == "park"


def test_hugs_need_fondness(app):
    w = world_of(app)
    w.player_location = w.npc_location("alice")
    hug = {"type": "gesture", "target_id": "alice", "params": {"gesture": "hug"}}
    w.affinity["alice"] = 0
    out = game.resolve(hug, w)
    assert out.player_gesture == "hug" and out.gesture != "hug"     # stepped back
    w.affinity["alice"] = 80
    out = game.resolve(hug, w)
    assert out.player_gesture == out.gesture == "hug"


def test_follow_over_the_api(client, monkeypatch):
    monkeypatch.setattr(game, "willing", lambda world, npc_id: (True, ""))
    meet(client, "alice")
    body = send(client, "Alice, follow me")
    assert body["company"]["kind"] == "follow" and body["action"]["type"] == "follow"
    client.post("/api/player/move", json={"location_id": "park"})
    alice = next(n for n in client.get("/api/people").get_json()["npcs"] if n["id"] == "alice")
    assert alice["with_you"] == "follow" and alice["location_id"] == "park"
    assert alice["activity"] == "Walking around with you"
    send(client, "Alice, you can go now")
    alice = next(n for n in client.get("/api/people").get_json()["npcs"] if n["id"] == "alice")
    assert alice["with_you"] is None


# ---------------------------------------------------------------- 4. the model's part
class FakeClaude:
    def __init__(self, answer):
        self.answer, self.calls = answer, []
        self.messages = self

    def with_options(self, **_):
        return self

    def create(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(stop_reason="end_turn",
                               content=[SimpleNamespace(type="text", text=json.dumps(self.answer))])


def answer(**kw):
    base = dict(flag="ok", action="ignore", target_id="", location_id="", go_to="", item="", function="",
                text="", reply="", narration="", mood_delta=0, gesture="", player_gesture="")
    return dict(base, **kw)


def llm_client(fake):
    app = create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "test", "SHARED_AI": "all",
                      "MIN_MESSAGE_INTERVAL": 0, "FIXED_GAME_TIME": "08:00", "GUEST_MESSAGES": 50})
    app.extensions["brain"] = brain.ClaudeBrain(fake)
    c = app.test_client()
    c.post("/register", data={"username": "tester", "display_name": "Tester",
                              "password": "secret1", "confirm": "secret1"})
    return c


def test_schema_and_prompt_carry_gestures_and_temper():
    s = brain._schema()
    assert "gesture" in s["required"] and "player_gesture" in s["required"]
    assert set(s["properties"]["gesture"]["enum"]) == {""} | set(temper.ALL_GESTURES)


def test_the_model_picks_a_gesture(monkeypatch):
    fake = FakeClaude(answer(action="talk", target_id="alice", reply="Morning!", gesture="wave"))
    c = llm_client(fake)
    meet(c, "alice")
    body = send(c, "morning Alice")
    assert body["gesture"] == "wave"
    prompt = json.dumps(fake.calls[-1]["messages"]) + json.dumps(fake.calls[-1].get("system", ""))
    assert "TEMPERAMENT" in prompt.upper()


def test_a_refused_follow_keeps_the_games_answer(monkeypatch):
    monkeypatch.setattr(game, "willing", lambda world, npc_id: (False, "busy at work"))
    fake = FakeClaude(answer(action="follow", target_id="alice", reply="Sure, let's go!", gesture="cheer"))
    c = llm_client(fake)
    meet(c, "alice")
    body = send(c, "Alice, follow me")
    assert body["company"] is None
    assert body["reply"]["text"] != "Sure, let's go!"      # the model can't make them come along


# ---------------------------------------------------------------- opening up
def _words(kind, affinity, **k):
    import re
    return tuple(map(int, re.search(r"(\d+)-(\d+) words", temper.manner(kind, affinity, **k)).groups()))


def test_everyone_says_more_the_better_they_know_you_each_in_their_own_way():
    for kind in temper.KINDS:
        steps = [_words(kind, a) for a in (0, 20, 45, 80)]
        assert all(a[0] < b[0] and a[1] < b[1] for a, b in zip(steps, steps[1:])), kind
        assert _words(kind, 5, together=True) == steps[3] and _words(kind, 80, mood=-50)[1] < steps[3][1]
        assert _words(kind, -40)[1] <= 8                       # nobody chats with someone they can't stand
        assert len({temper.manner(kind, a) for a in (0, 20, 45, 80)}) == 4
    # a shy stranger hardly speaks, but opens up the most; a grumpy friend never talks much
    assert _words("shy", 0)[1] < _words("cheerful", 0)[0]
    assert _words("shy", 80)[1] > 1.5 * _words("grumpy", 80)[1]


def test_the_model_is_told_how_well_they_know_you_and_the_rules_follow_it_too():
    from app.models import NPC, Location
    npc = NPC("bob", "Bob", "kind", "Farmer", 60, "farm", "", home="farm")
    def world(aff):
        return game.World(locations={"farm": Location("farm", "Farm", "", "", 0, 0, type="farm")}, npcs={"bob": npc}, game_time="10:00",
                          player_location="farm", affinity={"bob": aff}, tempers={"bob": "shy"})
    assert "talks to the player as: stranger" in brain.situation("hi", world(0), "bob", [], {})
    assert "talks to the player as: close" in brain.situation("hi", world(80), "bob", [], {})
    said = [game.resolve({"type": "talk", "target_id": "bob", "params": {}}, world(a)).reply["text"] for a in (0, 80)]
    assert len(said[0]) < 10 < 60 < len(said[1])


def test_a_long_reply_ends_with_a_whole_sentence():
    said = brain.clean_reply("This is a sentence of mine. " * 40)
    assert len(said) <= brain.MAX_REPLY and said.endswith("mine.")


def test_a_refusal_is_in_their_own_words_but_never_sounds_like_a_yes():
    for yes in ("Yes! A thousand times yes!", "Of course I will.", "我愿意！", "好啊，亲爱的。", "Oh, I'd love to!"):
        assert brain._accepts(yes), yes
    for no in ("我不愿意。", "我现在还不能答应你。", "Um... what? No...", "I must decline your offer.", "别逗了，咱们才认识多久？", ""):
        assert not brain._accepts(no), no


def test_the_answer_is_in_the_language_of_the_message():
    assert "in Chinese" in brain._language("嫁给我吧 Victor") and "in Chinese" not in brain._language("Hi Victor")
    assert "in Chinese" not in brain._language("元気ですか、今日は")
