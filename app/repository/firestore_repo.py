from __future__ import annotations

import firebase_admin
from firebase_admin import firestore
from google.cloud.firestore_v1 import transactional

from ..models import NPC, Location, Relationship, User
from .base import Repository

# Collection names (see docs/schema.md)
USERS = "users"
LOCATIONS = "locations"
NPCS = "npcs"
RELATIONSHIPS = "relationships"
SETTINGS = "settings"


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
        return User(**doc.to_dict()) if doc.exists else None

    def create_user(self, user: User) -> None:
        ref = self.db.collection(USERS).document(user.username)

        @transactional
        def _create(tx):
            if ref.get(transaction=tx).exists:
                raise ValueError("username taken")
            tx.set(ref, user.to_dict())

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
