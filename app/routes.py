from flask import Blueprint, current_app, g, jsonify, redirect, render_template, url_for

from .auth import login_required

bp = Blueprint("main", __name__)


def repo():
    return current_app.extensions["repo"]


@bp.route("/")
def index():
    return redirect(url_for("main.village") if g.user else url_for("auth.login"))


@bp.route("/village")
@login_required
def village():
    return render_template("village.html")


@bp.route("/api/world")
@login_required
def world():
    """Everything the front end needs to draw the map.
    Image URLs come straight from the database columns."""
    r = repo()
    return jsonify(
        map=r.get_map_settings(),
        locations=[l.to_dict() for l in r.list_locations()],
        npcs=[n.to_dict() for n in r.list_npcs()],
        player={"username": g.user.username,
                "display_name": g.user.display_name,
                "current_location": g.user.current_location},
    )


@bp.route("/healthz")
def healthz():
    return "ok"
