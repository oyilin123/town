"""Long-term memory, saying hello first and voices (app/memory.py, app/voices.py, /api/greet)."""
import json
import uuid

import pytest

from app import brain, create_app, game, memory, voices


@pytest.fixture
def app():
    return create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "test", "SHARED_AI": "all",
                       "MIN_MESSAGE_INTERVAL": 0, "FIXED_GAME_TIME": "08:00", "GUEST_MESSAGES": 50})


def login(app):
    c = app.test_client()
    c.post("/register", data={"username": "tester", "display_name": "Tester",
                              "password": "secret1", "confirm": "secret1"})
    return c


def send(c, text):
    return c.post("/api/messages", json={"text": text, "client_msg_id": str(uuid.uuid4())}).get_json()


def meet(c, npc_id):
    where = c.get(f"/api/people/{npc_id}").get_json()["location_id"]
    c.post("/api/player/move", json={"location_id": where})


# ---------------------------------------------------------------- memory
def test_notes_keep_the_newest_and_the_important_ones():
    store = {}
    store = memory.add(store, "alice", 1, "08:00", {"kind": "gift", "item": "syrup", "text": "They gave me syrup."})
    for i in range(60):
        store = memory.add(store, "alice", 2, "09:00", {"kind": "talk", "text": f"chat {i}"})
    notes = store["alice"]
    assert len(notes) == memory.MAX_NOTES
    assert notes[0]["k"] == "gift"                         # the gift is never forgotten
    assert notes[-1]["x"] == "chat 59"                     # nor what just happened


def test_a_gift_is_remembered_and_reaches_the_prompt(app):
    c = login(app)
    meet(c, "alice")
    send(c, "give Alice some maple syrup")
    mems = json.dumps(c.get("/api/people").get_json())    # nothing private leaks to the page
    assert "maple syrup" not in mems

    class Spy(brain.RuleBrain):
        seen = None

        def decide(self, text, world, target_id=None, memory=None, notes=None, remembers=None):
            Spy.seen = remembers
            return super().decide(text, world, target_id)
    app.extensions["brain"] = Spy()
    send(c, "hi Alice")
    assert any("maple syrup" in line for line in Spy.seen["alice"])


def test_the_prompt_shows_memories_of_people_who_are_here(app):
    from flask import g
    from app import api
    with app.test_request_context():
        g.user = None
        w = api.snapshot()
    w.player_location = w.npc_location("alice")
    text = brain.situation("hi", w, "alice", [], {}, {"alice": ["Day 1 08:00: They gave me syrup."],
                                                      "bob": ["Day 1 09:00: They were rude to me."]})
    assert "Alice (alice) remembers" in text and "syrup" in text
    assert ("Bob (bob) remembers" in text) == (w.npc_location("bob") == w.player_location)


# ---------------------------------------------------------------- saying hello first
def test_someone_who_likes_you_says_hello_first_but_not_twice(app, monkeypatch):
    c = login(app)
    meet(c, "alice")
    assert c.post("/api/greet", json={}).get_json()["greeting"] is None      # a stranger waits
    send(c, "give Alice some maple syrup")
    send(c, "give Alice some flowers")
    monkeypatch.setattr("app.api.GREET_EVERY", 0)
    assert c.post("/api/greet", json={}).get_json()["greeting"] is None      # you were just talking
    monkeypatch.setattr("app.memory.TALKED_GAP", 0)
    gr = c.post("/api/greet", json={}).get_json()["greeting"]
    assert gr["speaker_id"] == "alice" and gr["text"] and gr["log"]["type"] == "npc_reply"
    assert c.post("/api/greet", json={}).get_json()["greeting"] is None      # not again so soon


def test_rule_greeting_remembers_a_gift_in_their_tone(app):
    from flask import g
    from app import api
    with app.test_request_context():
        g.user = None
        w = api.snapshot()
    store = memory.add({}, "alice", 1, "08:00", {"kind": "gift", "item": "maple syrup", "text": "x"})
    line, gesture = memory.rule_greeting(w, "alice", store)
    assert "maple syrup" in line and gesture


def test_the_model_writes_the_greeting():
    class Fake(brain.LLMBrain):
        name = "fake"

        def _raw(self, system, facts, user, schema):
            assert "remember" in user and schema["required"] == ["reply", "gesture"]
            return {"reply": "You again! Thanks for the syrup!", "gesture": "laugh"}

    app = create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "test", "SHARED_AI": "all",
                      "FIXED_GAME_TIME": "08:00"})
    from flask import g
    from app import api
    with app.test_request_context():
        g.user = None
        w = api.snapshot()
    assert Fake(None, "m").greet(w, "alice", {}) == ("You again! Thanks for the syrup!", "laugh")


# ---------------------------------------------------------------- voices
@pytest.mark.parametrize("appearance, gender, band", [
    ("25-year-old woman, ginger hair", "w", "young"),
    ("55-year-old man, bald", "m", "adult"),
    ("72-year-old woman, silver bun", "w", "old"),
])
def test_voice_follows_gender_and_age(appearance, gender, band):
    v = voices.voice_for("x", appearance)
    assert v in voices.VOICES and v.startswith(f"{gender}_{band}_")
    assert voices.voice_for("x", appearance) == v


def test_everyone_has_a_voice(app):
    for n in app.test_client().get("/api/people").get_json()["npcs"]:
        assert n["voice"] in voices.VOICES
