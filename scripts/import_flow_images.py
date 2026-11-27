"""Import images downloaded from Google Flow.

    python scripts/import_flow_images.py D:/flow_assets            # process only
    python scripts/import_flow_images.py D:/flow_assets --upload   # process + upload to bucket

File names decide where each image goes (see docs/flow_prompts.md):
    <location id>.png  -> app/static/assets/locations/<id>.png, fitted to the lot (2x resolution)
    <npc id>.png / player.png -> app/static/assets/npcs/<id>.png, 128x192
    grass.png / road.png -> data/textures/ (the map is then redrawn with them)
The white background is removed by flood-filling from the image border.
"""
import argparse
import json
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "app" / "static" / "assets"
SEED = ROOT / "data" / "world_seed.json"
EXTS = {".png", ".jpg", ".jpeg", ".webp"}
SPRITE_SIZE = (128, 192)
KEY = (255, 0, 255)


def remove_background(img: Image.Image, tolerance: int = 40) -> Image.Image:
    """Make the border-connected background transparent."""
    rgb = img.convert("RGB")
    w, h = rgb.size
    seeds = [(x, 0) for x in range(0, w, 8)] + [(x, h - 1) for x in range(0, w, 8)] + \
            [(0, y) for y in range(0, h, 8)] + [(w - 1, y) for y in range(0, h, 8)]
    for s in seeds:
        if rgb.getpixel(s) != KEY:
            ImageDraw.floodfill(rgb, s, KEY, thresh=tolerance)
    out = img.convert("RGBA")
    px, mask = out.load(), rgb.load()
    for y in range(h):
        for x in range(w):
            if mask[x, y] == KEY:
                px[x, y] = (0, 0, 0, 0)
    return out


def fit(img: Image.Image, size, anchor_bottom=True) -> Image.Image:
    """Crop to content, scale to fit inside `size`, keep aspect ratio, centre it
    horizontally and put it on the bottom edge (so doors line up with the path)."""
    bbox = img.getbbox()
    if bbox:
        img = img.crop(bbox)
    tw, th = size
    scale = min(tw / img.width, th / img.height)
    img = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.LANCZOS)
    canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    x = (tw - img.width) // 2
    y = th - img.height if anchor_bottom else (th - img.height) // 2
    canvas.alpha_composite(img, (x, y))
    return canvas


def process_sprite(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    fit(remove_background(Image.open(src)), SPRITE_SIZE).save(dst)


def process_building(src: Path, dst: Path, loc: dict):
    dst.parent.mkdir(parents=True, exist_ok=True)
    size = (loc["width"] * 2, loc["height"] * 2)
    fit(remove_background(Image.open(src)), size, anchor_bottom=loc["type"] != "plaza").save(dst)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--upload", action="store_true")
    args = ap.parse_args()

    seed = json.loads(SEED.read_text(encoding="utf-8"))
    locs = {l["id"]: l for l in seed["locations"]}
    people = {n["id"] for n in seed["npcs"]} | {"player"}
    done, skipped, textures = [], [], False

    for src in sorted(Path(args.folder).iterdir()):
        if src.suffix.lower() not in EXTS:
            continue
        key = src.stem.lower()
        if key in locs:
            dst = ASSETS / "locations" / f"{key}.png"
            process_building(src, dst, locs[key])
        elif key in people:
            dst = ASSETS / "npcs" / f"{key}.png"
            process_sprite(src, dst)
        elif key in ("grass", "road"):
            dst = ROOT / "data" / "textures" / f"{key}.png"
            dst.parent.mkdir(parents=True, exist_ok=True)
            Image.open(src).convert("RGB").save(dst)
            textures = True
        else:
            skipped.append(src.name)
            continue
        done.append(dst)
        print("ok  ", src.name, "->", dst.relative_to(ROOT))

    if textures:
        sys.path.insert(0, str(Path(__file__).parent))
        from make_placeholder_assets import draw_map
        done.append(draw_map(seed))
        print("ok   map redrawn with textures")
    if skipped:
        print("skipped (name matches no location / NPC):", ", ".join(skipped))
    if not done:
        sys.exit("nothing imported")

    if args.upload:
        sys.path.insert(0, str(ROOT))
        from app import _load_dotenv
        from google.cloud import storage
        _load_dotenv(ROOT / ".env")
        bucket = storage.Client(project=os.environ.get("GCP_PROJECT")).bucket(os.environ["GCS_BUCKET"])
        for f in done:
            if ASSETS in f.parents:
                name = f.relative_to(ASSETS).as_posix()
                blob = bucket.blob(name)
                blob.cache_control = "public, max-age=300"
                blob.upload_from_filename(str(f), content_type="image/png")
                print("uploaded", name)
        # image URLs carry a content hash (?v=...), so rewrite them in Firestore
        import subprocess
        subprocess.run([sys.executable, str(ROOT / "scripts" / "seed_firestore.py")], check=True)
    print(f"{len(done)} files imported.")


if __name__ == "__main__":
    main()
