"""The pieces of the open-air scenes that turn (facilities.js): the Ferris wheel and the two carousels.

Gemini painted each place once more without its wheel or horses (RAW/parts/<name>_out.png, from the crop
<name>_in.png whose box in the scene is in <name>.box). This cuts out only what changed, with a soft edge,
so it can lie over the scene as an empty wheel frame / an empty deck; and one horse, free of its background.
Writes static/assets/interiors/parts/*.webp.   python scripts/make_scene_parts.py"""
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).parent))
from make_interiors_ai import OUT, RAW  # noqa: E402

PARTS = RAW / "parts"
TO = OUT / "parts"
# the horse, round its outline (in the square's carousel crop, 1024 x 1024)
HORSE = [(12, 205), (18, 150), (35, 108), (75, 98), (105, 118), (140, 118), (172, 114), (192, 114), (212, 118), (222, 70), (240, 40),
         (262, 14), (285, 8), (300, 22), (335, 40), (352, 85), (345, 108), (322, 108), (305, 98), (298, 130), (300, 165), (328, 205),
         (330, 250), (318, 285), (285, 285), (270, 258), (268, 285), (228, 285), (235, 250), (262, 232), (240, 205), (200, 205), (165, 205),
         (135, 215), (120, 235), (148, 280), (140, 288), (105, 285), (100, 240), (80, 245), (78, 292), (45, 297), (48, 250), (60, 212),
         (60, 190), (30, 212)]


def changed(a: Image.Image, b: Image.Image, level: int) -> Image.Image:
    r, g, bl = ImageChops.difference(a, b).split()
    return ImageChops.lighter(ImageChops.lighter(r, g), bl).point(lambda v: 255 if v > level else 0)


def patch(name: str) -> None:
    a, b = (Image.open(PARTS / f"{name}_{s}.png").convert("RGB") for s in ("in", "out"))
    m = changed(a.filter(ImageFilter.GaussianBlur(2)), b.filter(ImageFilter.GaussianBlur(2)), 30)
    m = m.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(17)).filter(ImageFilter.GaussianBlur(4))
    edge = Image.new("L", m.size, 0)
    edge.paste(255, (14, 14, m.width - 14, m.height - 14))
    b.putalpha(ImageChops.multiply(m, edge.filter(ImageFilter.GaussianBlur(5))))
    b.resize((640, 640), Image.LANCZOS).save(TO / f"{name}.webp", quality=88)


def horse() -> None:
    a, b = (Image.open(PARTS / f"square_carousel_{s}.png").convert("RGB") for s in ("in", "out"))
    x0, y0, f = 401, 597, 1 / 1.6
    m = Image.new("L", a.size, 0)
    ImageDraw.Draw(m).polygon([(x0 + x * f, y0 + y * f) for x, y in HORSE], fill=255)
    d = changed(a, b, 34).filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(3))
    ImageDraw.Draw(d).rectangle((0, 0, 1024, y0 + 190 * f), fill=255)
    h = a.copy()
    h.putalpha(ImageChops.multiply(m, d))
    h = h.crop((x0 - 2, y0, x0 + 222, y0 + 187))
    px, todo, seen = h.load(), [], set()                        # wood left along the outline: eaten away from outside
    for x in range(h.width):
        for y in range(h.height):
            if px[x, y][3] < 128:
                todo.append((x, y, 0))
    while todo:                                                 # (a few pixels deep at most, and never the red saddle)
        x, y, deep = todo.pop(0)
        for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if n in seen or not (0 <= n[0] < h.width and 0 <= n[1] < h.height):
                continue
            r, g, b_, al = px[n]
            if al >= 128 and deep < 5 and r - b_ > 26 and r > 74 and not (80 <= n[0] <= 146 and 66 <= n[1] <= 116):
                seen.add(n)
                px[n] = (r, g, b_, 0)
                todo.append((*n, deep + 1))
    al = h.getchannel("A").filter(ImageFilter.GaussianBlur(0.6))
    h.putalpha(al)
    h.save(TO / "horse.webp", quality=92)


if __name__ == "__main__":
    TO.mkdir(exist_ok=True)
    for n in ("fair_wheel", "fair_carousel", "square_carousel"):
        patch(n)
    horse()
