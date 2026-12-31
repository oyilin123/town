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

    @abstractmethod
    def save_user(self, user: User) -> None:
        """Overwrite an existing user (points, current_location)."""

    # world
    @abstractmethod
    def list_locations(self) -> list[Location]: ...

    @abstractmethod
    def save_location(self, loc: Location) -> None: ...

    @abstractmethod
    def list_npcs(self) -> list[NPC]: ...

    @abstractmethod
    def list_relationships(self) -> list[Relationship]: ...

    @abstractmethod
    def save_npc(self, npc: NPC) -> None:
        """Create or replace one NPC."""

    @abstractmethod
    def save_relationship(self, rel: Relationship) -> None: ...

    # version counters (docs/api.md: map "version", people "world_version")
    @abstractmethod
    def get_versions(self) -> dict:
        """{"map_version": int, "world_version": int}"""

    @abstractmethod
    def bump_version(self, key: str) -> int:
        """Add 1 to "map_version" or "world_version" and return the new value."""

    # per-user log (docs/api.md §5). Entry ids sort by time, newest = largest.
    @abstractmethod
    def add_logs(self, username: str, entries: list[dict]) -> None: ...

    @abstractmethod
    def list_logs(self, username: str, limit: int, before: str | None = None) -> list[dict]:
        """Newest first; only entries whose id < before when before is given."""

    @abstractmethod
    def clear_logs(self, username: str) -> None:
        """Delete this user's whole log (a new game after game over)."""
