"""Whose AI talks: the player's own key, the town's AI (admins only by default), or the rules."""
from app import brain, create_app


class Spy:
    """A stand-in AI: answers like the rules, counts its calls."""
    name = "spy"

    def __init__(self):
        self.calls = 0

    def decide(self, *a, **k):
        self.calls += 1
        return brain.RuleBrain().decide(*a, **k)


def make(shared="admins"):
    app = create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "test", "SHARED_AI": shared,
                      "MIN_MESSAGE_INTERVAL": 0, "FIXED_GAME_TIME": "08:00", "GUEST_MESSAGES": 50,
                      "ADMIN_USERS": {"boss"}})
    town = app.extensions["brain"] = Spy()
    return app, town


def register(c, name):
    c.post("/register", data={"username": name, "display_name": name, "password": "secret1", "confirm": "secret1"})


def say(c, headers=None):
    return c.post("/api/messages", json={"text": "Hello Alice", "client_msg_id": "x" + str(id(headers))},
                  headers=headers or {})


def test_players_do_not_use_the_towns_ai(monkeypatch):
    app, town = make()
    c = app.test_client()
    register(c, "anna")
    say(c)
    assert town.calls == 0                                       # the owner does not pay for them
    assert c.get("/api/me").get_json()["ai"] == "rules"


def test_the_admin_uses_the_towns_ai():
    app, town = make()
    c = app.test_client()
    register(c, "boss")
    say(c)
    assert town.calls == 1 and c.get("/api/me").get_json()["ai"] == "shared"


def test_a_players_own_key_is_used_and_not_kept(monkeypatch):
    app, town = make()
    own = Spy()
    seen = []
    monkeypatch.setattr(brain, "player_brain", lambda prov, key, config=None: (seen.append((prov, key)), own)[1]
                        if key else None)
    c = app.test_client()
    register(c, "anna")
    key = {"X-AI-Key": "k" * 30, "X-AI-Provider": "gemini"}
    say(c, key)
    assert own.calls == 1 and town.calls == 0 and seen[-1] == ("gemini", "k" * 30)
    assert c.get("/api/me", headers=key).get_json()["ai"] == "own"
    assert "k" * 30 not in str(app.extensions["repo"].__dict__)   # nothing about the key is saved


def test_everyone_can_share_the_towns_ai_when_the_owner_says_so():
    app, town = make("all")
    c = app.test_client()
    say(c)                                                       # even a guest
    assert town.calls == 1


def test_a_key_that_is_not_a_key_is_refused():
    assert brain.player_brain("gemini", "short") is None
    assert brain.player_brain("gpt", "x" * 40) is None
    assert brain.player_brain("gemini", "with space " + "x" * 30) is None
    c = make()[0].test_client()
    r = c.post("/api/ai/check", headers={"X-AI-Key": "nope"}).get_json()
    assert r["ok"] is False and r["error"]
