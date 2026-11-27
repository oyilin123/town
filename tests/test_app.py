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
    assert {l["id"] for l in data["locations"]} >= {"square", "bakery"}
    assert all(n["avatar_url"].startswith("/static/assets/npcs/") for n in data["npcs"])
    assert data["map"]["background_url"].endswith("map/village.png")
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
