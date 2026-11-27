"""Read data/world_seed.json and turn asset paths into full URLs.

The seed file stores asset paths like "locations/bakery.png". Depending on
where the images live, the URL becomes either
    /static/assets/locations/bakery.png                         (local dev)
    https://storage.googleapis.com/<bucket>/locations/bakery.png  (Cloud Storage)
"""
from __future__ import annotations

import json
from pathlib import Path

from ..models import NPC, Location, Relationship

SEED_FILE = Path(__file__).resolve().parents[2] / "data" / "world_seed.json"


def gcs_base(bucket: str) -> str:
    return f"https://storage.googleapis.com/{bucket}"


def load_seed(asset_base: str, path: Path = SEED_FILE):
    data = json.loads(path.read_text(encoding="utf-8"))
    base = asset_base.rstrip("/")

    locations = []
    for loc in data["locations"]:
        loc = dict(loc)
        loc["image_url"] = f"{base}/{loc.pop('image')}"
        locations.append(Location(**loc))

    npcs = []
    for npc in data["npcs"]:
        npc = dict(npc)
        npc["avatar_url"] = f"{base}/{npc.pop('avatar')}"
        npcs.append(NPC(**npc))

    relationships = [Relationship(**r) for r in data["relationships"]]
    settings = {
        "background_url": f"{base}/{data['map']['background']}",
        "player_avatar_url": f"{base}/{data['map']['player_avatar']}",
        "width": data["map"]["width"],
        "height": data["map"]["height"],
    }
    return locations, npcs, relationships, settings
