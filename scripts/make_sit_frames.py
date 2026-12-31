"""Someone sitting, seen from the side or from behind. Makes npcs/sit/<id>.png from the standing strip
(npcs/stand/, front | left | right | back): a strip of four frames, left | right | back | lap.

Side-on: the upper body stays as it is, the thigh lies flat towards what they face and the shin hangs
from the knee, all one connected shape with the same clothes. From behind: the body down to the seat of
their trousers or skirt, rounded, no legs (they are in front of them). The lap is only the thighs of someone who faces
you, foreshortened, laid over the cut-out puppet's body (village.js puppetHTML). In the others the lowest point
that rests on the seat is at SEAT_Y of the height, whoever it is.

It also makes npcs/eat/<id>.png (left | right): the same two side views without the hand in front of the
body. At a table that arm is a moving one that takes the food to the mouth (village.js eatArm).

    .venv/Scripts/python scripts/make_sit_frames.py            all of them
"""
import json
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1] / "app/static/assets/npcs"
W, H = 96, 144
SEAT_Y = 0.82                 # keep in step with SEAT_Y in static/js/village.js
THICK = 13                    # how thick a thigh is, px
REACH = 12                    # how far the knee is in front of the standing leg, px


def hips(npc_id: str) -> tuple[int, int]:
    """(hip, knee) rows, from the rig's joints where there is one."""
    p = ROOT / "rig" / f"{npc_id}.json"
    hip, knee = 0.75, 0.87
    if p.exists():
        d = json.loads(p.read_text(encoding="utf-8"))
        j, size = d.get("joints") or {}, d.get("cell") or [0, 0]
        if j.get("hip") and j.get("knee") and size[1]:
            hip, knee = j["hip"][1] / size[1], j["knee"][1] / size[1]
    hip = min(0.78, max(0.70, hip))
    return round(hip * H), round(min(0.90, max(hip + 0.09, knee)) * H)


def leg_span(img: Image.Image, top: int, bottom: int) -> tuple[int, int]:
    """Left and right edge of the legs: the usual ones over those rows (a hand beside them is left out)."""
    a, spans = img.getchannel("A"), []
    mid = None
    for y in range(bottom, top - 1, -1):                       # upwards from the knee: legs only down there
        xs = [x for x in range(W) if a.getpixel((x, y)) > 128]
        if not xs:
            continue
        runs, start = [], xs[0]
        for p, q in zip(xs, xs[1:] + [999]):
            if q - p > 2:
                runs.append((start, p))
                start = q
        run = max(runs, key=lambda r: r[1] - r[0]) if mid is None else min(runs, key=lambda r: abs((r[0] + r[1]) / 2 - mid))
        mid = (run[0] + run[1]) / 2
        spans.append(run)
    spans = spans[:max(1, len(spans) * 2 // 3)]
    lo, hi = sorted(s[0] for s in spans), sorted(s[1] for s in spans)
    return lo[len(lo) // 2], hi[len(hi) // 2] + 1


def outline(img: Image.Image, colour=(38, 24, 34, 255)) -> Image.Image:
    """A dark edge inside the shape, like the rest of the drawing has."""
    a, out = img.getchannel("A"), img.copy()
    for y in range(H):
        for x in range(W):
            if a.getpixel((x, y)) > 128 and any(not (0 <= x + i < W and 0 <= y + j < H) or a.getpixel((x + i, y + j)) <= 128
                                                for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                out.putpixel((x, y), colour)
    return out


def cut_corners(part: Image.Image, corners: str, r: int) -> None:
    w, h = part.size
    for y in range(r):
        for x in range(r):
            if (r - x - 0.5) ** 2 + (r - y - 0.5) ** 2 > r * r:
                for name, at in (("tl", (x, y)), ("tr", (w - 1 - x, y)), ("bl", (x, h - 1 - y)), ("br", (w - 1 - x, h - 1 - y))):
                    if name in corners:
                        part.putpixel(at, (0, 0, 0, 0))


def side(img: Image.Image, hip: int, knee: int) -> Image.Image:
    """The frame that looks right, sat down."""
    feet = img.getchannel("A").getbbox()[3]
    x0, x1 = leg_span(img, hip + 2, knee)
    end = min(W - 1, x1 + REACH)
    upper = img.crop((x0, hip, x1, knee)).rotate(90, expand=True)              # their front becomes the top
    thigh = upper.resize((end - x0, THICK), Image.NEAREST)
    solid = Image.new("RGBA", thigh.size, thigh.getpixel((thigh.width // 2, THICK // 2)))
    solid.putalpha(255)
    solid.paste(thigh, (0, 0), thigh.getchannel("A").point(lambda v: 255 if v > 128 else 0))
    cut_corners(solid, "tr", 5)
    cut_corners(solid, "bl", 4)
    foot = img.crop((x0 - 2, knee, min(W, x1 + 6), feet))
    foot = foot.crop(foot.getchannel("A").getbbox())
    shin = foot.resize((max(11, round(foot.width * 0.72)), foot.height), Image.NEAREST)
    top = hip - 2
    legs = Image.new("RGBA", (W, H))
    sx = min(W - shin.width, end - shin.width + 2)
    legs.paste(shin, (sx, top + THICK - 2), shin)
    legs.paste(solid, (x0, top), solid)
    out = Image.new("RGBA", (W, H))
    out.alpha_composite(outline(legs))
    body = img.crop((0, 0, W, hip))
    out.alpha_composite(body, (0, 0))
    return level(out, top + THICK)


def back(img: Image.Image, hip: int, knee: int) -> Image.Image:
    a = img.getchannel("A").point(lambda v: 255 if v > 128 else 0)
    legs = a.crop((0, knee, W, knee + 9)).getbbox()             # both legs, below the hands
    x0, x1 = legs[0], legs[2]
    seat = hip + 7
    out = Image.new("RGBA", (W, H))
    bottom = Image.new("RGBA", (W, H))
    low = img.crop((x0, hip, x1, seat)).resize((x1 - x0 + 4, seat - hip), Image.NEAREST)
    cut_corners(low, "blbr", 4)
    bottom.paste(low, (x0 - 2, hip), low)
    out.alpha_composite(outline(bottom))
    out.alpha_composite(img.crop((0, 0, W, hip)), (0, 0))
    return level(out, seat)


def lap(img: Image.Image, hip: int, knee: int) -> Image.Image:
    a = img.getchannel("A").point(lambda v: 255 if v > 128 else 0)
    low = a.crop((0, knee, W, knee + 9)).getbbox()
    x0, x1 = low[0], low[2]
    wide, tall = round((x1 - x0) * 1.12) + 2, 15
    part = img.crop((x0, hip, x1, knee)).resize((wide, tall), Image.NEAREST)
    fill = part.getpixel((wide // 4, tall // 2))
    solid = Image.new("RGBA", part.size, fill[:3] + (255,))
    solid.paste(part, (0, 0), part.getchannel("A").point(lambda v: 255 if v > 128 else 0))
    for y in range(tall):                                       # the knees are nearest to the light
        k = 0.92 + 0.30 * y / tall if y < tall - 3 else 0.80
        for x in range(wide):
            r, g, b, al = solid.getpixel((x, y))
            solid.putpixel((x, y), (min(255, int(r * k)), min(255, int(g * k)), min(255, int(b * k)), al))
    cut_corners(solid, "tltr", 5)
    cut_corners(solid, "blbr", 4)
    for y in range(tall - 6, tall):                             # between the two knees
        solid.putpixel((wide // 2, y), (38, 24, 34, 255))
    out = Image.new("RGBA", (W, H))
    out.paste(solid, ((x0 + x1 - wide) // 2, hip - 5), solid)
    return outline(out)


def level(img: Image.Image, seat: int) -> Image.Image:
    """Moved up or down so that what rests on the seat is at SEAT_Y."""
    out = Image.new("RGBA", (W, H))
    dy = round(SEAT_Y * H) - seat
    out.paste(img, (0, dy))
    return out


def make(npc_id: str) -> Image.Image:
    s = Image.open(ROOT / "stand" / f"{npc_id}.png").convert("RGBA")
    hip, knee = hips(npc_id)
    frame = lambda i: s.crop((i * W, 0, (i + 1) * W, H))                       # noqa: E731
    flip = lambda im: im.transpose(Image.FLIP_LEFT_RIGHT)                     # noqa: E731
    strip = Image.new("RGBA", (4 * W, H))
    strip.paste(flip(side(flip(frame(1)), hip, knee)), (0, 0))
    strip.paste(side(frame(2), hip, knee), (W, 0))
    strip.paste(back(frame(3), hip, knee), (2 * W, 0))
    strip.paste(lap(frame(0), hip, knee), (3 * W, 0))
    return strip


def free_hand(img: Image.Image, neck: int, lap_top: int) -> Image.Image:
    """The side view that looks right, without the forearm and hand in front of the body."""
    img = img.copy()
    a = img.getchannel("A")
    right = lambda y: max((x for x in range(W) if a.getpixel((x, y)) > 128), default=0)      # noqa: E731
    edge = max(right(y) for y in range(neck + 3, neck + 7))                                   # the chest
    edge = min(70, max(62, edge))
    knee = max(right(y) for y in range(lap_top + 4, lap_top + 9))
    for y in range(neck + 5, lap_top + 3):
        keep = edge if y < lap_top else max(edge, knee)
        if right(y) <= keep:
            continue
        last = keep
        if y < lap_top:                                     # a waist, and the inside of the arm beyond the gap: that goes too
            gap = next((x for x in range(keep, keep - 7, -1) if a.getpixel((x, y)) <= 128), None)
            while gap is not None and a.getpixel((gap, y)) <= 128:
                gap -= 1
            last = keep if gap is None else gap
        for x in range(last + 1, W):
            img.putpixel((x, y), (0, 0, 0, 0))
        if y < lap_top:
            img.putpixel((last, y), (38, 24, 34, 255))
    return img


def eat(npc_id: str, strip: Image.Image) -> Image.Image:
    """From the strip make() gives."""
    hip, _ = hips(npc_id)
    d = json.loads((ROOT / "rig" / f"{npc_id}.json").read_text(encoding="utf-8"))
    dy = round(SEAT_Y * H) - (hip - 2 + THICK)
    neck, lap_top = round(d["joints"]["neck"][1] / d["cell"][1] * H) + dy, hip - 2 + dy
    flip = lambda im: im.transpose(Image.FLIP_LEFT_RIGHT)                     # noqa: E731
    out = Image.new("RGBA", (2 * W, H))
    out.paste(flip(free_hand(flip(strip.crop((0, 0, W, H))), neck, lap_top)), (0, 0))
    out.paste(free_hand(strip.crop((W, 0, 2 * W, H)), neck, lap_top), (W, 0))
    return out


def save(npc_id: str) -> None:
    for name in ("sit", "eat"):
        (ROOT / name).mkdir(exist_ok=True)
    strip = make(npc_id)
    strip.save(ROOT / "sit" / f"{npc_id}.png", optimize=True)
    if (ROOT / "rig" / f"{npc_id}.json").exists():
        eat(npc_id, strip).save(ROOT / "eat" / f"{npc_id}.png", optimize=True)


if __name__ == "__main__":
    for p in sorted((ROOT / "stand").glob("*.png")):
        if len(sys.argv) < 2 or p.stem in sys.argv[1:]:
            save(p.stem)
            print(p.stem, *hips(p.stem))
