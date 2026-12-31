"""Register / login / logout. Passwords are stored as salted hashes, never plain text."""
from __future__ import annotations

import re
from functools import wraps

from flask import (Blueprint, current_app, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from .game import catchphrase
from .models import User

bp = Blueprint("auth", __name__)

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,20}$")


def repo():
    return current_app.extensions["repo"]


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


@bp.before_app_request
def load_user():
    username = session.get("username")
    g.user = repo().get_user(username) if username else None
    if g.user is None and (name := _auto_login()):  # also when an old cookie names a wiped account
        g.user = repo().get_user(name)


def _auto_login() -> str | None:
    """Local testing only (AUTO_LOGIN=<name>, never with the cloud database): open the page and you
    are that player at once, no login. The account is made on first use with a random password."""
    name = current_app.config.get("AUTO_LOGIN")
    if not name or session.get("no_auto") or current_app.config.get("REPO_BACKEND") != "memory" or not USERNAME_RE.match(name):
        return None
    if not repo().get_user(name):
        import secrets
        try:
            repo().create_user(User(username=name, password_hash=generate_password_hash(secrets.token_urlsafe(24)),
                                    display_name=name.title()))
        except ValueError:                           # two first requests at once: the other one made it
            pass
    session["username"] = name
    return name


def auth_scene() -> dict:
    """Town art for the login / register pages: background, player sprite and a
    few residents who greet the newcomer (their catchphrases come from the database)."""
    r = repo()
    s = r.get_map_settings()
    npcs = [{"name": n.name, "occupation": n.occupation, "avatar_url": n.avatar_url,
             "catchphrase": catchphrase(n)} for n in r.list_npcs()]
    return {"scene": {"town": s.get("town_name", "Sim Village"),
                      "background_url": s.get("background_url"),
                      "player_avatar_url": s.get("player_avatar_url"),
                      "npcs": npcs}}


@bp.get("/api/username")
def username_available():
    """Live check on the register form: is this username valid and free?"""
    name = request.args.get("u", "").strip()
    valid = bool(USERNAME_RE.match(name))
    return jsonify(valid=valid, available=valid and repo().get_user(name) is None)


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        display_name = request.form.get("display_name", "").strip() or username
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")

        error = None
        if not USERNAME_RE.match(username):
            error = "Username must be 3-20 letters, digits or underscores."
        elif len(password) < 6:
            error = "Password must be at least 6 characters."
        elif password != confirm:
            error = "The two passwords do not match."
        elif repo().get_user(username):
            error = "That username is already taken."

        if error is None:
            try:
                repo().create_user(User(username=username,
                                        password_hash=generate_password_hash(password),
                                        display_name=display_name[:30]))
            except ValueError:
                error = "That username is already taken."
        if error is None:
            session.clear()
            session["username"] = username
            return redirect(url_for("main.village"))
        flash(error, "danger")
    return render_template("register.html", **auth_scene())


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = repo().get_user(username)
        if user and check_password_hash(user.password_hash, password):
            session.clear()
            session["username"] = username
            nxt = request.args.get("next", "")
            # only allow local redirects
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//")
                            else url_for("main.village"))
        flash("Wrong username or password.", "danger")
    return render_template("login.html", **auth_scene())


@bp.route("/logout", methods=["POST"])
def logout():
    """Log out. With ?switch=1 this is "switch account": log out and go straight
    back to the login page with a hint, so the user can sign in as someone else."""
    old = session.get("username")
    session.clear()
    session["no_auto"] = True  # AUTO_LOGIN: after logging out, stay out (so you can switch accounts)
    if request.args.get("switch") == "1":
        flash(f"Signed out of {old}. Log in to the account you want to switch to." if old else "Log in to the account you want to switch to.", "info")
    return redirect(url_for("auth.login"))
