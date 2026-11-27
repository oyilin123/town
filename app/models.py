"""Plain data classes for game entities. No Flask, no network.

Each class maps 1:1 to a Firestore collection (see docs/schema.md).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

# Fixed action list from the design doc. The LLM may only pick one of these.
ACTIONS = ("talk", "move", "gift", "invite_party", "hold_grudge", "ignore")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class User:
    username: str
    password_hash: str
    display_name: str
    current_location: str = "player_home"
    created_at: str = field(default_factory=now_iso)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Location:
    id: str
    name: str
    description: str
    image_url: str          # URL of the picture in Cloud Storage
    x: int                  # top-left position on the map (pixels)
    y: int
    width: int = 128
    height: int = 128
    type: str = "house"     # house / bakery / cafe / school / park / ...

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class NPC:
    id: str
    name: str
    personality: str
    occupation: str
    mood: int               # -100 (furious) .. 100 (happy)
    current_location: str   # Location.id
    avatar_url: str         # URL of the sprite in Cloud Storage
    home: str = ""          # Location.id where the NPC lives
    traits: list[str] = field(default_factory=list)
    backstory: str = ""     # background story, goes into the LLM prompt
    likes: list[str] = field(default_factory=list)
    dislikes: list[str] = field(default_factory=list)
    speech_style: str = ""
    appearance: str = ""   # used for the Flow image prompt and the LLM prompt
    # daily routine, in time order: [{"time": "06:00", "location": "bakery", "activity": "烤面包"}]
    schedule: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    def location_at(self, hhmm: str) -> str:
        """Where the schedule puts this NPC at time "HH:MM" (wraps past midnight)."""
        if not self.schedule:
            return self.current_location
        current = self.schedule[-1]["location"]
        for entry in self.schedule:
            if entry["time"] <= hhmm:
                current = entry["location"]
        return current


@dataclass
class Relationship:
    from_id: str            # NPC id
    to_id: str              # NPC id or "player:<username>"
    affinity: int           # -100 .. 100

    @property
    def id(self) -> str:
        return f"{self.from_id}__{self.to_id}"

    def to_dict(self) -> dict:
        return {"from_id": self.from_id, "to_id": self.to_id, "affinity": self.affinity}
