from __future__ import annotations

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
    def __init__(self, project: str | None, database: str | None = None):
        self.db = get_client(project, database)

    def get_map_settings(self) -> dict:
        doc = self.db.collection(SETTINGS).document("map").get()
        return doc.to_dict() if doc.exists else {"width": 960, "height": 640}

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
        return [Location(**d.to_dict()) for d in self.db.collection(LOCATIONS).stream()]

    def list_npcs(self) -> list[NPC]:
        return [NPC(**d.to_dict()) for d in self.db.collection(NPCS).stream()]

    def list_relationships(self) -> list[Relationship]:
        return [Relationship(**d.to_dict()) for d in self.db.collection(RELATIONSHIPS).stream()]

    def save_npc(self, npc: NPC) -> None:
        self.db.collection(NPCS).document(npc.id).set(npc.to_dict())

    def save_relationship(self, rel: Relationship) -> None:
        self.db.collection(RELATIONSHIPS).document(rel.id).set(rel.to_dict())

    def save_user(self, user: User) -> None:
        self.db.collection(USERS).document(user.username).set(pack_user(user))

    def save_location(self, loc: Location) -> None:
        self.db.collection(LOCATIONS).document(loc.id).set(loc.to_dict())

    # settings/state = {"map_version": n, "world_version": n}
    def get_versions(self) -> dict:
        doc = self.db.collection(SETTINGS).document("state").get()
        data = doc.to_dict() if doc.exists else {}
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

        return _bump(self.db.transaction())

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
