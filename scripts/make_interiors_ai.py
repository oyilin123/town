"""Generate the inside of every indoor building with Gemini image generation on Vertex AI.

Each building's own outside picture is sent along as the style reference, so the room
matches the map art. Every room follows the same layout rules (back wall at the top,
the door in the middle of the bottom wall, open floor in the middle), which is what
the game's walk area in village.js assumes.

    python scripts/make_interiors_ai.py              # every indoor building that has no picture yet
    python scripts/make_interiors_ai.py bakery cafe  # just these (redo)
    python scripts/make_interiors_ai.py --refinish   # only redo the backdrop / floor grids from saved pictures
    python scripts/make_interiors_ai.py --masks      # where people can walk in each room (see below)
    python scripts/make_interiors_ai.py --fix-walk   # open the floor Gemini missed (walk_fixes.json) in the masks there now
    python scripts/make_interiors_ai.py square       # an open-air place: a close-up scene (SCENES)
    python scripts/make_interiors_ai.py house_v1     # a building variant (data/building_variants.json) works the same

Needs: gcloud logged in, Vertex AI enabled on the project. Raw pictures are kept in
D:/flow_assets/interiors_raw; the game uses app/static/assets/interiors/<id>.jpg.
"""
from __future__ import annotations

import base64
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
PROJECT = "project-12b43069-ce6d-4297-80b"
MODEL = "gemini-3-pro-image"
CHEAP_MODEL = "gemini-2.5-flash-image"          # about $0.04 a picture instead of about $0.13


def model_url(model: str) -> str:
    return (f"https://aiplatform.googleapis.com/v1/projects/{PROJECT}/locations/global/"
            f"publishers/google/models/{model}:generateContent")


URL = model_url(MODEL)
RAW = Path("D:/flow_assets/interiors_raw")
OUT = ROOT / "app/static/assets/interiors"
OPEN_AIR = {"farm", "park", "plaza", "fair", "pool", "cemetery"}

# what fills each kind of room
FURNITURE = {
    "bakery": "shelves of bread on the back wall, a brick oven, a counter with a glass display case, flour sacks, a small round table with two chairs",
    "cafe": "a coffee bar with an espresso machine along the back wall, a chalk menu, five small tables with chairs, a sofa corner, potted plants",
    "town_hall": "a grand hall with a long wooden meeting table and chairs, the mayor's desk with a flag behind it, a notice board, bookshelves, a red carpet",
    "school": "a classroom: a blackboard on the back wall, the teacher's desk, rows of small student desks, a globe, a bookshelf, children's drawings",
    "gym": "treadmills and weight racks along the back wall, a punching bag, yoga mats, dumbbells, a water cooler, mirrors",
    "store": "shelves of goods on the back wall, a counter with a cash register, barrels and crates, baskets of apples and pumpkins",
    "flower": "buckets and shelves full of flowers, a work table with ribbons and bouquets, hanging plants, a small counter",
    "salon": "two barber chairs facing mirrors on the back wall, a sink for washing hair, a waiting bench, shelves of bottles",
    "library": "tall bookshelves along the walls, reading tables with lamps, a librarian's desk, armchairs by a fireplace",
    "tavern": "a long bar with stools and barrels behind it, wooden tables with benches, a fireplace, a small stage corner",
    "clinic": "a reception desk, a patient bed with a curtain, a medicine cabinet, a doctor's desk, a waiting bench, a scale",
    "post": "a counter with scales, wall of pigeonhole mail slots, stacks of parcels and letters, mail bags, a desk",
    "cinema": "rows of red cinema seats facing a big screen on the back wall, a small popcorn stand near the door",
    "museum": "display cases with old artifacts, framed paintings on the walls, a dinosaur skeleton model, rope barriers, a bench",
    "hotel": "a hotel lobby: a reception desk with a bell and room keys, armchairs, a rug, a staircase, luggage, potted plants",
    "workshop": "workbenches with tools, saws and planks, half-built chairs and festival decorations, a lathe, sawdust",
    "chapel": "rows of wooden pews facing an altar under a stained glass window, candles, flowers",
    "music_hall": "a small stage with a piano, drums and a microphone at the back, rows of chairs, music stands, curtains",
    "apartment": "a shared lounge of an apartment building: mailboxes, a staircase, sofas, a coffee table, a bookshelf, plants",
    # kinds god mode can build that the seed town does not have (data/building_variants.json)
    "bookshop": "a cosy bookshop: tall bookshelves full of books along the back wall, a counter with a till and a stack of new books, a low table of books on display, a ladder, two armchairs with a reading lamp, a cat basket",
    "tea_house": "a tea house: a tea counter along the back wall with shelves of tea tins and teapots, low wooden tables with cushions and small tables with chairs, paper lanterns, a folding screen, potted bamboo",
    "windmill": "the inside of a windmill: a big round millstone with wooden gears and a wooden shaft at the back, sacks of flour and grain, a wooden ladder up, a scale, a workbench",
    "fire_station": "a fire station: a small red fire engine parked along the back wall, helmets and coats on hooks, hoses coiled, a brass pole, a table with chairs and a kettle, a notice board",
    "toy_shop": "a toy shop: shelves of teddy bears, dolls and wooden toys along the back wall, a toy train track on a low table, a rocking horse, a counter with a till, a basket of balls",
    "bathhouse": "a bathhouse: a big steaming wooden bath tub sunk at the back, wooden stools and buckets by the wall, a changing bench, shelves of folded towels, a small counter by the door",
    "greenhouse": "inside a glass greenhouse: long wooden potting benches along the sides full of seedlings and flowers, tomato vines at the back, hanging plants, watering cans, sacks of soil",
    "fishing_hut": "a fishing hut: nets and rods on the walls, a workbench with tackle boxes, barrels, a small stove, a cot, a table with a chair, a crate of fish",
    "ice_cream": "an ice-cream parlour: a glass freezer counter full of coloured ice-cream tubs along the back wall, a menu board of cones, pastel stools at a bar, three small round tables with chairs, a striped awning inside",
}
HOMES = {
    "player_home": "a home someone just moved into: a bed, a few unpacked cardboard boxes, a small table and chair, a simple kitchen corner, mostly bare",
    "alice_home": "a baker's pink cottage home: a bed with a pink quilt, a kitchen with baking trays and a rolling pin, roses in vases, a dining table",
    "bob_home": "a coffee lover's blue cottage home: a bed, jars of coffee beans on shelves, a coffee grinder, a dining table, a guitar",
    "carol_home": "a book lover's green cottage home: a bed, books stacked everywhere and full bookshelves, an armchair with a reading lamp, a desk",
    "eve_home": "a doctor's very clean, tidy white home: a neat bed, a white kitchen, a desk with medical books, a small plant",
    "frank_home": "the mayor's large red brick house: a big bed, a fireplace, a study desk with papers, a dining table for six, portraits",
    "grace_home": "a teacher's yellow cottage home: a bed, a desk with stacks of homework, a bookshelf, a kitchen corner, a cat bed",
    # house styles god mode can build (data/building_variants.json)
    "house_v1": "a thatched cottage home: low wooden beams, a bed with a patchwork quilt, a stone hearth with a cooking pot, a rustic dining table, dried herbs hanging, a rocking chair",
    "house_v2": "a brick townhouse home: a bed, a staircase going up in a corner, a sofa and a rug, a tidy kitchen with tiled walls, a dining table, framed pictures",
    "house_v3": "a log cabin home: log walls, a bed with a plaid blanket, a big stone fireplace, a wooden table with benches, a coat rack, stacked firewood, a woven rug",
    "house_v4": "a stone farmhouse home: a bed, a big farmhouse kitchen with a range stove, a long wooden table, baskets of vegetables, a dresser with plates, boots by the wall",
    "house_v5": "a narrow timber house home: a bed, a small writing desk under a window, potted flowers everywhere, a little kitchen corner, a small table for two, a spiral staircase",
}

LAYOUT = ("Draw the INTERIOR of this building as ONE rectangular room, seen from a top-down 3/4 view like a cozy "
          "farming RPG. The room fills the whole picture. The back wall runs along the top quarter of the picture; "
          "thin wooden side walls on the left and right edges; the bottom wall has ONE door exactly in the middle. "
          "Keep a wide open floor area in the middle of the room so characters can walk around. "
          "Same pixel-art style, palette and cozy autumn mood as the reference picture. "
          "No people, no animals in the way, no text, no labels, no UI. Landscape 4:3.")


# open-air places get a close-up scene instead of an inside (you walk into it the same way)
SCENES = {
    "square": "the town square up close: a round stone fountain in the middle, cobblestone paving all around it, "
              "wooden benches along the edges, flower beds with autumn flowers, street lamps, a notice board, "
              "a couple of small market stall tables and crates of apples near the edges, autumn leaves on the ground",
    "park": "the park up close: green lawns with paths, a pond with ducks' wooden jetty, benches under autumn trees, "
            "a picnic blanket area, a gazebo, flower beds",
    "festival_ground": "the fair ground up close: a wide open trampled grass field in the middle for dancing and "
                       "strolling, a wooden stage with speakers and a microphone at the back (top edge), bunting and string "
                       "lights overhead, four colourful market stalls with awnings along the left and right edges, a "
                       "campfire ring with log seats, hay bales, pumpkins, a long wooden table with benches",
    "pool": "the swimming pool up close: ONE big rectangular swimming pool with clear turquoise water filling the middle "
            "of the picture (about half its width and a third of its height), a metal ladder at each end, lane ropes, "
            "a wide light wooden deck all around the pool that people walk on, sun loungers and parasols along the "
            "left and right edges, a lifeguard chair, a small changing hut along the top edge, towels, a few fallen "
            "autumn leaves floating on the water",
    "farm": "the farm up close: a red barn along the top edge, rows of vegetable beds and a pumpkin patch on the left "
            "and right with dirt paths between them, a wide dirt yard in the middle, hay bales, a water trough, a "
            "wheelbarrow, a wooden fence along the edges, autumn maple trees",
    "cemetery": "a quiet cemetery up close: neat rows of grey headstones and a few stone crosses on green grass, with "
                "a wide gravel path through the middle and between the rows, a small stone chapel or a big old tree along "
                "the top edge, two wooden benches, flowers and small candles laid at some graves, a low stone wall and "
                "an iron gate at the bottom, autumn leaves; calm and gentle, not scary",
}
# open-air scenes with water people can swim in: the water is found by colour in the picture (--water)
SWIM = {"pool"}
SCENE_LAYOUT = ("Draw this OPEN-AIR place as ONE close-up scene, seen from a top-down 3/4 view like a cozy farming RPG. "
                "The scene fills the whole picture edge to edge (no walls, no frame, no sky). Buildings or trees may "
                "show along the top edge only. Keep a wide open walkable area in the middle and around, so many "
                "characters can stand, walk and gather; put benches, stalls and decorations around the edges. "
                "The path in and out is in the middle of the bottom edge. Same pixel-art style, palette and cozy autumn "
                "mood as the reference picture. No people, no animals, no text, no labels, no UI. Landscape 4:3.")


VARIANTS = ROOT / "data/building_variants.json"       # buildings god mode can put up (no place in the seed)


def all_locations() -> list[dict]:
    """The seed town's places plus the building variants (as {id, type, name, description})."""
    seed = json.loads((ROOT / "data/world_seed.json").read_text(encoding="utf-8"))
    extra = json.loads(VARIANTS.read_text(encoding="utf-8")) if VARIANTS.exists() else []
    return seed["locations"] + [{"id": v["id"], "type": v["kind"], "name": v["name"],
                                 "description": v["description"]} for v in extra]


def prompt_for(loc: dict) -> str:
    if loc["id"] in SCENES:
        return (f"The reference is {loc['name']} on the town map ({loc['description']}). "
                f"Show: {SCENES[loc['id']]}. {SCENE_LAYOUT}")
    what = HOMES.get(loc["id"]) or FURNITURE.get(loc["type"]) or "furniture that fits the place"
    return f"The reference is the outside of {loc['name']} ({loc['description']}). Inside: {what}. {LAYOUT}"


def token() -> str:
    out = subprocess.run("gcloud auth print-access-token", shell=True, capture_output=True, text=True)
    return out.stdout.strip()


def gemini_image(refs: Path | list[Path], prompt: str, ratio: str, tries: int = 4,
                 model: str = MODEL, size: str = "") -> bytes | None:
    """One picture from Gemini, with the reference picture(s) sent first, in order. Waits
    and retries when Vertex AI says too many requests (429)."""
    refs = refs if isinstance(refs, list) else [refs]
    pics = [{"inlineData": {"mimeType": "image/jpeg" if r.suffix == ".jpg" else "image/png",
                            "data": base64.b64encode(r.read_bytes()).decode()}} for r in refs]
    body = {"contents": [{"role": "user", "parts": pics + [{"text": prompt}]}],
            "generationConfig": {"responseModalities": ["IMAGE", "TEXT"], "imageConfig": {"aspectRatio": ratio, **({"imageSize": size} if size else {})}}}
    for attempt in range(tries):
        req = urllib.request.Request(model_url(model), data=json.dumps(body).encode(),
                                     headers={"Authorization": "Bearer " + token(), "Content-Type": "application/json"})
        try:
            r = json.load(urllib.request.urlopen(req, timeout=300))
            parts = r["candidates"][0]["content"]["parts"]
            img = next((p["inlineData"]["data"] for p in parts if "inlineData" in p), None)
            if img:
                return base64.b64decode(img)
        except (OSError, KeyError, IndexError) as e:    # URLError, and read timeouts too
            print(f"  retry ({attempt + 1}/{tries}): {str(e)[:120]}", file=sys.stderr, flush=True)
        time.sleep(30 * (attempt + 1))
    return None


BACKDROP = (30, 23, 18)   # the room window's background (style.css .room-window)


def finish(raw: Path, out: Path) -> None:
    """Paint whatever is around the room (white or black, it varies) in the window's
    own dark colour, so every room sits on the same backdrop."""
    im = Image.open(raw).convert("RGB")
    if raw.stem in SCENES:              # an open-air scene fills the picture: nothing around it to paint
        im.save(out, quality=88)
        return
    w, h = im.size
    for corner in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        if im.getpixel(corner) != BACKDROP:
            ImageDraw.floodfill(im, corner, BACKDROP, thresh=60)
    # a white patch on an edge that the corners do not reach (a strip under the door, say)
    for x, y in [(x, y) for x in range(0, w, 4) for y in (0, h - 1)] + [(x, y) for y in range(0, h, 4) for x in (0, w - 1)]:
        if min(im.getpixel((x, y))) > 225:
            ImageDraw.floodfill(im, (x, y), BACKDROP, thresh=40)
    im.save(out, quality=88)


def generate(loc: dict) -> str:
    data = gemini_image(ROOT / "app/static/assets/locations" / f"{loc['id']}.png", prompt_for(loc), "4:3")
    if not data:
        return f"FAIL {loc['id']}"
    raw = RAW / f"{loc['id']}.png"
    raw.write_bytes(data)
    finish(raw, OUT / f"{loc['id']}.jpg")
    return f"ok   {loc['id']}"


# ---------------------------------------------------------------- where people can walk in a room
# Gemini paints the open floor white and everything else (walls, furniture) black, lined up with
# the room picture. It is shrunk to a small grid: app/static/assets/interiors/<id>_walk.png,
# one pixel per cell, white = floor. The page walks people only on white cells.
GRID_W, GRID_H = 64, 48
MASK_PROMPT = ("This is a top-down 3/4 view of a room in a game. Make a WALKABILITY MASK of it, exactly aligned "
               "with this picture (same size, same framing): paint pure white (#FFFFFF) every part of the open "
               "floor where a person could stand and walk, and pure black (#000000) everything else: walls, the "
               "back wall, furniture, counters, shelves, tables, chairs, beds, sacks, crates, stoves, and "
               "everything outside the room. The door opening in the bottom wall is white. Flat colours only, "
               "no shading, no outlines, no text.")
SCENE_MASK_PROMPT = ("This is a top-down 3/4 view of an open-air place in a game. Make a WALKABILITY MASK of it, exactly "
                     "aligned with this picture (same size, same framing): paint pure white (#FFFFFF) all open ground "
                     "where a person could stand and walk (paving, paths, grass), and pure black (#000000) everything "
                     "else: the fountain, benches, stalls, tables, flower beds, trees, lamps, crates, buildings and "
                     "water. Flat colours only, no shading, no outlines, no text.")


# Gemini sometimes paints a rug, a mat or the strip behind a counter black. Those boxes are set by
# hand in scripts/walk_fixes.json (fractions of the room picture) and opened as floor.
FIXES = Path(__file__).resolve().parent / "walk_fixes.json"


def open_fixes(m: Image.Image, loc_id: str) -> None:
    fixes = json.loads(FIXES.read_text(encoding="utf-8")).get(loc_id, []) if FIXES.exists() else []
    px = m.load()
    for x1, y1, x2, y2 in fixes:
        for y in range(round(y1 * GRID_H), round(y2 * GRID_H)):
            for x in range(round(x1 * GRID_W), round(x2 * GRID_W)):
                px[x, y] = 255
    # and the other way: strips painted white where nobody should stand (a flower bed, behind a bench)
    closed = json.loads(FIXES.read_text(encoding="utf-8")).get("_closed", {}) if FIXES.exists() else {}
    for x1, y1, x2, y2 in closed.get(loc_id, []):
        for y in range(round(y1 * GRID_H), round(y2 * GRID_H)):
            for x in range(round(x1 * GRID_W), round(x2 * GRID_W)):
                px[x, y] = 0


def cut_mask(raw: Path, out: Path, grid: Image.Image | None = None) -> None:
    """Shrink to the grid and keep only the biggest piece of floor (stray white specks on a
    wall or under the door are not somewhere you can get to). The top sixth is never floor: in a
    room it is the back wall, in a scene the houses or trees along the top edge. grid: a mask
    already cut (--fix-walk), instead of the raw one."""
    m = grid if grid is not None else \
        Image.open(raw).convert("L").resize((GRID_W, GRID_H), Image.BOX).point(lambda v: 255 if v > 150 else 0)
    px = m.load()
    for y in range(GRID_H // 6):
        for x in range(GRID_W):
            px[x, y] = 0
    open_fixes(m, out.stem[:-5])
    seen, best = set(), []
    for sy in range(GRID_H):
        for sx in range(GRID_W):
            if px[sx, sy] != 255 or (sx, sy) in seen:
                continue
            part, stack = [], [(sx, sy)]
            seen.add((sx, sy))
            while stack:
                x, y = stack.pop()
                part.append((x, y))
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if 0 <= nx < GRID_W and 0 <= ny < GRID_H and px[nx, ny] == 255 and (nx, ny) not in seen:
                        seen.add((nx, ny))
                        stack.append((nx, ny))
            if len(part) > len(best):
                best = part
    out_im = Image.new("L", (GRID_W, GRID_H), 0)
    for xy in best:
        out_im.putpixel(xy, 255)
    out_im.save(out)


def make_mask(loc_id: str) -> str:
    data = gemini_image(RAW / f"{loc_id}.png", SCENE_MASK_PROMPT if loc_id in SCENES else MASK_PROMPT, "4:3")
    if not data:
        return f"FAIL {loc_id} mask"
    raw = RAW / f"{loc_id}_mask.png"
    raw.write_bytes(data)
    cut_mask(raw, OUT / f"{loc_id}_walk.png")
    return f"ok   {loc_id} mask"


def main(ids: list[str]) -> None:
    if ids == ["--fix-walk"]:
        for walk in sorted(OUT.glob("*_walk.png")):
            cut_mask(walk, walk, Image.open(walk).convert("L").point(lambda v: 255 if v > 128 else 0))
        return
    if ids == ["--refinish"]:                   # redo the backdrop and grids from the saved pictures
        for raw in sorted(RAW.glob("*.png")):
            if raw.stem.endswith("_mask"):
                cut_mask(raw, OUT / f"{raw.stem[:-5]}_walk.png")
            else:
                finish(raw, OUT / f"{raw.stem}.jpg")
        return
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    locs = [l for l in all_locations() if l["type"] not in OPEN_AIR or l["id"] in SCENES]
    if ids and ids[0] == "--masks":             # floor grids for rooms that have none yet (or the ones named)
        todo = ids[1:] or [l["id"] for l in locs if not (OUT / f"{l['id']}_walk.png").exists()]
        with ThreadPoolExecutor(2) as pool:
            for line in pool.map(make_mask, todo):
                print(line, flush=True)
        return
    locs = [l for l in locs if l["id"] in ids] if ids else [l for l in locs if not (OUT / f"{l['id']}.jpg").exists()]
    with ThreadPoolExecutor(2) as pool:
        for line in pool.map(generate, locs):
            print(line, flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
