"""Outside pictures for the buildings god mode can put up along a new road, so new houses and
shops do not all copy one of the town's own buildings. The list is data/building_variants.json
(id, kind, name, map size, door, ...); this script draws each one's outside picture with Gemini
on Vertex AI, with two of the town's buildings as the style reference, and cuts it out like
scripts/import_flow_images.py does (flat background flood-filled away, fitted to the lot at 2x,
standing on the bottom edge).

    python scripts/make_building_variants.py               # every variant that has no picture yet
    python scripts/make_building_variants.py house_v2      # just these (redo)
    python scripts/make_building_variants.py --cut         # only cut again from the saved raw pictures
    python scripts/make_building_variants.py --sheet       # contact sheet, outsides and insides

Each "door" in the json (offset from the lot's top-left, map px) was measured by hand on the
cut picture (the sheet marks it with a red dot): the model does not always put the door in the middle.
The insides, floor grids and seats are made by the usual scripts, which read the same json:
    python scripts/make_interiors_ai.py house_v1 ... ; python scripts/make_interiors_ai.py --masks house_v1 ...
    python scripts/find_seats.py house_v1 ...
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_flow_images import fit, remove_background  # noqa: E402
from make_interiors_ai import gemini_image  # noqa: E402

VARIANTS = ROOT / "data/building_variants.json"
ASSETS = ROOT / "app/static/assets"
RAW = Path("D:/flow_assets/variants_raw")
WORK = Path("D:/ai-town-work/buildings")

# what each one looks like from outside, and which of the town's buildings set the style
LOOKS = {
    "house_v1": ("a small thatched-roof cottage: a thick golden-brown straw thatch roof, cream whitewashed walls, "
                 "small round-topped windows, a green wooden front door, a low stone wall and a few sunflowers",
                 ["alice_home", "carol_home"]),
    "house_v2": ("a narrow two-storey red brick townhouse: tall, with a dark grey slate roof, white window frames on "
                 "both floors, a black front door with a fanlight and two stone steps, a chimney, ivy on one side",
                 ["frank_home", "bob_home"]),
    "house_v3": ("a log cabin: walls of stacked round brown logs, a steep dark green shingle roof, a stone chimney, "
                 "a small covered front porch with a bench, a stack of firewood beside it",
                 ["carol_home", "player_home"]),
    "house_v4": ("a grey fieldstone farmhouse: walls of rough grey and beige stones, a red-brown tile roof with a "
                 "dormer window, blue wooden shutters, a wooden front door, a cart wheel and hay bale beside it",
                 ["player_home", "frank_home"]),
    "house_v5": ("a tall narrow timber-framed house: white plaster between dark wooden beams, three floors stacked "
                 "with the upper floor jutting out a little, a steep orange roof, flower boxes full of red and yellow "
                 "flowers under every window, a small arched front door",
                 ["alice_home", "bob_home"]),
    "bookshop": ("a bookshop: a dark green painted shop front with a big display window full of stacked books, a "
                 "hanging sign with an open book on it, a bookcart of second-hand books outside, a lantern, a "
                 "brown tile roof",
                 ["bakery", "flower_shop"]),
    "tea_house": ("a tea house: a wooden building with a wide curved dark roof with upturned eaves, red paper lanterns "
                  "hanging at the front, sliding wooden lattice doors, a small stone lantern and a potted maple tree, "
                  "a hanging sign with a teacup",
                  ["cafe", "flower_shop"]),
    "ice_cream": ("an ice-cream parlour: a cheerful pastel pink and mint shop front with a striped pink-and-white "
                  "awning, a giant ice-cream cone sign on the roof, a display window with cones, a small outdoor "
                  "table with a parasol and two chairs, a warm orange roof",
                  ["bakery", "cafe"]),
    "cemetery": ("a small old village graveyard seen from above at the same angle: a low dark iron fence all round "
                 "a square plot of grass, rows of grey headstones and a few stone crosses, a tall bare autumn tree, "
                 "fallen leaves, a stone path from the gate up the middle, a wrought-iron GATE in the MIDDLE of the "
                 "bottom fence (instead of a front door). Peaceful, not scary",
                 ["park", "chapel"]),
    "windmill": ("a tall old wooden windmill: a round tapering stone-and-timber tower with four big wooden sails with "
                 "canvas, a cone roof, a front door at the bottom with flour sacks stacked beside it",
                 ["workshop", "frank_home"]),
    "fire_station": ("a small village fire station: red brick walls, a big red wooden garage door with a little "
                     "red fire engine visible, a bell tower on top with a brass bell, a hose reel and a ladder on the wall",
                     ["post_office", "clinic"]),
    "toy_shop": ("a toy shop: a bright painted shop front in yellow and blue, a display window full of teddy bears, "
                 "wooden trains and dolls, a hanging sign with a toy rocking horse, a kite on the roof, balloons by the door",
                 ["bakery", "flower_shop"]),
    "bathhouse": ("a village bathhouse: a wide wooden building with a curved tiled roof, steam rising from a chimney, "
                  "a short fabric curtain (noren) over the front door, wooden buckets stacked outside, a lantern",
                  ["cafe", "salon"]),
    "greenhouse": ("a Victorian greenhouse: a white-painted iron frame with glass panes, a pitched glass roof, green "
                   "plants, tomatoes and flowers visible inside, a glass double door, clay pots and a watering can outside",
                   ["flower_shop", "bakery"]),
    "fishing_hut": ("a fishing hut: a small weathered wooden shack with a tin roof, fishing nets and rods hanging on "
                    "the walls, a rowing oar, a barrel and a crate of fish, a small lantern, a few reeds at the base",
                    ["workshop", "carol_home"]),
}

PROMPT = ("Pictures 1 and 2 are two buildings from a cozy autumn pixel-art life-sim town: three-quarter top-down "
          "view, clean dark outlines, soft shading, warm autumn palette with orange leaves, small pumpkins and "
          "plants around the base. Draw ONE NEW building in exactly that art style, scale, detail level and camera "
          "angle: {what}. The front of the building faces the viewer and its front door is in the MIDDLE of the "
          "front wall, at the bottom centre of the building, with a short step or path going straight down from "
          "it. The whole building fits inside the picture with a clear margin on every side, nothing cut off. "
          "Plain flat magenta #FF00FF background all around, with nothing else on it: no ground tile, no grass "
          "patch, no cast shadow, no sticker border, no white outline, no text, no people, no animals.")


def variants() -> list[dict]:
    return json.loads(VARIANTS.read_text(encoding="utf-8"))


def ref_on_white(loc_id: str) -> Path:
    """A town building on white (its transparent pixels would read as black to the model)."""
    out = RAW / f"_ref_{loc_id}.png"
    if not out.exists():
        im = Image.open(ASSETS / "locations" / f"{loc_id}.png").convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        bg.convert("RGB").save(out)
    return out


def is_key(c) -> bool:
    """Magenta (or a magenta-tinted edge pixel): red and blue both well above green."""
    r, g, b = c[:3]
    return r > 120 and b > 110 and g < min(r, b) - 55 and abs(r - b) < 90


# smoke, steam and glass are see-through in the drawing, so they come out tinted by the magenta
# behind them: there such lilac pixels are turned grey-blue, as if there were nothing behind them
SEE_THROUGH = {"house_v3", "bathhouse", "greenhouse"}


def untint(px, w: int, h: int) -> None:
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a and ((r > g + 12 and b > g + 12 and abs(r - b) < 45)                # lilac glass
                      or (y < h * 0.35 and r + g + b > 450 and r > g + 8 and r > b             # pinkish steam
                          and max(r, g, b) - min(r, g, b) < 70)):                          # over the roof
                v = (r + g + b) // 3
                px[x, y] = (v - 6, v + 2, v + 10, a)


def cut(v: dict) -> None:
    raw = Image.open(RAW / f"{v['id']}.png").convert("RGBA")
    im = remove_background(raw, tolerance=60)
    px = im.load()
    w, h = im.size
    # magenta left in gaps the flood could not reach (between fence posts, under eaves)
    for y in range(h):
        for x in range(w):
            if px[x, y][3] and is_key(px[x, y]):
                px[x, y] = (0, 0, 0, 0)
    if v["id"] in SEE_THROUGH:
        untint(px, w, h)
    # a pinkish fringe along the cut: drop edge pixels that lean magenta, twice
    for _ in range(2):
        drop = []
        for y in range(1, h - 1):
            for x in range(1, w - 1):
                c = px[x, y]
                if c[3] and any(px[x + dx, y + dy][3] == 0 for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                    r, g, b = c[:3]
                    if r + b > 2 * g + 120 and b > g + 40:
                        drop.append((x, y))
        for xy in drop:
            px[xy] = (0, 0, 0, 0)
    out = fit(im, (v["width"] * 2, v["height"] * 2))
    out.save(ASSETS / v["image"])


def draw(v: dict) -> str:
    what, refs = LOOKS[v["id"]]
    data = gemini_image([ref_on_white(r) for r in refs], PROMPT.format(what=what), "1:1")
    if not data:
        return f"FAIL {v['id']}"
    (RAW / f"{v['id']}.png").write_bytes(data)
    cut(v)
    return f"ok   {v['id']}"


def sheet() -> Path:
    """Every variant: the outside (red dot = the json's door) over the inside (green = floor grid)."""
    from PIL import ImageDraw
    vs = variants()
    cell, cols = 300, 5
    rows = (len(vs) + cols - 1) // cols
    out = Image.new("RGB", (cell * cols, (cell * 2 + 24) * rows), (122, 160, 104))
    d = ImageDraw.Draw(out)
    for i, v in enumerate(vs):
        ox, oy = (i % cols) * cell, (i // cols) * (cell * 2 + 24)
        ext = Image.open(ASSETS / v["image"]).convert("RGBA")
        ext.thumbnail((cell - 10, cell - 10))
        ex, ey = ox + (cell - ext.width) // 2, oy + cell - ext.height - 5
        out.paste(ext, (ex, ey), ext)
        k = ext.width / v["width"]
        dx, dy = ex + v["door"]["x"] * k, ey + v["door"]["y"] * k
        d.ellipse((dx - 4, dy - 4, dx + 4, dy + 4), fill=(255, 0, 0))
        if v.get("interior") and (ASSETS / v["interior"]).exists():
            room = Image.open(ASSETS / v["interior"]).convert("RGB")
            room.thumbnail((cell - 10, cell - 10))
            if (ASSETS / v["floor"]).exists():
                g = Image.open(ASSETS / v["floor"]).convert("L").resize(room.size, Image.NEAREST)
                room = Image.composite(Image.blend(room, Image.new("RGB", room.size, (0, 255, 0)), 0.35), room, g)
            out.paste(room, (ox + 5, oy + cell + 5))
        else:
            d.text((ox + 10, oy + cell + 20), "(open air: no inside)", fill=(0, 0, 0))
        d.text((ox + 6, oy + cell * 2 + 6), v["id"], fill=(0, 0, 0))
    WORK.mkdir(parents=True, exist_ok=True)
    path = WORK / "sheet.png"
    out.save(path)
    return path


def main(args: list[str]) -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    vs = variants()
    if args == ["--sheet"]:
        return print("sheet:", sheet())
    if args == ["--cut"]:
        for v in vs:
            if (RAW / f"{v['id']}.png").exists():
                cut(v)
        return
    todo = [v for v in vs if v["id"] in args] if args else [v for v in vs if not (ASSETS / v["image"]).exists()]
    with ThreadPoolExecutor(2) as pool:          # two at a time (Vertex AI limits bursts)
        for line in pool.map(draw, todo):
            print(line, flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
