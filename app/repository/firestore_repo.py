from __future__ import annotations

import threading
import time

import firebase_admin
from firebase_admin import firestore
from google.cloud.firestore_v1 import transactional
from google.cloud.firestore_v1.base_query import FieldFilter

from ..models import NPC, Location, Relationship, User
from .base import Repository
from .packing import pack_user, unpack_user

# Collection names (see docs/schema.md)
USERS = "users"
LOCATIONS = "locations"
NPCS = "npcs"
RELATIONSHIPS = "relationships"
SETTINGS = "settings"
LOGS = "logs"   # subcollection under each user


def get_client(project: str | None, database: str | None = None):
    """Credentials: `gcloud auth application-default login` (or a key file in
    GOOGLE_APPLICATION_CREDENTIALS) locally, the App Engine service account in prod.
    `database` picks a named Firestore database; None means "(default)"."""
    if not firebase_admin._apps:
        options = {"projectId": project} if project else None
        firebase_admin.initialize_app(options=options)
    return firestore.client(database_id=database) if database else firestore.client()


class FirestoreRepository(Repository):
    """The starting town is the same for everybody and every request needs it (about 200 documents), so it is
    kept in memory for KEEP seconds; what this server writes goes into the copy at once. app.yaml runs one
    instance (max_instances: 1); with more, another instance's change would show up to KEEP seconds late."""
    KEEP = 300

    def __init__(self, project: str | None, database: str | None = None):
        self.db = get_client(project, database)
        self._kept: dict[str, tuple[float, dict]] = {}
        self._lock = threading.RLock()

    def _all(self, what: str, make) -> dict:
        """The whole collection {document id: object}, from memory while it is fresh."""
        with self._lock:
            at, rows = self._kept.get(what, (0.0, {}))
            if not at or time.monotonic() - at > self.KEEP:
                rows = {d.id: make(d.to_dict()) for d in self.db.collection(what).stream()}
                self._kept[what] = (time.monotonic(), rows)
            return rows

    def _put(self, what: str, key: str, value, data: dict) -> None:
        with self._lock:
            self.db.collection(what).document(key).set(data)
            if what in self._kept:
                self._kept[what][1][key] = value

    def get_map_settings(self) -> dict:
        return dict(self._all(SETTINGS, dict).get("map") or {"width": 960, "height": 640})

    def get_user(self, username: str) -> User | None:
        doc = self.db.collection(USERS).document(username).get()
        return unpack_user(doc.to_dict()) if doc.exists else None

    def create_user(self, user: User) -> None:
        ref = self.db.collection(USERS).document(user.username)

        @transactional
        def _create(tx):
            if ref.get(transaction=tx).exists:
                raise ValueError("username taken")
            tx.set(ref, pack_user(user))

        _create(self.db.transaction())

    def list_locations(self) -> list[Location]:
        return list(self._all(LOCATIONS, lambda d: Location(**d)).values())

    def list_npcs(self) -> list[NPC]:
        return list(self._all(NPCS, lambda d: NPC(**d)).values())

    def list_relationships(self) -> list[Relationship]:
        return list(self._all(RELATIONSHIPS, lambda d: Relationship(**d)).values())

    def save_npc(self, npc: NPC) -> None:
        self._put(NPCS, npc.id, npc, npc.to_dict())

    def save_relationship(self, rel: Relationship) -> None:
        self._put(RELATIONSHIPS, rel.id, rel, rel.to_dict())

    def save_user(self, user: User) -> None:
        self.db.collection(USERS).document(user.username).set(pack_user(user))

    def save_location(self, loc: Location) -> None:
        self._put(LOCATIONS, loc.id, loc, loc.to_dict())

    # settings/state = {"map_version": n, "world_version": n}
    def get_versions(self) -> dict:
        data = self._all(SETTINGS, dict).get("state") or {}
        return {"map_version": data.get("map_version", 1),
                "world_version": data.get("world_version", 1)}

    def bump_version(self, key: str) -> int:
        ref = self.db.collection(SETTINGS).document("state")

        @transactional
        def _bump(tx):
            snap = ref.get(transaction=tx)
            value = (snap.to_dict() or {}).get(key, 1) + 1 if snap.exists else 2
            tx.set(ref, {key: value}, merge=True)
            return value

        value = _bump(self.db.transaction())
        with self._lock:
            if SETTINGS in self._kept:
                self._kept[SETTINGS][1].setdefault("state", {})[key] = value
        return value

    # Logs live in a subcollection users/<username>/logs, so "newest first for
    # one user" is a single-field query and needs no composite index.
    def add_logs(self, username: str, entries: list[dict]) -> None:
        batch = self.db.batch()
        col = self.db.collection(USERS).document(username).collection(LOGS)
        for e in entries:
            batch.set(col.document(e["id"]), e)
        batch.commit()

    def list_logs(self, username: str, limit: int, before: str | None = None) -> list[dict]:
        q = self.db.collection(USERS).document(username).collection(LOGS)
        if before:
            q = q.where(filter=FieldFilter("id", "<", before))
        q = q.order_by("id", direction=firestore.Query.DESCENDING).limit(limit)
        return [d.to_dict() for d in q.stream()]

    def clear_logs(self, username: str) -> None:
        col = self.db.collection(USERS).document(username).collection(LOGS)
        while True:
            docs = list(col.limit(400).stream())
            if not docs:
                return
            batch = self.db.batch()
            for d in docs:
                batch.delete(d.reference)
            batch.commit()
