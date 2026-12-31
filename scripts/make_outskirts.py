"""Draw the land around the town: the town is the middle square of a 3 x 3 grid and the
eight squares around it are open land where new buildings can go later.

The picture covers the whole 3 x 3 area (the town picture is laid over the middle), so
it is drawn at half size to keep the download small; the browser stretches it back.
The creek and the lanes leading out of town come from data/world_seed.json, like the
town map, so the water and roads line up with the town picture at its edges.

    python scripts/make_outskirts.py      ->  app/static/assets/map/outskirts.webp
"""
from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from app import townmap                                              # noqa: E402
from make_placeholder_assets import ROAD, TEXTURES, _line, tiled   # noqa: E402

SCALE = 0.5           # picture size / world size


def draw(seed: dict) -> Path:
    m = seed["map"]
    W, H = m["width"], m["height"]
    k = SCALE
    WW, HH = round(3 * W * k), round(3 * H * k)

    def at(pts):                  # town coordinates -> picture pixels
        return [((x + W) * k, (y + H) * k) for x, y in pts]

    img = Image.new("RGBA", (WW, HH), (0, 0, 0, 0))    # the grass itself is a tile of its own under all this (grass.webp)
    rng = random.Random(23)

    # soft light and dark patches, like the town
    small = Image.new("RGBA", (WW // 8, HH // 8), (0, 0, 0, 0))
    sd = ImageDraw.Draw(small)
    for _ in range(90):
        x, y, r = rng.randint(0, WW // 8), rng.randint(0, HH // 8), rng.randint(8, 22)
        sd.ellipse([x - r, y - r * .7, x + r, y + r * .7],
                   fill=(255, 240, 160, 30) if rng.random() < .6 else (20, 50, 10, 12))
    small = small.filter(ImageFilter.GaussianBlur(5))
    fade = Image.new("L", small.size, 255)             # none along the town's edge nor at the end of the picture
    fd = ImageDraw.Draw(fade)
    fd.rectangle([WW // 24 - 9, HH // 24 - 9, WW // 12 + 9, HH // 12 + 9], fill=0)
    fd.rectangle([0, 0, WW // 8 - 1, HH // 8 - 1], outline=0, width=9)
    small.putalpha(ImageChops.multiply(small.getchannel("A"), fade.filter(ImageFilter.GaussianBlur(4))))
    img.alpha_composite(small.resize((WW, HH), Image.BICUBIC))

    # the creek, flowing on north and south
    over = Image.new("RGBA", (WW, HH), (0, 0, 0, 0))
    od = ImageDraw.Draw(over)
    for more, part, colour in ((16, 1, (104, 84, 52, 255)), (6, 1, (150, 130, 88, 255)),
                               (0, 1, (74, 134, 178, 255)), (0, .45, (110, 170, 206, 255))):
        for w in townmap.water_curves(m):              # colour by colour: no bank across the water where two stretches meet
            _line(od, at(w["points"]), round((w["width"] * part + more) * k), colour)
    img.alpha_composite(over)

    # the lanes leading out of town
    road = TEXTURES / "road.png"
    road_img = tiled(road, (WW, HH), round(150 * k)) if road.exists() else Image.new("RGB", (WW, HH), ROAD)
    curb = Image.new("RGBA", (WW, HH), (0, 0, 0, 0))
    cd = ImageDraw.Draw(curb)
    mask = Image.new("L", (WW, HH), 0)
    md = ImageDraw.Draw(mask)
    curves = [c for c in townmap.road_curves(m) if c["draw"]]
    for c in curves:
        pts = at(c["points"])
        # going on from a wider street of the town: it narrows bit by bit
        wide = max((o["width"] for o in curves if o is not c and c["points"][0] in (o["points"][0], o["points"][-1])), default=0)
        gone, reach = 0.0, 260.0
        for a, b in zip(c["points"], c["points"][1:]):
            n = max(1, round(math.dist(a, b) / 4))
            for i in range(n):
                x, y = a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n
                now = c["width"] + (wide - c["width"]) * max(0, 1 - (gone + math.dist(a, (x, y))) / reach) if wide > c["width"] else 0
                if now > c["width"]:
                    (px, py), = at([(x, y)])
                    for d, r in ((cd, (now + 8) / 2 * k), (md, now / 2 * k)):
                        d.ellipse([px - r, py - r, px + r, py + r], fill=(110, 82, 54, 255) if d is cd else 255)
            gone += math.dist(a, b)
        _line(cd, pts, round((c["width"] + 8) * k), (110, 82, 54, 255))
        _line(md, pts, round(c["width"] * k), 255)
    img.alpha_composite(curb)
    img.paste(road_img, (0, 0), mask)

    # (trees are not in here: drawTrees in village.js stands them clear of the roads you lay)
    out = ROOT / "app/static/assets" / m["outskirts"]
    img.save(out, quality=86, method=6)
    if (TEXTURES / "grass.png").exists():
        tiled(TEXTURES / "grass.png", (256, 256)).save(out.with_name("grass.webp"), quality=95, method=6)
    return out


if __name__ == "__main__":
    print(draw(json.loads((ROOT / "data/world_seed.json").read_text(encoding="utf-8"))))
