"""Draw the village map from the layout in data/world_seed.json, plus simple
placeholder buildings and characters.

The MAP is always drawn by this script, because roads and lots must line up
exactly with the building coordinates. To give it the Flow art style, generate
two seamless textures in Flow and save them as
    data/textures/grass.png   data/textures/road.png
and they are tiled automatically.

Buildings and characters drawn here are placeholders only. Replace them with
Flow images via scripts/import_flow_images.py (it overwrites the same files).

    python scripts/make_placeholder_assets.py            # map + missing placeholders
    python scripts/make_placeholder_assets.py --all      # also redraw existing placeholders
"""
import argparse
import hashlib
import json
import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "app" / "static" / "assets"
SEED = ROOT / "data" / "world_seed.json"
sys.path.insert(0, str(ROOT))
TEXTURES = ROOT / "data" / "textures"
FONT_FILES = ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf",
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]

GRASS, ROAD, SIDEWALK, LOT = (148, 192, 110), (196, 178, 140), (222, 210, 182), (170, 204, 128)
OUTLINE = (70, 55, 45)


def font(size):
    for f in FONT_FILES:
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def tiled(texture: Path, size, tile_px=256):
    tile = Image.open(texture).convert("RGB")
    tile = tile.resize((tile_px, tile_px), Image.LANCZOS)
    out = Image.new("RGB", size)
    for x in range(0, size[0], tile_px):
        for y in range(0, size[1], tile_px):
            out.paste(tile, (x, y))
    return out


# ---------------------------------------------------------------- map
def _line(draw, pts, width, fill):
    """Thick polyline with round joins and ends."""
    pts = [(round(x), round(y)) for x, y in pts]
    draw.line(pts, fill=fill, width=width, joint="curve")
    r = width / 2
    for x, y in (pts[0], pts[-1]):
        draw.ellipse([x - r, y - r, x + r, y + r], fill=fill)


def _segments_cross(p1, p2, p3, p4):
    """Intersection point of segments p1-p2 and p3-p4, or None."""
    d = (p2[0] - p1[0]) * (p4[1] - p3[1]) - (p2[1] - p1[1]) * (p4[0] - p3[0])
    if d == 0:
        return None
    t = ((p3[0] - p1[0]) * (p4[1] - p3[1]) - (p3[1] - p1[1]) * (p4[0] - p3[0])) / d
    u = ((p3[0] - p1[0]) * (p2[1] - p1[1]) - (p3[1] - p1[1]) * (p2[0] - p1[0])) / d
    if 0 <= t <= 1 and 0 <= u <= 1:
        return p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1]), math.atan2(p2[1] - p1[1], p2[0] - p1[0])
    return None


def _bridge(img, x, y, angle, length, width):
    """Wooden bridge centred on (x, y), running along `angle` (radians)."""
    w, h = int(length), int(width)
    b = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(b)
    d.rectangle([0, 3, w - 1, h - 4], fill=(150, 104, 62), outline=(84, 56, 34), width=2)
    for px in range(4, w - 4, 9):
        d.line([px, 4, px, h - 5], fill=(118, 80, 46), width=2)
    for ry in (1, h - 3):
        d.rectangle([0, ry - 2, w - 1, ry + 1], fill=(96, 64, 38))
    b = b.rotate(-math.degrees(angle), expand=True, resample=Image.BICUBIC)
    img.alpha_composite(b, (round(x - b.width / 2), round(y - b.height / 2)))


def lamp():
    """A street lamp, a picture of its own: village.js (drawLamps) stands it beside the roads, in one depth
    order with the people, its lantern higher than their heads."""
    img = Image.new("RGBA", (15, 50), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    dark, iron, shine = (34, 32, 40), (62, 60, 72), (112, 110, 126)
    d.ellipse([1, 46, 13, 49], fill=(30, 40, 16, 90))                              # shadow
    d.rectangle([6, 13, 8, 46], fill=iron)                                       # post
    d.line([6, 13, 6, 46], fill=shine)
    d.line([8, 13, 8, 46], fill=dark)
    d.rectangle([5, 41, 9, 47], fill=iron, outline=dark)                         # foot
    d.rectangle([4, 46, 10, 48], fill=iron, outline=dark)
    d.rectangle([5, 27, 9, 28], fill=dark)                                       # ring
    d.rectangle([4, 12, 10, 13], fill=dark)                                      # lantern
    d.polygon([(3, 5), (11, 5), (10, 12), (4, 12)], fill=(255, 214, 112), outline=dark)
    d.rectangle([6, 6, 8, 10], fill=(255, 244, 196))
    d.polygon([(2, 5), (12, 5), (9, 2), (5, 2)], fill=iron, outline=dark)
    d.rectangle([6, 0, 8, 2], fill=dark)
    out = ASSETS / "map" / "lamp.png"
    img.resize((30, 100), Image.NEAREST).save(out)
    return out


def draw_map(seed):
    """Background picture: grass, creek, curved roads, bridges, door paths,
    lots. Roads and doors come from app/townmap.py, the same geometry
    people walk on, so the picture and the walking always agree."""
    from app import townmap

    m = seed["map"]
    W, H = m["width"], m["height"]
    grass_tex, road_tex = TEXTURES / "grass.png", TEXTURES / "road.png"
    img = (tiled(grass_tex, (W, H)) if grass_tex.exists() else Image.new("RGB", (W, H), GRASS)).convert("RGBA")
    road_img = tiled(road_tex, (W, H), 150) if road_tex.exists() else Image.new("RGB", (W, H), ROAD)
    rng = random.Random(m.get("scatter", {}).get("seed", 7))

    # soft light/dark patches so the grass is not one flat tile
    patches = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pd = ImageDraw.Draw(patches)
    for _ in range(26):
        x, y, r = rng.randint(0, W), rng.randint(0, H), rng.randint(120, 300)
        pd.ellipse([x - r, y - r * .7, x + r, y + r * .7],
                   fill=(255, 240, 160, 22) if rng.random() < .5 else (20, 50, 10, 26))
    patches = patches.filter(ImageFilter.GaussianBlur(60))
    inner = Image.new("L", (W, H), 0)                  # they fade out towards the edge, where the open land goes on
    ImageDraw.Draw(inner).rectangle([110, 110, W - 110, H - 110], fill=255)
    patches.putalpha(ImageChops.multiply(patches.getchannel("A"), inner.filter(ImageFilter.GaussianBlur(45))))
    img.alpha_composite(patches)

    over = Image.new("RGBA", (W, H), (0, 0, 0, 0))     # things drawn on top of the grass
    od = ImageDraw.Draw(over)

    # creek
    creeks = townmap.water_curves(m)
    for more, part, colour in ((16, 1, (104, 84, 52, 255)), (6, 1, (150, 130, 88, 255)),
                               (0, 1, (74, 134, 178, 255)), (0, .45, (110, 170, 206, 255))):
        for w in creeks:                               # colour by colour: no bank across the water where two stretches meet
            _line(od, w["points"], int(w["width"] * part) + more, colour)
    img.alpha_composite(over)

    # roads + door footpaths, through a mask so the road texture shows
    nav = townmap.build_nav(m, seed["locations"])
    curves = [c for c in townmap.road_curves(m) if c["draw"]]
    curb = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    cd = ImageDraw.Draw(curb)
    mask = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(mask)
    p = m["plaza"]
    for c in curves:
        _line(cd, c["points"], c["width"] + 8, (110, 82, 54, 255))
        _line(md, c["points"], c["width"], 255)
    for fp in nav["footpaths"]:                # door, any bends, the road
        _line(cd, fp, 24, (110, 82, 54, 255))
        _line(md, fp, 18, 255)
    cd.ellipse([p["cx"] - p["r"] - 5, p["cy"] - p["r"] - 5, p["cx"] + p["r"] + 5, p["cy"] + p["r"] + 5],
               fill=(110, 82, 54, 255))
    md.ellipse([p["cx"] - p["r"], p["cy"] - p["r"], p["cx"] + p["r"], p["cy"] + p["r"]], fill=255)
    img.alpha_composite(curb)
    img.paste(road_img, (0, 0), mask)

    # bridges where a road crosses the creek
    for w in creeks:
        for c in curves:
            for p1, p2 in zip(c["points"], c["points"][1:]):
                for q1, q2 in zip(w["points"], w["points"][1:]):
                    hit = _segments_cross(p1, p2, q1, q2)
                    if hit:
                        _bridge(img, hit[0], hit[1], hit[2], w["width"] + 46, c["width"] + 10)

    # building lots (soft shadow) and reserved empty lots (stakes + string)
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    for loc in seed["locations"]:
        x1, y1, x2, y2 = loc["x"], loc["y"], loc["x"] + loc["width"], loc["y"] + loc["height"]
        if loc["type"] != "plaza":
            sd.ellipse([x1 - 6, y2 - 40, x2 + 6, y2 + 14], fill=(30, 50, 14, 70))
    img.alpha_composite(shade.filter(ImageFilter.GaussianBlur(6)))
    od = ImageDraw.Draw(img)
    for lot in m.get("lots", []):
        x1, y1, x2, y2 = lot["x"], lot["y"], lot["x"] + lot["width"], lot["y"] + lot["height"]
        worn = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(worn).rounded_rectangle([x1, y1, x2, y2], radius=24, fill=(196, 170, 110, 70))
        img.alpha_composite(worn.filter(ImageFilter.GaussianBlur(8)))
        od = ImageDraw.Draw(img)
        for a, b in (((x1, y1), (x2, y1)), ((x2, y1), (x2, y2)), ((x2, y2), (x1, y2)), ((x1, y2), (x1, y1))):
            n = max(1, int(math.dist(a, b) // 14))
            for k in range(0, n, 2):          # dashed rope
                p1 = (a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n - 6)
                p2 = (a[0] + (b[0] - a[0]) * (k + 1) / n, a[1] + (b[1] - a[1]) * (k + 1) / n - 6)
                od.line([p1, p2], fill=(236, 226, 196), width=2)
        for sx, sy in ((x1, y1), (x2, y1), (x1, y2), (x2, y2)):
            od.rectangle([sx - 3, sy - 12, sx + 3, sy + 2], fill=(120, 86, 52))
        cx = (x1 + x2) / 2
        od.rectangle([cx - 2, y2 - 34, cx + 2, y2 - 8], fill=(110, 78, 46))                 # sign
        od.rectangle([cx - 22, y2 - 50, cx + 22, y2 - 30], fill=(214, 182, 128), outline=(110, 78, 46), width=2)
        od.line([cx - 14, y2 - 43, cx + 14, y2 - 43], fill=(120, 86, 52), width=2)
        od.line([cx - 10, y2 - 37, cx + 10, y2 - 37], fill=(120, 86, 52), width=2)

    # (no trees in here: scripts/make_trees.py, and drawTrees in village.js)
    out = ASSETS / "map" / "village.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out)
    return out


# ---------------------------------------------------------------- buildings
STYLE = {  # type: (wall, roof, icon)
    "house": (None, None, ""), "bakery": ((250, 228, 190), (196, 80, 60), "🍞"),
    "cafe": ((230, 205, 175), (110, 70, 40), "☕"), "town_hall": ((235, 230, 215), (90, 100, 120), "🏛"),
    "school": ((240, 200, 160), (170, 60, 50), "✎"), "gym": ((200, 210, 220), (60, 70, 90), "💪"),
    "store": ((235, 225, 200), (60, 130, 90), "🛒"), "flower": ((250, 235, 240), (220, 110, 150), "✿"),
    "salon": ((245, 230, 245), (150, 90, 170), "✂"), "library": ((215, 215, 235), (70, 80, 140), "📖"),
    "tavern": ((200, 160, 120), (110, 60, 40), "🍺"), "clinic": ((250, 250, 250), (200, 60, 60), "✚"),
    "post": ((240, 225, 190), (210, 150, 40), "✉"), "cinema": ((60, 50, 70), (180, 40, 60), "🎬"),
    "museum": ((230, 225, 210), (120, 110, 100), "🏺"), "hotel": ((240, 215, 190), (170, 90, 50), "🛏"),
    "workshop": ((205, 170, 125), (120, 85, 50), "🔨"), "apartment": ((225, 210, 195), (120, 100, 110), ""),
    "chapel": ((250, 250, 245), (120, 130, 160), "✝"), "music_hall": ((230, 215, 235), (80, 60, 120), "♪"),
}
HOUSE_COLORS = [((255, 225, 230), (215, 100, 130)), ((215, 230, 250), (70, 110, 180)),
                ((225, 245, 220), (80, 150, 90)), ((255, 245, 200), (215, 165, 50)),
                ((250, 250, 250), (130, 140, 150)), ((230, 160, 140), (140, 60, 50)),
                ((240, 230, 210), (160, 120, 80))]


def pick(seq, key):
    return seq[int(hashlib.md5(key.encode()).hexdigest(), 16) % len(seq)]


def building(loc):
    w, h, t = loc["width"], loc["height"], loc["type"]
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    if t == "plaza":
        d.ellipse([4, 4, w - 4, h - 4], fill=(205, 205, 200), outline=(140, 140, 135), width=4)
        d.ellipse([w * .25, h * .25, w * .75, h * .75], fill=(120, 180, 225), outline=(90, 130, 170), width=3)
        d.ellipse([w * .44, h * .38, w * .56, h * .62], fill=(200, 230, 250))
    elif t in ("park", "fair", "farm", "pool"):
        d.rounded_rectangle([0, 0, w - 1, h - 1], radius=12,
                            fill={"park": (120, 175, 95), "fair": (215, 190, 140),
                                  "farm": (180, 150, 95), "pool": (225, 220, 210)}[t], outline=OUTLINE, width=2)
        if t == "park":
            d.ellipse([w * .55, h * .45, w * .9, h * .85], fill=(120, 180, 225))
            for tx in (0.15, 0.32, 0.45):
                d.ellipse([w * tx - 18, 15, w * tx + 18, 51], fill=(80, 135, 70))
            d.rectangle([w * .12, h * .7, w * .35, h * .76], fill=(140, 95, 60))  # bench
        elif t == "fair":
            for i, c in enumerate([(220, 70, 60), (240, 180, 50), (70, 130, 200)]):
                x = 20 + i * (w - 40) / 3
                d.polygon([(x, h * .6), (x + 45, h * .2), (x + 90, h * .6)], fill=c, outline=OUTLINE)
            d.rectangle([w * .7, h * .15, w * .95, h * .5], fill=(140, 90, 60))  # stage
        elif t == "farm":
            for i in range(6):
                d.rectangle([w * .42 + i * 26, 15, w * .42 + i * 26 + 16, h - 15], fill=(110, 150, 70))
            d.rectangle([12, h * .35, w * .35, h - 12], fill=(185, 50, 45), outline=OUTLINE, width=2)
            d.polygon([(6, h * .38), (w * .185 + 6, 10), (w * .35 + 6, h * .38)], fill=(150, 40, 35), outline=OUTLINE)
            d.rectangle([w * .14, h * .62, w * .23, h - 12], fill=(240, 230, 210))
        else:  # pool
            d.rounded_rectangle([18, 18, w - 18, h - 30], radius=10, fill=(90, 180, 230), outline=(60, 130, 180), width=3)
    else:
        wall, roof, icon = STYLE.get(t, STYLE["house"])
        if t == "house" or wall is None:
            wall, roof = pick(HOUSE_COLORS, loc["id"])
        roof_h = int(h * (0.28 if t in ("apartment", "cinema", "town_hall", "gym") else 0.4))
        d.rectangle([6, roof_h, w - 7, h - 1], fill=wall, outline=OUTLINE, width=2)
        if t in ("apartment", "cinema", "gym", "town_hall"):
            d.rectangle([0, roof_h - 16, w - 1, roof_h], fill=roof, outline=OUTLINE, width=2)
        else:
            d.polygon([(0, roof_h + 4), (w / 2, 4), (w - 1, roof_h + 4)], fill=roof, outline=OUTLINE)
        if t == "chapel":
            d.polygon([(w / 2 - 10, 30), (w / 2, -2), (w / 2 + 10, 30)], fill=roof)
        if t == "school":
            d.rectangle([w / 2 - 18, 0, w / 2 + 18, roof_h], fill=wall, outline=OUTLINE, width=2)
            d.ellipse([w / 2 - 10, 8, w / 2 + 10, 28], fill=(250, 250, 250), outline=OUTLINE)
        if t == "town_hall":
            for cx in range(30, w - 20, 45):
                d.rectangle([cx, roof_h + 8, cx + 10, h - 30], fill=(250, 248, 240), outline=OUTLINE)
        # windows
        rows = 3 if t == "apartment" else 1
        for r in range(rows):
            wy = roof_h + 14 + r * ((h - roof_h - 40) // rows)
            for wx in (w * .14, w * .72):
                d.rectangle([wx, wy, wx + w * .14, wy + 18], fill=(170, 210, 240), outline=OUTLINE)
        # door
        d.rectangle([w / 2 - 12, h - 34, w / 2 + 12, h - 1], fill=(120, 80, 50), outline=OUTLINE)
        if t in ("store", "bakery", "flower", "cafe"):  # awning
            for i in range(8):
                x = 6 + i * (w - 12) / 8
                d.rectangle([x, roof_h + 2, x + (w - 12) / 8, roof_h + 12],
                            fill=roof if i % 2 else (250, 250, 245))

    # no name on the picture: the web page draws the label (Flow images have no text either)
    out = ASSETS / "locations" / f"{loc['id']}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)


# ---------------------------------------------------------------- people
LOOKS = {  # skin, hair colour, hair style, top, bottom, extra
    "alice": ((250, 220, 195), (200, 120, 60), "ponytail", (250, 250, 245), (180, 90, 80), "chef"),
    "bob":   ((235, 195, 160), (60, 40, 30), "short", (110, 80, 60), (60, 70, 90), "apron"),
    "carol": ((250, 225, 205), (30, 25, 25), "bob", (90, 120, 100), (70, 60, 60), "glasses"),
    "dave":  ((215, 170, 130), (120, 80, 40), "short", (80, 120, 170), (90, 75, 60), "straw_hat"),
    "eve":   ((245, 215, 190), (70, 45, 35), "bun", (250, 250, 250), (90, 100, 130), "coat"),
    "frank": ((240, 205, 175), (150, 150, 150), "bald", (60, 60, 90), (50, 50, 70), "tie"),
    "grace": ((250, 225, 200), (230, 190, 100), "long", (240, 170, 180), (110, 120, 170), ""),
    "henry": ((220, 170, 130), (90, 50, 30), "beard", (130, 40, 40), (60, 50, 45), "apron"),
    "ivy":   ((250, 225, 210), (170, 60, 50), "long", (200, 120, 180), (240, 230, 240), "flower"),
    "jack":  ((235, 200, 165), (40, 30, 25), "short", (60, 110, 180), (50, 60, 80), "cap"),
    "player": ((245, 210, 180), (60, 40, 30), "short", (240, 180, 40), (60, 70, 100), ""),
}


def person(pid, npc=None):
    """64x96 pixel-style sprite, drawn on a 32x48 grid and scaled 2x."""
    skin, hair, style, top, bottom, extra = LOOKS.get(pid) or (
        (240, 205, 175), pick([(40, 30, 25), (120, 70, 40), (200, 160, 90)], pid), "short",
        pick([(200, 80, 80), (80, 140, 200), (90, 160, 100), (180, 120, 200)], pid + "t"),
        (60, 60, 80), "")
    s = Image.new("RGBA", (32, 48), (0, 0, 0, 0))
    d = ImageDraw.Draw(s)
    if style in ("long",):
        d.rectangle([9, 6, 22, 24], fill=hair)                     # hair behind
    d.rectangle([10, 6, 21, 17], fill=skin)                        # face
    d.point([(13, 11), (18, 11)], fill=(40, 30, 30))               # eyes
    d.line([14, 14, 17, 14], fill=(180, 90, 90))                   # mouth
    if style != "bald":
        d.rectangle([9, 4, 22, 7], fill=hair)                      # fringe
        d.rectangle([9, 4, 10, 11], fill=hair)
        d.rectangle([21, 4, 22, 11], fill=hair)
    else:
        d.rectangle([9, 8, 10, 12], fill=hair)
        d.rectangle([21, 8, 22, 12], fill=hair)
    if style == "ponytail":
        d.rectangle([22, 6, 25, 16], fill=hair)
    if style == "bun":
        d.ellipse([13, 0, 18, 5], fill=hair)
    if style == "bob":
        d.rectangle([8, 5, 10, 16], fill=hair)
        d.rectangle([21, 5, 23, 16], fill=hair)
    if style == "beard":
        d.rectangle([10, 14, 21, 18], fill=hair)
    d.rectangle([12, 18, 19, 19], fill=skin)                       # neck
    d.rectangle([8, 20, 23, 34], fill=top)                         # body
    d.rectangle([5, 21, 7, 32], fill=top)                          # arms
    d.rectangle([24, 21, 26, 32], fill=top)
    d.rectangle([5, 33, 7, 35], fill=skin)                         # hands
    d.rectangle([24, 33, 26, 35], fill=skin)
    d.rectangle([9, 35, 22, 43], fill=bottom)                      # legs
    d.line([15, 37, 15, 43], fill=(0, 0, 0, 0))
    d.rectangle([9, 44, 14, 46], fill=(60, 45, 35))                # shoes
    d.rectangle([17, 44, 22, 46], fill=(60, 45, 35))
    if extra == "chef":
        d.rectangle([10, 0, 21, 4], fill=(255, 255, 255), outline=(200, 200, 200))
    if extra == "apron":
        d.rectangle([11, 24, 20, 38], fill=(240, 235, 220))
    if extra == "glasses":
        d.rectangle([12, 10, 15, 12], outline=(40, 40, 40))
        d.rectangle([17, 10, 20, 12], outline=(40, 40, 40))
    if extra == "straw_hat":
        d.rectangle([6, 4, 25, 5], fill=(230, 200, 110))
        d.rectangle([10, 0, 21, 4], fill=(230, 200, 110))
    if extra == "coat":
        d.rectangle([8, 20, 23, 38], fill=(250, 250, 250), outline=(200, 200, 210))
        d.line([15, 21, 15, 30], fill=(80, 140, 180))              # stethoscope
    if extra == "tie":
        d.rectangle([15, 20, 16, 28], fill=(200, 50, 50))
    if extra == "flower":
        d.ellipse([20, 3, 24, 7], fill=(255, 120, 160))
    if extra == "cap":
        d.rectangle([9, 2, 22, 5], fill=(40, 70, 140))
        d.rectangle([9, 5, 25, 6], fill=(40, 70, 140))
    out = ASSETS / "npcs" / f"{pid}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    s.resize((64, 96), Image.NEAREST).save(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="redraw placeholders even if a file exists")
    args = ap.parse_args()
    seed = json.loads(SEED.read_text(encoding="utf-8"))
    print("map:", draw_map(seed), lamp())
    for loc in seed["locations"]:
        if args.all or not (ASSETS / "locations" / f"{loc['id']}.png").exists():
            building(loc)
    for pid in [n["id"] for n in seed["npcs"]] + ["player"]:
        if args.all or not (ASSETS / "npcs" / f"{pid}.png").exists():
            person(pid)
    print("done")


if __name__ == "__main__":
    main()
