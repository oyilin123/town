import pytest

from app import create_app


@pytest.fixture
def client():
    app = create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "test"})
    return app.test_client()


def register(client, username="tester", password="secret1", confirm=None):
    return client.post("/register", data={
        "username": username, "display_name": "Tester",
        "password": password, "confirm": confirm or password,
    })


def test_world_requires_login(client):
    res = client.get("/api/world")
    assert res.status_code == 302 and "/login" in res.headers["Location"]


def test_register_then_world(client):
    res = register(client)
    assert res.status_code == 302 and res.headers["Location"].endswith("/village")
    data = client.get("/api/world").get_json()
    assert len(data["locations"]) >= 30 and {"square", "bakery", "player_home"} <= {l["id"] for l in data["locations"]}
    assert len(data["npcs"]) >= 10 and all(n["schedule"] and n["backstory"] for n in data["npcs"])
    assert data["player"]["current_location"] == "player_home"
    assert all(n["avatar_url"].startswith("/static/assets/npcs/") and "?v=" in n["avatar_url"] for n in data["npcs"])
    assert data["map"]["background_url"].split("?")[0].endswith("map/village.png")
    assert data["player"]["username"] == "tester"


def test_duplicate_and_bad_input(client):
    register(client)
    client.post("/logout")
    assert "已被占用".encode() in register(client).data
    assert "不一致".encode() in register(client, "other", "secret1", "secret2").data
    assert "至少 6 位".encode() in register(client, "other2", "123").data


def test_login_logout(client):
    register(client)
    client.post("/logout")
    assert "错误".encode() in client.post("/login", data={"username": "tester", "password": "nope"}).data
    res = client.post("/login", data={"username": "tester", "password": "secret1"})
    assert res.headers["Location"].endswith("/village")
    # open redirect is rejected
    client.post("/logout")
    res = client.post("/login?next=//evil.com",
                      data={"username": "tester", "password": "secret1"})
    assert res.headers["Location"].endswith("/village")


def test_password_is_hashed(client):
    register(client)
    user = client.application.extensions["repo"].get_user("tester")
    assert user.password_hash != "secret1"


def test_npc_location_at():
    from app.models import NPC
    n = NPC(id="x", name="X", personality="", occupation="", mood=0, current_location="a",
            avatar_url="", schedule=[{"time": "08:00", "location": "work", "activity": ""},
                                     {"time": "20:00", "location": "home", "activity": ""}])
    assert n.location_at("07:00") == "home"   # still home from last night
    assert n.location_at("12:00") == "work"
    assert n.location_at("21:00") == "home"


def test_add_npc_validation():
    import json, sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from add_npc import validate
    seed = json.loads((Path(__file__).resolve().parents[1] / "data" / "world_seed.json").read_text(encoding="utf-8"))
    good = json.loads((Path(__file__).resolve().parents[1] / "data" / "new_npcs" / "example.json").read_text(encoding="utf-8"))
    assert validate(good, seed) == []
    bad = dict(good, id="Bad Id", home="nowhere",
               schedule=[{"time": "9am", "location": "moon", "activity": "x"}],
               relationships=[{"to_id": "ghost", "affinity": 1}])
    errs = " | ".join(validate(bad, seed))
    for word in ("id must", "home", "bad time", "moon", "ghost"):
        assert word in errs
