"""Read data/world_seed.json and turn asset paths into full URLs.

The seed file stores asset paths like "locations/bakery.png". Depending on
where the images live, the URL becomes either
    /static/assets/locations/bakery.png                         (local dev)
    https://storage.googleapis.com/<bucket>/locations/bakery.png  (Cloud Storage)
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ..models import NPC, Location, Relationship

SEED_FILE = Path(__file__).resolve().parents[2] / "data" / "world_seed.json"
ASSET_DIR = Path(__file__).resolve().parents[1] / "static" / "assets"


def gcs_base(bucket: str) -> str:
    return f"https://storage.googleapis.com/{bucket}"


def asset_url(base: str, rel_path: str) -> str:
    """URL of an asset, with ?v=<content hash> so browsers fetch a new
    picture as soon as the file changes (e.g. after importing Flow art)."""
    url = f"{base.rstrip('/')}/{rel_path}"
    local = ASSET_DIR / rel_path
    if local.exists():
        url += "?v=" + hashlib.md5(local.read_bytes()).hexdigest()[:8]
    return url


def load_seed(asset_base: str, path: Path = SEED_FILE):
    data = json.loads(path.read_text(encoding="utf-8"))
    base = asset_base.rstrip("/")

    locations = []
    for loc in data["locations"]:
        loc = dict(loc)
        loc["image_url"] = asset_url(base, loc.pop("image"))
        locations.append(Location(**loc))

    npcs = []
    for npc in data["npcs"]:
        npc = dict(npc)
        npc["avatar_url"] = asset_url(base, npc.pop("avatar"))
        npcs.append(NPC(**npc))

    relationships = [Relationship(**r) for r in data["relationships"]]
    m = data["map"]
    settings = {
        "town_name": data["town"]["name"],
        "town_background": data["town"]["background"],
        "roads": m["roads"],
        "plaza": m["plaza"],
        "background_url": asset_url(base, m["background"]),
        "player_avatar_url": asset_url(base, m["player_avatar"]),
        "width": m["width"],
        "height": m["height"],
    }
    return locations, npcs, relationships, settings
