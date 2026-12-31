"""Rub out the thin white cut-out line left around the rooms.

The rooms were cut from a drawing on white and laid on a dark ground, which left
a light rim on the outside of the walls (and, in a few, stray lines out in the
dark). Starting from the dark margin, this eats light grey pixels inwards and
stops at the wall's own dark outline.

    python scripts/clean_interior_edges.py [name ...]
"""
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOMS = Path(__file__).resolve().parent.parent / "app/static/assets/interiors"


# Grey stone or grey boards: only the whitest pixels can be the line.
STONE = {"house_v4": 175, "fishing_hut": 150}
# Clean as drawn: a stone chimney, a glass roof and a door knob would be taken
# for the line.
KEEP = {"tavern", "greenhouse", "house_v5"}


def near(im, colour, tol):
    r, g, b = ImageChops.difference(im, Image.new("RGB", im.size, colour)).split()
    worst = ImageChops.lighter(ImageChops.lighter(r, g), b)
    return worst.point(lambda v: 255 if v <= tol else 0)


def outside(mask):
    """The part of the mask that reaches the edge of the picture."""
    w, h = mask.size
    pad = Image.new("L", (w + 2, h + 2), 255)
    pad.paste(mask, (1, 1))
    ImageDraw.floodfill(pad, (0, 0), 128)
    return pad.crop((1, 1, w + 1, h + 1)).point(lambda v: 255 if v == 128 else 0)


def clean(im, rounds=3, bright=110):
    w, h = im.size
    corners = sorted(im.getpixel(p) for p in ((3, 3), (w - 4, 3), (3, h - 4), (w - 4, h - 4)))
    ground = corners[1]
    if max(ground) > 60:
        return None  # an open-air scene, no dark margin
    dark = near(im, ground, 12)
    r, g, b = im.split()
    top = ImageChops.lighter(ImageChops.lighter(r, g), b)
    low = ImageChops.darker(ImageChops.darker(r, g), b)
    grey = ImageChops.subtract(top, low).point(lambda v: 255 if v < 40 else 0)
    # Only the bright line itself, then the faint pixels right beside it: the
    # walls' own dull wood and stone must stay whole.
    line = ImageChops.darker(grey, top.point(lambda v: 255 if v > bright else 0))
    faint = ImageChops.darker(grey, top.point(lambda v: 255 if v > 44 else 0))
    out = first = outside(dark)
    for _ in range(rounds):
        core = ImageChops.darker(out.filter(ImageFilter.MaxFilter(7)), line)
        core = ImageChops.subtract(core, out)
        rim = ImageChops.darker(core.filter(ImageFilter.MaxFilter(5)), faint)
        rubbed = ImageChops.lighter(core, rim)
        out = ImageChops.lighter(outside(ImageChops.lighter(ImageChops.lighter(dark, out), rubbed)), rubbed)
    res = im.copy()
    res.paste(ground, mask=out)
    return res, ImageChops.subtract(out, first).histogram()[255]


if __name__ == "__main__":
    for path in sorted(ROOMS.glob("*.jpg")):
        if sys.argv[1:] and path.stem not in sys.argv[1:]:
            continue
        if path.stem in KEEP:
            continue
        done = clean(Image.open(path).convert("RGB"), bright=STONE.get(path.stem, 110))
        if done and done[1] > 100:
            done[0].save(path, quality=92)
            print(path.stem, done[1])
