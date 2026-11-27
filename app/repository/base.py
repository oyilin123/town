from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import NPC, Location, Relationship, User


class Repository(ABC):
    """Save/load interface. Implementations: MemoryRepository, FirestoreRepository."""

    @abstractmethod
    def get_map_settings(self) -> dict:
        """{background_url, player_avatar_url, width, height}"""

    # users
    @abstractmethod
    def get_user(self, username: str) -> User | None: ...

    @abstractmethod
    def create_user(self, user: User) -> None: ...

    # world
    @abstractmethod
    def list_locations(self) -> list[Location]: ...

    @abstractmethod
    def list_npcs(self) -> list[NPC]: ...

    @abstractmethod
    def list_relationships(self) -> list[Relationship]: ...

    @abstractmethod
    def save_npc(self, npc: NPC) -> None:
        """Create or replace one NPC."""

    @abstractmethod
    def save_relationship(self, rel: Relationship) -> None: ...
