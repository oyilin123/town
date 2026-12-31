"""AUTO_LOGIN: local testing only. Open the page and you are that player, no login step."""
from app import create_app


def _app(**cfg):
    base = {"TESTING": True, "SECRET_KEY": "t", "REPO_BACKEND": "memory", "LLM_PROVIDER": "",
            "ADMIN_USERS": "admin", "SHARED_AI": "all"}
    base.update(cfg)
    return create_app(base)


def test_auto_login_makes_you_the_admin_at_once():
    c = _app(AUTO_LOGIN="admin").test_client()
    me = c.get("/api/me").get_json()
    assert me["username"] == "admin" and me["admin"] is True


def test_logging_out_stays_out_so_you_can_switch():
    c = _app(AUTO_LOGIN="admin").test_client()
    c.get("/api/me")
    c.post("/logout")
    assert c.get("/api/me").get_json()["guest"] is True


def test_off_by_default():
    c = _app().test_client()
    assert c.get("/api/me").get_json()["guest"] is True


def test_never_with_the_cloud_database():
    from app import auth
    app = _app(AUTO_LOGIN="admin")
    app.config["REPO_BACKEND"] = "firestore"
    with app.test_request_context("/"):
        assert auth._auto_login() is None


def test_an_old_cookie_for_a_wiped_account_still_gets_you_in():
    c = _app(AUTO_LOGIN="admin").test_client()
    with c.session_transaction() as s:
        s["username"] = "gone_after_restart"
    assert c.get("/api/me").get_json()["username"] == "admin"


def test_two_first_requests_at_once():
    from concurrent.futures import ThreadPoolExecutor
    app = _app(AUTO_LOGIN="admin")
    with ThreadPoolExecutor(6) as ex:
        assert set(ex.map(lambda _: app.test_client().get("/api/me").status_code, range(6))) == {200}
