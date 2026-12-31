"""Entry point for App Engine (gunicorn main:app) and local runs."""
import os

from app import create_app

# on your own computer the towns are kept in a file (the memory backend; App Engine uses Firestore)
os.environ.setdefault("LOCAL_SAVE", os.path.join(os.path.dirname(os.path.abspath(__file__)), ".local_save", "saves.json"))

app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8080, debug=True)
