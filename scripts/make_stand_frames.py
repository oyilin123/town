"""Standing pictures from the walk sheets: every frame of a walk sheet is a step (one foot in the
air), so someone who stopped looked frozen mid-step. This makes npcs/stand/<id>.png, a strip of
four frames (down, left, right, up; the same cell size), both feet on the ground:

- down / up: the planted leg is mirrored over to the other side;
- left / right: the frame with the legs together, its shins replaced by two straight ones.

    python scripts/make_stand_frames.py            all of them
    python scripts/make_stand_frames.py --sheet out.png   also a contact sheet to look at
"""
import argparse
from pathlib import Path

from PIL import Image, ImageEnhance, ImageOps

NPCS = Path(__file__).resolve().parents[1] / "app/static/assets/npcs"
SOLID = 128
# where the side view's legs are replaced from (fraction of the height): under the hands; skirts,
# aprons and long coats are kept down to their hem
KNEE = 0.80
HEM = {"grace": .885, "ivy": .85, "naomi": .85, "inez": .90, "martha": .89, "vera": .92, "beatrice": .92,
       "henry": .83, "leo": .83, "silas": .85, "rhonda": .87, "carol": .83, "bob": .82}


def box(im, y0, y1):
    """Bounding box of what is solid between two rows."""
    a = im.getchannel("A").point(lambda v: 255 if v > SOLID else 0)
    b = a.crop((0, y0, im.width, y1)).getbbox()
    return (b[0], b[1] + y0, b[2], b[3] + y0) if b else None


def runs(im, y):
    """Solid stretches of one row: [(x0, x1), ...]."""
    out, start = [], None
    for x in range(im.width + 1):
        on = x < im.width and im.getpixel((x, y))[3] > SOLID
        if on and start is None:
            start = x
        if not on and start is not None:
            out.append((start, x))
            start = None
    return out


def planted(im):
    """(leg side, axis): which half the foot on the ground is in, and the line between the legs."""
    w, h = im.size
    bottom = box(im, int(h * .7), h)
    foot = box(im, bottom[3] - 4, bottom[3])
    legs = box(im, int(h * .86), int(h * .95))
    axis = (legs[0] + legs[2]) / 2
    return ("right" if (foot[0] + foot[2]) / 2 > axis else "left"), axis


def front(im, knee=.80):
    """Both feet down: from the knee on, the planted side is mirrored onto the other."""
    w, h = im.size
    side, axis = planted(im)
    y0 = int(h * knee)
    twin = ImageOps.mirror(im)
    shift = round(2 * axis - w)                      # x -> 2 * axis - x
    out = im.copy()
    for y in range(y0, h):
        for x in range(w):
            other = x < axis if side == "right" else x >= axis
            if not other:
                continue
            sx = x - shift
            # hands and cuffs beside the legs stay: only what is near the middle changes
            if abs(x - axis) > w * .17:
                continue
            out.putpixel((x, y), twin.getpixel((sx, y)) if 0 <= sx < w else (0, 0, 0, 0))
    return out


def shin(front_im, knee):
    """The planted lower leg cut out of the front picture, its shoe drawn out to a toe on the left."""
    w, h = front_im.size
    side, axis = planted(front_im)
    y0, bottom = int(h * knee), box(front_im, int(h * .7), h)[3]
    ax = round(axis)
    leg = front_im.crop((ax, y0, w, bottom) if side == "right" else (0, y0, ax, bottom))
    b = box(leg, max(0, leg.height - 12), leg.height)
    leg = leg.crop((max(0, b[0] - 1), 0, min(leg.width, b[2] + 1), leg.height))
    if side == "left":
        leg = ImageOps.mirror(leg)
    toe = 4
    out = Image.new("RGBA", (leg.width + toe, leg.height))
    shoe = 7
    out.paste(leg.crop((0, 0, leg.width, leg.height - shoe)), (toe, 0))
    s = leg.crop((0, leg.height - shoe, leg.width, leg.height)).resize((leg.width + toe, shoe), Image.NEAREST)
    out.paste(s, (0, leg.height - shoe))
    return out, toe


def sideways(im, front_im, knee):
    """Seen from the side, facing left: two straight shins under the thighs."""
    w, h = im.size
    y0 = int(h * knee)
    leg, toe = shin(front_im, knee)
    ground = box(front_im, int(h * .7), h)[3]
    spans = [r for r in runs(im, y0) if r[1] - r[0] > 3]
    a, b = min(r[0] for r in spans), max(r[1] for r in spans)
    lw = leg.width - toe
    out = im.copy()
    out.paste((0, 0, 0, 0), (0, y0, w, h))
    mid = (a + b) / 2
    gap = min(max(3, (b - a - lw)), 6)
    near, far = round(mid - gap / 2 - lw / 2) - toe, round(mid + gap / 2 - lw / 2) - toe
    dark = ImageEnhance.Brightness(leg.convert("RGB")).enhance(.72).convert("RGBA")
    dark.putalpha(leg.getchannel("A"))
    out.alpha_composite(dark, (far, ground - leg.height - 1))
    out.alpha_composite(leg, (near, ground - leg.height))
    return out


def stand(sheet, knee=KNEE):
    w, h = sheet.width // 4, sheet.height // 4
    cell = lambda r, c: sheet.crop((c * w, r * h, (c + 1) * w, (r + 1) * h))  # noqa: E731
    spread = lambda im: (lambda b: b[2] - b[0])(box(im, int(h * .8), h))      # noqa: E731
    down, up = cell(0, 0), cell(3, 0)
    left = min((cell(1, c) for c in range(4)), key=spread)
    right = ImageOps.mirror(min((cell(2, c) for c in range(4)), key=spread))
    out = Image.new("RGBA", (w * 4, h))
    for i, f in enumerate((front(down), sideways(left, down, knee), ImageOps.mirror(sideways(right, down, knee)), front(up))):
        out.paste(f, (i * w, 0))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheet")
    args = ap.parse_args()
    (NPCS / "stand").mkdir(exist_ok=True)
    made = []
    for f in sorted((NPCS / "walk").glob("*.png")):
        s = stand(Image.open(f).convert("RGBA"), HEM.get(f.stem, KNEE))
        s.save(NPCS / "stand" / f.name, optimize=True)
        made.append(s)
    print(f"{len(made)} standing strips")
    if args.sheet:
        w, h = made[0].size
        page = Image.new("RGB", (w * 4, h * -(-len(made) // 4)), (190, 170, 150))
        for i, s in enumerate(made):
            page.paste(s, (i % 4 * w, i // 4 * h), s)
        page.save(args.sheet)


if __name__ == "__main__":
    main()
