"""The in-memory repository with a file behind it, for playing on your own computer: accounts, towns,
friendships and logs are still there after the server restarts. Switched on by LOCAL_SAVE=<file>.

The file holds password hashes: keep it out of git (.local_save/ is ignored). One server per file."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from ..models import Relationship, User
from .memory_repo import MemoryRepository
from .packing import unpack_user

WAIT = 1.0               # seconds: many small saves become one write
KEEP_LOGS = 500          # per player


class LocalRepository(MemoryRepository):
    def open(self, path: str | Path) -> "LocalRepository":
        self.path = Path(path)
        self._lock = threading.Lock()
        self._timer = None
        self._rows: dict[str, dict] = {}             # username -> their save as it was last written
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self._rows = data["users"]
            self._users = {k: unpack_user(json.loads(json.dumps(v))) for k, v in self._rows.items()}
            self._logs = data["logs"]
            for r in data["relationships"]:
                super().save_relationship(Relationship(**r))
        return self

    def create_user(self, user: User) -> None:
        super().create_user(user)
        self.save_user(user)

    def save_user(self, user: User) -> None:
        super().save_user(user)
        self._rows[user.username] = json.loads(json.dumps(user.to_dict()))
        self._soon()

    def save_relationship(self, rel: Relationship) -> None:
        super().save_relationship(rel)
        self._soon()

    def add_logs(self, username: str, entries: list[dict]) -> None:
        super().add_logs(username, entries)
        self._soon()

    def clear_logs(self, username: str) -> None:
        super().clear_logs(username)
        self._soon()

    def _soon(self) -> None:
        with self._lock:
            if self._timer is None:
                self._timer = threading.Timer(WAIT, self.write)
                self._timer.daemon = True
                self._timer.start()

    def write(self) -> None:
        """Into a new file first, so a crash halfway never leaves a broken save."""
        with self._lock:
            self._timer = None
            data = {"users": dict(self._rows),
                    "relationships": [r.to_dict() for r in list(self._relationships.values()) if r.to_id.startswith("player:")],
                    "logs": {u: rows[-KEEP_LOGS:] for u, rows in list(self._logs.items())}}
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)
