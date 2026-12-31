"""Find the chairs, stools, benches and sofas in every room picture, so people can sit down.

Gemini (a cheap vision model, about $0.001 a picture) looks at each picture in
app/static/assets/interiors/*.jpg and lists where a person could sit. Each seat is checked
against the room's floor grid (<id>_walk.png): it has to be next to the floor, or nobody could
get to it. The result is app/static/assets/interiors/seats.json, one standard record per seat:

    {"cafe": [{"box": [x1, y1, x2, y2], "face": "viewer", "table": true}, ...]}

box: the seat in the picture (fractions); face: where someone sitting there looks (viewer = down
the picture, toward you; away = up, their back to you; left; right); table: a table or desk is
right in front of them (it hides their legs); back (away seats): just the backrest, which the page
lays over the sitter, cut from the room picture itself, so the real chair hides them. village.js seatPlace() turns a record into where
the person goes and how much of them the furniture hides, the same way for every room.
Seats set by hand in village.js ROOM_SPOTS win over these.

    python scripts/find_seats.py            # rooms that have no seats yet
    python scripts/find_seats.py cafe bar   # just these (redo)
    python scripts/find_seats.py --overlay  # draw the seats on the pictures, to check them (D:/flow_assets/seats_check)
    python scripts/find_seats.py --refilter # redo only the reachability check (no model calls)
"""
from __future__ import annotations

import base64
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
PROJECT = "project-12b43069-ce6d-4297-80b"
MODEL = "gemini-3-flash-preview"      # a cheap vision model (2.5 flash is not on this project)
DIR = ROOT / "app/static/assets/interiors"
OUT = DIR / "seats.json"
CHECK = Path("D:/flow_assets/seats_check")
RAW = Path("D:/flow_assets/seats_raw.json")     # what the model found, before the reachability check
REACH = 5                                       # grid cells (of 64 x 48) from the seat to the floor
SKIP = {"square"}                              # set by hand in village.js (benches you sit on facing out)
# seats measured by hand (the same records): cinema rows from the red of the seat backs, pixel-exact
MANUAL = ROOT / "scripts/seats_manual.json"
MAX_SEATS = 16

PROMPT = ("This is a top-down 3/4 view of a room in a cozy pixel-art game. Find every place where ONE person could "
          "sit down: each chair, stool, bar stool, armchair, each place on a bench, pew or sofa (a 3-seat sofa is 3 "
          "places), each chair at a table. Do NOT include beds, tables, counters, shelves, plant stands or stools with a "
          "plant or thing on them, or the floor. For each "
          "place give: box = [ymin, xmin, ymax, xmax] in 0-1000 of the picture, around that one seat including its "
          "backrest (for a bench or sofa, just that one person's part); face = the way a person sitting there would "
          "look: \"viewer\" (down the picture, the backrest is above the seat), \"away\" (up the picture, the "
          "backrest is below the seat, between the sitter and the viewer), \"left\" or \"right\"; table = true if a "
          "table, desk or counter is directly in front of the sitter, else false; back = for \"away\" seats only, "
          "[ymin, xmin, ymax, xmax] of just the backrest (the part that would hide the sitter's lower back from "
          "the viewer), tight around its visible pixels. "
          'Answer only JSON: {"seats": [{"box": [ymin, xmin, ymax, xmax], "face": "viewer", "table": false, '
          '"back": [ymin, xmin, ymax, xmax]}, ...]} (empty list if there are none).')


def token() -> str:
    return subprocess.run("gcloud auth print-access-token", shell=True, capture_output=True, text=True).stdout.strip()


def ask(img: Path, tries: int = 4) -> list[dict] | None:
    url = (f"https://aiplatform.googleapis.com/v1/projects/{PROJECT}/locations/global/"
           f"publishers/google/models/{MODEL}:generateContent")
    body = {"contents": [{"role": "user", "parts": [
        {"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(img.read_bytes()).decode()}},
        {"text": PROMPT}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0,
                             "thinkingConfig": {"thinkingLevel": "HIGH"}}}
    for attempt in range(tries):
        req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                     headers={"Authorization": "Bearer " + token(), "Content-Type": "application/json"})
        try:
            r = json.load(urllib.request.urlopen(req, timeout=300))
            text = "".join(p.get("text", "") for p in r["candidates"][0]["content"]["parts"])
            text = re.sub(r"^```(json)?|```$", "", text.strip()).strip()
            return json.loads(text).get("seats", [])
        except (OSError, KeyError, IndexError, json.JSONDecodeError) as e:   # URLError, timeouts too
            print(f"  retry {img.stem}: {e}", flush=True)
        time.sleep(15 * (attempt + 1))
    return None


def reachable(room_id: str, seats: list[dict]) -> list[dict]:
    """Keep the seats with floor within a step (the page walks to the nearest floor, then sits)."""
    walk = DIR / f"{room_id}_walk.png"
    if not walk.exists():
        return seats
    g = Image.open(walk).convert("L")
    w, h = g.size
    px = g.load()
    ok = []
    for s in seats:
        x1, y1, x2, y2 = s["box"]
        cx, cy = int((x1 + x2) / 2 * w), int(y2 * h)
        near = any(px[x, y] == 255 for x in range(max(0, cx - REACH), min(w, cx + REACH + 1))
                   for y in range(max(0, cy - REACH), min(h, cy + REACH + 1)))
        if near:
            ok.append(s)
    return ok


# two people sitting closer than this (feet to feet, fractions of the room) would cover each other,
# name tags included: on a long bench seen side-on the model marks a seat every arm's length
ROOMY_X, ROOMY_Y = 0.045, 0.16


def roomy(seats: list[dict]) -> list[dict]:
    """Every other seat on a crowded side-on bench: keep a sideways seat only if no sideways seat
    already kept is right above or below it (taken top to bottom, so the bench keeps its ends).
    Rows facing you or facing away stay as they are: there the row in front hiding a little of the
    row behind is what a real audience looks like."""
    kept: list[dict] = []
    for s in sorted(seats, key=lambda s: (s["box"][3], s["box"][0])):
        fx, fy = (s["box"][0] + s["box"][2]) / 2, s["box"][3]
        side = [k for k in kept if k["face"] in ("left", "right")]
        if s["face"] not in ("left", "right") or all(
                abs(fx - (k["box"][0] + k["box"][2]) / 2) >= ROOMY_X or abs(fy - k["box"][3]) >= ROOMY_Y for k in side):
            kept.append(s)
    return kept


def tidy(raw: list) -> list[dict]:
    out: list[dict] = []
    for p in raw:
        b = p.get("box") if isinstance(p, dict) else None
        if not (isinstance(b, list) and len(b) == 4 and all(isinstance(v, (int, float)) for v in b)):
            continue
        y1, x1, y2, x2 = (min(1.0, max(0.0, v / 1000)) for v in b)
        if x2 - x1 < 0.01 or y2 - y1 < 0.01 or x2 - x1 > 0.3 or y2 - y1 > 0.3:   # not one seat
            continue
        face = p.get("face") if p.get("face") in ("viewer", "away", "left", "right") else "viewer"
        rec = {"box": [round(x1, 3), round(y1, 3), round(x2, 3), round(y2, 3)], "face": face, "table": bool(p.get("table"))}
        bk = p.get("back")
        if face == "away" and isinstance(bk, list) and len(bk) == 4 and all(isinstance(v, (int, float)) for v in bk):
            by1, bx1, by2, bx2 = (min(1.0, max(0.0, v / 1000)) for v in bk)
            if bx2 > bx1 and by2 > by1:
                rec["back"] = [round(bx1, 3), round(by1, 3), round(bx2, 3), round(by2, 3)]
        cx, cy = (x1 + x2) / 2, y2
        if all(abs(cx - (o["box"][0] + o["box"][2]) / 2) > 0.02 or abs(cy - o["box"][3]) > 0.02 for o in out):
            out.append(rec)                                                   # (not the same seat twice)
    return out[:MAX_SEATS]


def overlay() -> None:
    CHECK.mkdir(parents=True, exist_ok=True)
    seats = json.loads(OUT.read_text(encoding="utf-8"))
    for room_id, pts in seats.items():
        im = Image.open(DIR / f"{room_id}.jpg").convert("RGB")
        d = ImageDraw.Draw(im)
        col = {"viewer": (255, 0, 255), "away": (0, 220, 255), "left": (255, 200, 0), "right": (0, 255, 80)}
        for s in pts:
            x1, y1, x2, y2 = (v * (im.width if i % 2 == 0 else im.height) for i, v in enumerate(s["box"]))
            d.rectangle((x1, y1, x2, y2), outline=col[s["face"]], width=3)
            if s.get("back"):
                bx1, by1, bx2, by2 = s["back"]
                d.rectangle((bx1 * im.width, by1 * im.height, bx2 * im.width, by2 * im.height), outline=(255, 60, 60), width=2)
            if s["table"]:
                d.line((x1, y2, x2, y2), fill=(255, 255, 255), width=5)
        im.save(CHECK / f"{room_id}.jpg", quality=80)
    print("overlays in", CHECK)


def save(seats: dict) -> None:
    """Write seats.json; hand-measured rooms (MANUAL) always win over what the model found."""
    if MANUAL.exists():
        seats.update(json.loads(MANUAL.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(seats, indent=1), encoding="utf-8")


def main(ids: list[str]) -> None:
    if ids == ["--overlay"]:
        return overlay()
    if ids == ["--refilter"]:                    # redo the reachability and spacing checks from the saved finds
        raw = json.loads(RAW.read_text(encoding="utf-8"))
        save({k: roomy(reachable(k, v)) for k, v in raw.items()})
        return print({k: len(v) for k, v in json.loads(OUT.read_text(encoding="utf-8")).items()})
    raws = json.loads(RAW.read_text(encoding="utf-8")) if RAW.exists() else {}
    seats = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    manual = json.loads(MANUAL.read_text(encoding="utf-8")) if MANUAL.exists() else {}
    rooms = sorted(p.stem for p in DIR.glob("*.jpg") if p.stem not in SKIP and p.stem not in manual)
    todo = [r for r in rooms if r in ids] if ids else [r for r in rooms if r not in seats]
    for room_id in todo:
        raw = ask(DIR / f"{room_id}.jpg")
        if raw is None:
            print(f"FAIL {room_id}", flush=True)
            continue
        found = tidy(raw)
        raws[room_id] = found
        RAW.write_text(json.dumps(raws, indent=1), encoding="utf-8")
        seats[room_id] = roomy(reachable(room_id, found))
        print(f"ok   {room_id}: {len(seats[room_id])} seats ({len(found)} found)", flush=True)
        save(seats)
        time.sleep(1)
    save(seats)


if __name__ == "__main__":
    main(sys.argv[1:])
