"""Create the Firestore collections and fill them with the starting world.

    python scripts/seed_firestore.py --bucket YOUR_BUCKET

Image paths in data/world_seed.json become Cloud Storage URLs and are
stored in the image_url / avatar_url columns. Re-running overwrites the
world documents but never touches the users collection.
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import _load_dotenv  # noqa: E402
from app.repository.firestore_repo import (LOCATIONS, NPCS, RELATIONSHIPS,  # noqa: E402
                                           SETTINGS, get_client)
from app.repository.seed import gcs_base, load_seed  # noqa: E402


def main():
    _load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument("--bucket", default=os.environ.get("GCS_BUCKET"))
    ap.add_argument("--project", default=os.environ.get("GCP_PROJECT"))
    ap.add_argument("--database", default=os.environ.get("FIRESTORE_DATABASE") or None)
    args = ap.parse_args()
    if not args.bucket:
        sys.exit("Give --bucket or set GCS_BUCKET in .env")

    locations, npcs, relationships, settings = load_seed(gcs_base(args.bucket))
    db = get_client(args.project, args.database)
    batch = db.batch()
    for loc in locations:
        batch.set(db.collection(LOCATIONS).document(loc.id), loc.to_dict())
    for npc in npcs:
        batch.set(db.collection(NPCS).document(npc.id), npc.to_dict())
    for rel in relationships:
        batch.set(db.collection(RELATIONSHIPS).document(rel.id), rel.to_dict())
    batch.set(db.collection(SETTINGS).document("map"), settings)
    batch.commit()
    print(f"Seeded {len(locations)} locations, {len(npcs)} NPCs, "
          f"{len(relationships)} relationships into project {db.project}.")


if __name__ == "__main__":
    main()
