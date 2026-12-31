"""Plain data classes for game entities. No Flask, no network.

Each class maps 1:1 to a Firestore collection (see docs/schema.md).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

# Fixed action list from the design doc. The LLM may only pick one of these.
ACTIONS = ("talk", "move", "gift", "invite_party", "hold_grudge", "use", "describe", "suggest_plan",
           "follow", "stop_follow", "come_here", "lead", "gesture", "ask_food", "buy", "use_item",
           "flirt", "ask_out", "propose", "break_up", "ignore")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class User:
    username: str
    password_hash: str
    display_name: str
    current_location: str = "player_home"
    points: int = 0
    created_at: str = field(default_factory=now_iso)
    needs: dict = field(default_factory=dict)   # hunger/energy/health/fun/sick (app/life.py); {} = fresh
    needs_t: int = 0                            # absolute game minute when needs were last updated
    notes: dict = field(default_factory=dict)   # npc id -> background this player wrote for them
    # --- the rest of this player's own world (their save; nobody else can change it)
    clock: dict = field(default_factory=dict)   # their game clock and speed (app/game.py new_clock)
    moods: dict = field(default_factory=dict)   # npc id -> mood in this player's world
    saved_at: str = ""                          # last time the player pressed Save (or left the page)
    busy: dict = field(default_factory=dict)    # what they are doing right now and until when; {} = free
    world: dict = field(default_factory=dict)   # god mode changes to this player's own town (app/godworld.py)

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
    visible: bool = True    # admins can hide a building (PATCH /api/map/objects/<id>)
    district: str = ""      # map district id (see "districts" in /api/map)
    door: dict | None = None  # {"x", "y"} front door; None = bottom centre (app/townmap.py)
    functions: list[str] = field(default_factory=list)  # [] = by type (app/life.py TYPE_FUNCTIONS)
    capacity: int = 0       # how many people fit at once; 0 = by type (app/life.py CAPACITY)
    interior_url: str = ""  # picture of the inside (opens when you walk in); "" = none / open-air
    floor_url: str = ""     # where people can walk in that room: small black/white grid, white = floor
    tint: int = 0           # hue shift (degrees) of the outside picture: a reused picture looks like a new house
    room: str = ""          # whose inside this is (its seats and spots, by that id); "" = its own id
    was: str = ""           # god mode: the ruins it was built on (whoever lived there moves in)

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
    # daily routine, in time order: [{"time": "06:00", "location": "bakery", "activity": "Baking bread"}]
    schedule: list[dict] = field(default_factory=list)
    # when they sleep, {"from": "22:00", "to": "06:00"}; {} = the usual 22:00-06:00. Night owls differ.
    sleep: dict = field(default_factory=dict)
    walk_url: str = ""      # 4 x 4 walk animation sheet (scripts/make_sprites_ai.py); "" = cut-out legs
    child: bool = False     # a child (app/family.py): school, no tavern, no romance, no job
    family: dict = field(default_factory=dict)   # {"spouse": id, "children": [ids], "parents": [ids]}
    temper: str = ""        # a fixed temperament (app/temper.py); "" = drawn per player (newcomers have one)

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
