"""Add (or update) an NPC from a JSON file.

    python scripts/add_npc.py data/new_npcs/lily.json
    python scripts/add_npc.py data/new_npcs/lily.json --avatar D:/flow/lily.png

What it does:
  1. checks the NPC (id format, home / schedule locations exist, times in order,
     relationships point to existing NPCs);
  2. if --avatar is given, cuts out the background, resizes to 64x96 and saves
     app/static/assets/npcs/<id>.png, then uploads it to the bucket;
  3. draws the walk animation from that picture with the shared template
     (scripts/make_sprites_ai.py, Gemini on Vertex AI) -> npcs/walk/<id>.png, uploaded too;
     skip it with --no-walk (the NPC then slides without steps until you run that script);
     then the cut-out puppet used for hand actions (scripts/make_rigs.py) -> npcs/rig/<id>.png/.json;
  4. writes the NPC and its relationships to Firestore;
  5. appends it to data/world_seed.json so it survives a re-seed.

JSON format (see data/new_npcs/example.json):
{
  "id": "lily", "name": "Lily", "occupation": "...", "home": "apartment",
  "personality": "...", "traits": [...], "backstory": "...",
  "likes": [...], "dislikes": [...], "speech_style": "...", "mood": 40,
  "schedule": [{"time": "08:00", "location": "salon", "activity": "..."}],
  "relationships": [{"to_id": "ivy", "affinity": 60, "back": 50}]
}
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import _load_dotenv  # noqa: E402
from app.models import NPC, Relationship  # noqa: E402
from app.repository.seed import SEED_FILE, asset_url, gcs_base  # noqa: E402

REQUIRED = ["id", "name", "occupation", "home", "personality", "backstory", "schedule"]


def validate(npc: dict, seed: dict) -> list[str]:
    errors = []
    loc_ids = {l["id"] for l in seed["locations"]}
    npc_ids = {n["id"] for n in seed["npcs"]}
    for key in REQUIRED:
        if not npc.get(key):
            errors.append(f"missing field: {key}")
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,19}", npc.get("id", "")):
        errors.append("id must be 2-20 lowercase letters/digits/_ and start with a letter")
    if npc.get("home") not in loc_ids:
        errors.append(f"home {npc.get('home')!r} is not a location")
    times = []
    for s in npc.get("schedule", []):
        if not re.fullmatch(r"\d\d:\d\d", s.get("time", "")):
            errors.append(f"bad time {s.get('time')!r}")
        if s.get("location") not in loc_ids:
            errors.append(f"schedule location {s.get('location')!r} is not a location")
        times.append(s.get("time", ""))
    if times != sorted(times):
        errors.append("schedule times must be in order")
    for r in npc.get("relationships", []):
        if r.get("to_id") not in npc_ids:
            errors.append(f"relationship to unknown NPC {r.get('to_id')!r}")
    if not -100 <= int(npc.get("mood", 0)) <= 100:
        errors.append("mood must be -100..100")
    return errors


def main():
    _load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument("json_file")
    ap.add_argument("--avatar", help="image downloaded from Flow")
    ap.add_argument("--no-walk", action="store_true",
                    help="do not draw the walk animation now")
    ap.add_argument("--local-only", action="store_true",
                    help="only update world_seed.json (no upload, no Firestore)")
    args = ap.parse_args()

    seed = json.loads(SEED_FILE.read_text(encoding="utf-8"))
    npc = json.loads(Path(args.json_file).read_text(encoding="utf-8"))
    rels = npc.pop("relationships", [])
    npc["relationships"] = rels  # for validation only
    errors = validate(npc, seed)
    npc.pop("relationships")
    if errors:
        sys.exit("NPC not added:\n  - " + "\n  - ".join(errors))

    npc.setdefault("mood", 30)
    npc.setdefault("current_location", npc["schedule"][0]["location"])
    npc["avatar"] = f"npcs/{npc['id']}.png"

    avatar_file = ROOT / "app" / "static" / "assets" / npc["avatar"]
    if args.avatar:
        from import_flow_images import process_sprite
        process_sprite(Path(args.avatar), avatar_file)
        print("avatar saved:", avatar_file)
    elif not avatar_file.exists():
        from make_placeholder_assets import person
        person(npc["id"], npc)
        print("no --avatar given, drew a placeholder:", avatar_file)

    walk_file = ROOT / "app" / "static" / "assets" / "npcs" / "walk" / f"{npc['id']}.png"
    if not args.no_walk:
        from make_sprites_ai import generate
        result = generate(npc["id"])
        print("walk animation:", result)
        if result.startswith("FAIL"):
            print("  run `python scripts/make_sprites_ai.py", npc["id"], "` again later")
        elif walk_file.exists():
            from make_rigs import make
            print("puppet:", make(npc["id"]))

    # keep world_seed.json as the source of truth
    seed["npcs"] = [n for n in seed["npcs"] if n["id"] != npc["id"]] + [npc]
    pairs = []
    for r in rels:
        pairs.append({"from_id": npc["id"], "to_id": r["to_id"], "affinity": int(r["affinity"])})
        if "back" in r:
            pairs.append({"from_id": r["to_id"], "to_id": npc["id"], "affinity": int(r["back"])})
    keys = {(p["from_id"], p["to_id"]) for p in pairs}
    seed["relationships"] = [r for r in seed["relationships"]
                             if (r["from_id"], r["to_id"]) not in keys] + pairs
    SEED_FILE.write_text(json.dumps(seed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{npc['name']} written to {SEED_FILE.name}")

    if args.local_only:
        return

    bucket = os.environ.get("GCS_BUCKET")
    project = os.environ.get("GCP_PROJECT")
    from google.cloud import storage
    blob = storage.Client(project=project).bucket(bucket).blob(npc["avatar"])
    blob.cache_control = "public, max-age=300"
    blob.upload_from_filename(str(avatar_file), content_type="image/png")
    walk = f"npcs/walk/{npc['id']}.png"
    if walk_file.exists():
        blob = storage.Client(project=project).bucket(bucket).blob(walk)
        blob.cache_control = "public, max-age=300"
        blob.upload_from_filename(str(walk_file), content_type="image/png")

    for ext, kind in (("png", "image/png"), ("json", "application/json")):
        rig_file = ROOT / "app" / "static" / "assets" / "npcs" / "rig" / f"{npc['id']}.{ext}"
        if rig_file.exists():          # found next to the walk sheet: /walk/ -> /rig/
            blob = storage.Client(project=project).bucket(bucket).blob(f"npcs/rig/{npc['id']}.{ext}")
            blob.cache_control = "public, max-age=300"
            blob.upload_from_filename(str(rig_file), content_type=kind)

    from app.repository.firestore_repo import FirestoreRepository
    repo = FirestoreRepository(project, os.environ.get("FIRESTORE_DATABASE") or None)
    data = dict(npc)
    data["avatar_url"] = asset_url(gcs_base(bucket), data.pop("avatar"))
    if walk_file.exists():
        data["walk_url"] = asset_url(gcs_base(bucket), walk)
    repo.save_npc(NPC(**data))
    for p in pairs:
        repo.save_relationship(Relationship(**p))
    print(f"{npc['name']} saved to Firestore with {len(pairs)} relationships.")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    main()
