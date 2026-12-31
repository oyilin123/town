"""Draw the land beyond the picture made by make_outskirts.py: one square that repeats in every
direction without a seam, so the town can grow as far as the player likes.

It is laid out from the same corner as that picture. Like it, it is drawn at half size.

    python scripts/make_wilds.py      ->  app/static/assets/map/wilds.webp
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))


SCALE = 0.5
SIZE = (3072, 2048)           # world px: a whole number of grass tiles (256 px), or there is a seam


def draw() -> Path:
    k = SCALE
    W, H = round(SIZE[0] * k), round(SIZE[1] * k)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))      # only the light on it: the grass is a tile of its own (grass.webp)
    rng = random.Random(41)

    # soft light and dark patches, blurred with a border of themselves so they wrap too
    s, pad = 8, 32
    w, h = W // s, H // s
    small = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(small)
    for _ in range(16):
        x, y, r = rng.uniform(0, w), rng.uniform(0, h), rng.uniform(8, 20)
        fill = (255, 240, 160, 30) if rng.random() < .6 else (20, 50, 10, 12)
        for dx in (-w, 0, w):
            for dy in (-h, 0, h):
                sd.ellipse([x + dx - r, y + dy - r * .7, x + dx + r, y + dy + r * .7], fill=fill)
    big = Image.new("RGBA", (w + 2 * pad, h + 2 * pad))
    for dx in (-w, 0, w):
        for dy in (-h, 0, h):
            big.paste(small, (pad + dx, pad + dy))
    big = big.filter(ImageFilter.GaussianBlur(5)).resize(((w + 2 * pad) * s, (h + 2 * pad) * s), Image.BICUBIC)
    img.alpha_composite(big.crop((pad * s, pad * s, pad * s + W, pad * s + H)))

    # (trees are not in here: drawTrees in village.js)
    out = ROOT / "app/static/assets/map/wilds.webp"
    img.save(out, quality=86, method=6)
    return out


if __name__ == "__main__":
    print(draw())
