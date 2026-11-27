from __future__ import annotations

from ..models import NPC, Location, Relationship, User
from .base import Repository
from .seed import load_seed


class MemoryRepository(Repository):
    """Keeps everything in Python dicts. Used for local dev and tests.
    Data is lost when the server restarts."""

    def __init__(self, locations, npcs, relationships, settings: dict):
        self._users: dict[str, User] = {}
        self._locations = {l.id: l for l in locations}
        self._npcs = {n.id: n for n in npcs}
        self._relationships = {r.id: r for r in relationships}
        self._settings = settings

    def get_map_settings(self) -> dict:
        return dict(self._settings)

    @classmethod
    def from_seed_file(cls, asset_base: str) -> "MemoryRepository":
        return cls(*load_seed(asset_base))

    def get_user(self, username: str) -> User | None:
        return self._users.get(username)

    def create_user(self, user: User) -> None:
        if user.username in self._users:
            raise ValueError("username taken")
        self._users[user.username] = user

    def list_locations(self) -> list[Location]:
        return list(self._locations.values())

    def list_npcs(self) -> list[NPC]:
        return list(self._npcs.values())

    def list_relationships(self) -> list[Relationship]:
        return list(self._relationships.values())

    def save_npc(self, npc: NPC) -> None:
        self._npcs[npc.id] = npc

    def save_relationship(self, rel: Relationship) -> None:
        self._relationships[rel.id] = rel
