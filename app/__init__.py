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
        GCP_PROJECT=os.environ.get("GCP_PROJECT"),
        FIRESTORE_DATABASE=os.environ.get("FIRESTORE_DATABASE") or None,
        GCS_BUCKET=os.environ.get("GCS_BUCKET"),
    )
    if test_config:
        app.config.update(test_config)

    app.extensions["repo"] = make_repository(app.config)

    from .auth import bp as auth_bp
    from .routes import bp as main_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    return app
