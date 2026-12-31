"""Flask application factory.

Layers (see dev-approach.html):
    web (routes, templates, JS)  ->  repository interface  ->  memory / Firestore
"""
import os
import secrets
from pathlib import Path

from flask import Flask

from .repository import make_repository

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader so we don't need an extra dependency."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def create_app(test_config: dict | None = None) -> Flask:
    _load_dotenv(ROOT / ".env")

    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(16),
        REPO_BACKEND=os.environ.get("REPO_BACKEND", "memory"),
        # memory backend only: keep the saves in this file, so they survive a restart (one server per file)
        LOCAL_SAVE=None if (test_config or {}).get("TESTING") else os.environ.get("LOCAL_SAVE") or None,
        GCP_PROJECT=os.environ.get("GCP_PROJECT"),
        FIRESTORE_DATABASE=os.environ.get("FIRESTORE_DATABASE") or None,
        GCS_BUCKET=os.environ.get("GCS_BUCKET"),
        # game / API settings (docs/api.md)
        GUEST_MESSAGES=int(os.environ.get("GUEST_MESSAGES", 3)),
        MIN_MESSAGE_INTERVAL=float(os.environ.get("MIN_MESSAGE_INTERVAL", 1.0)),
        GAME_SPEED=float(os.environ.get("GAME_SPEED", 1.0)),   # game minutes per real second
        FIXED_GAME_TIME=None,                                  # "HH:MM" to freeze the clock (tests)
        # the brain that reads players' messages (app/brain.py): rule | claude | claude-vertex
        LLM_PROVIDER=os.environ.get("LLM_PROVIDER", "rule"),
        LLM_MODEL=os.environ.get("LLM_MODEL") or None,
        LLM_EFFORT=os.environ.get("LLM_EFFORT") or None,
        LLM_REGION=os.environ.get("LLM_REGION") or None,
        # who may use the server's own AI (LLM_PROVIDER, billed to the owner): "admins" (default),
        # "all" or "none". Everyone else plays with the rules, or with their own key (X-AI-Key)
        SHARED_AI=os.environ.get("SHARED_AI", "admins"),
        # local testing: open the page already logged in as this player (memory database only)
        AUTO_LOGIN=os.environ.get("AUTO_LOGIN") or None,
        # god mode: ground the model's prompt in retrieved knowledge (app/rag.py); 0 = off
        GOD_RAG=os.environ.get("GOD_RAG", "1") not in ("0", "false", "off", ""),
        ADMIN_USERS={u.strip() for u in os.environ.get("ADMIN_USERS", "").split(",") if u.strip()},
    )
    if test_config:
        app.config.update(test_config)

    app.extensions["repo"] = make_repository(app.config)
    from .brain import make_brain
    app.extensions["brain"] = make_brain(app.config)
    from .rag import make_retriever
    app.extensions["god_rag"] = make_retriever(app.config, app.extensions["repo"].list_locations())

    from .api import bp as api_bp
    from .auth import bp as auth_bp
    from .routes import bp as main_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(api_bp)
    return app
