from flask import Blueprint, current_app, g, jsonify, redirect, render_template, url_for

from .auth import login_required

bp = Blueprint("main", __name__)


def repo():
    return current_app.extensions["repo"]


@bp.route("/")
def index():
    return redirect(url_for("main.village"))


@bp.route("/village")
def village():
    """Open to guests too: they can look around and send a few messages (docs/api.md section 1)."""
    return render_template("village.html")


PUBLIC_NPC_FIELDS = ("id", "name", "occupation", "avatar_url", "home", "mood", "current_location")


@bp.route("/api/world")
@login_required
def world():
    """Old all-in-one endpoint, kept so nothing that still calls it breaks.
    The village page now uses /api/map + /api/people (app/api.py)."""
    r = repo()
    return jsonify(
        map=r.get_map_settings(),
        locations=[l.to_dict() for l in r.list_locations()],
        # schedule, backstory, likes and personality stay on the server
        npcs=[{k: v for k, v in n.to_dict().items() if k in PUBLIC_NPC_FIELDS} for n in r.list_npcs()],
        player={"username": g.user.username,
                "display_name": g.user.display_name,
                "current_location": g.user.current_location},
    )


@bp.route("/api/ping")           # what the page asks when the game did not answer (Google keeps /healthz to itself on App Engine)
@bp.route("/healthz")
def healthz():
    return "ok"
