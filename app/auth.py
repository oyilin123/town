"""Register / login / logout. Passwords are stored as salted hashes, never plain text."""
from __future__ import annotations

import re
from functools import wraps

from flask import (Blueprint, current_app, flash, g, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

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


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        display_name = request.form.get("display_name", "").strip() or username
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")

        error = None
        if not USERNAME_RE.match(username):
            error = "用户名需为 3–20 位字母、数字或下划线。"
        elif len(password) < 6:
            error = "密码至少 6 位。"
        elif password != confirm:
            error = "两次输入的密码不一致。"
        elif repo().get_user(username):
            error = "用户名已被占用。"

        if error is None:
            try:
                repo().create_user(User(username=username,
                                        password_hash=generate_password_hash(password),
                                        display_name=display_name[:30]))
            except ValueError:
                error = "用户名已被占用。"
        if error is None:
            session.clear()
            session["username"] = username
            return redirect(url_for("main.village"))
        flash(error, "danger")
    return render_template("register.html")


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
        flash("用户名或密码错误。", "danger")
    return render_template("login.html")


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
