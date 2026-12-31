"""Upload everything in app/static/assets/ to the Cloud Storage bucket.

    python scripts/upload_assets.py --bucket YOUR_BUCKET

Keeps the folder structure, e.g.
    app/static/assets/npcs/alice.png -> gs://YOUR_BUCKET/npcs/alice.png
    public URL: https://storage.googleapis.com/YOUR_BUCKET/npcs/alice.png

Needs credentials: GOOGLE_APPLICATION_CREDENTIALS (service account key)
or `gcloud auth application-default login`.
"""
import argparse
import mimetypes
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from google.cloud import storage

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "app" / "static" / "assets"
sys.path.insert(0, str(ROOT))
from app import _load_dotenv  # noqa: E402


def main():
    _load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument("--bucket", default=os.environ.get("GCS_BUCKET"))
    ap.add_argument("--project", default=os.environ.get("GCP_PROJECT"))
    args = ap.parse_args()
    if not args.bucket:
        sys.exit("Give --bucket or set GCS_BUCKET in .env")

    bucket = storage.Client(project=args.project).bucket(args.bucket)
    files = [p for p in ASSETS.rglob("*") if p.is_file()]

    def upload(path):
        name = path.relative_to(ASSETS).as_posix()
        blob = bucket.blob(name)
        blob.cache_control = "public, max-age=300"
        blob.upload_from_filename(str(path), content_type=mimetypes.guess_type(name)[0])

    with ThreadPoolExecutor(8) as pool:              # list(): a failed upload stops the script
        list(pool.map(upload, files))
    print(f"Done: {len(files)} files.")


if __name__ == "__main__":
    main()
