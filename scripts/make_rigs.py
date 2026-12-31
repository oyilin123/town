"""Cut-out (paper puppet) rigs: every character cut into parts with joints, so eating, reading,
writing, lifting... are one set of motions shared by everyone (app/static/js/village.js puppet()).

How a rig is made
  1. Gemini (image generation on Vertex AI) redraws the character in the rig TEMPLATE pose
     (data/templates/rig_template.png): standing, facing you, arms held out from the body, empty
     hands. With the arms away from the body nothing is hidden behind them, so the torso is whole
     and the arms come off cleanly. One picture per character (about $0.13), once.
  2. This script keys out the magenta, scales the figure to the height of the character's walk
     frames, and cuts it:
        head        everything above the neck (hair, hats), taken from the walk frame so the
                    face is the same one the character walks with
        torso       neck to hip
        legs_upper  hip to knee          legs_lower  knee to the floor
        arm_{l,r}_upper  shoulder to elbow    arm_{l,r}_lower  elbow to wrist    hand_{l,r}
     The arms are what lies outside the gap between arm and body (and, above the armpit, outside a
     slanted shoulder line); the wrist is where the sleeve colour turns into the hand colour.
     "l" and "r" are the left and right of the picture.
  3. Every part is a full-size layer (RIG_W x RIG_H) in one PNG strip, so the page stacks them with
     `inset: 0` and nests them (upper arm > forearm > hand > what the hand holds): turning the upper
     arm carries the rest. <id>.json has the joints and each arm's "rest" turn (arm hanging down).

    python scripts/make_rigs.py              # every character with a walk sheet and no rig yet
    python scripts/make_rigs.py lily bob     # just these (draw again)
    python scripts/make_rigs.py --recut      # only cut again from the saved drawings (free)
    python scripts/make_rigs.py --preview    # also a check sheet (D:/ai-town-work/rig_preview.png)

Output: app/static/assets/npcs/rig/<id>.png and <id>.json.
"""
from __future__ import annotations

import json
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from make_sprites_ai import CELL_H, CELL_W, OUT as WALK, SRC, _feet_spread, is_key  # noqa: E402

RAW = Path("D:/flow_assets/rig_raw")
RIG = ROOT / "app/static/assets/npcs/rig"
POSE_TEMPLATE = ROOT / "data/templates/rig_template.png"
RIG_W, RIG_H = 144, CELL_H          # wider than a walk cell: the arms are held out
LAYERS = ["legs_upper", "legs_lower", "torso", "head",
          "arm_l_upper", "arm_l_lower", "hand_l", "arm_r_upper", "arm_r_lower", "hand_r"]
NECK, HIP, KNEE = 0.47, 0.75, 0.86  # of the figure's height, from the top (same template for all)
HANG = 6                            # degrees out from straight down when the arms hang
ALPHA = 40

TEMPLATE_PROMPT = (
    "Redraw this pixel-art game character standing still and facing the viewer, in a puppet 'A-pose': "
    "both arms straight and held out from the body at about 30 degrees, so there is a clear gap of "
    "background between each arm and the body from the armpit down to the hand; hands relaxed, "
    "palms towards the legs; legs straight, feet a little apart, toes towards the viewer. The whole "
    "torso, both sides of the shirt and the waist are fully drawn (nothing hidden behind the arms). "
    "Same face, hair, clothes, colours, proportions and pixel-art style. One single character, full "
    "body, centred, on a plain flat magenta #FF00FF background. No shadow, no text, no frame.")
DRAW_PROMPT = (
    "Picture 1 is a game character. Picture 2 is a TEMPLATE: a character standing in a puppet A-pose "
    "(arms straight and held out from the body at about 30 degrees, a clear gap between each arm and "
    "the body, legs straight, feet a little apart). Redraw the template with the character from picture "
    "1: EXACTLY the same pose, body size, head size, arm length and position as the template, the same "
    "plain flat magenta #FF00FF background. Only the character changes: same face, hair, clothes and "
    "colours as picture 1, in the same pixel-art style. If the character holds something in picture 1, "
    "leave it out: empty hands. Long hair falls behind the shoulders and never touches or covers the "
    "arms; bags and straps stay on the body, not on the arms. Full body, feet visible, no shadow, no "
    "text, no frame.")


# ---------------------------------------------------------------- drawing
def draw(cid: str) -> bool:
    from make_interiors_ai import gemini_image
    RAW.mkdir(parents=True, exist_ok=True)
    data = gemini_image([SRC / f"{cid}.png", POSE_TEMPLATE], DRAW_PROMPT, "3:4")
    if data:
        (RAW / f"{cid}.png").write_bytes(data)
    return bool(data)


# ---------------------------------------------------------------- the figure
def _solid(px, x, y) -> bool:
    return px[x, y][3] > ALPHA


def _runs(px, y, w) -> list[tuple[int, int]]:
    out, s = [], None
    for x in range(w):
        on = px[x, y][3] > ALPHA
        if on and s is None:
            s = x
        if not on and s is not None:
            out.append((s, x - 1))
            s = None
    if s is not None:
        out.append((s, w - 1))
    return out


def base_frame(cid: str) -> Image.Image:
    """The front walk frame with the feet closest together: the height and place to match."""
    sheet = Image.open(WALK / f"{cid}.png").convert("RGBA")
    frames = [sheet.crop((c * CELL_W, 0, (c + 1) * CELL_W, CELL_H)) for c in range(4)]
    return min(frames, key=_feet_spread)


def keyed(cid: str) -> Image.Image:
    """The A-pose drawing at full size, without its magenta, cropped to the figure."""
    im = Image.open(RAW / f"{cid}.png").convert("RGBA")
    px = im.load()
    for y in range(im.height):
        for x in range(im.width):
            r, g, b, _ = px[x, y]
            if is_key(r, g, b):
                px[x, y] = (0, 0, 0, 0)
            elif r > 120 and b > 120 and g < r - 40 and g < b - 40:     # pink fringe
                px[x, y] = (min(r, g + 40), g, min(b, g + 40), 255)
    return im.crop(im.getbbox())


def figure(cid: str, info: dict | None = None) -> Image.Image:
    """The drawing without its magenta, as tall as the walk frames, feet on the floor, centred.
    `info` gets the scale and offset from the full-size drawing (for the portrait)."""
    fig = big = keyed(cid)
    # as tall as their walk frames; before they have any, as tall as everyone's (140 of 144 px)
    bb = base_frame(cid).getbbox() if (WALK / f"{cid}.png").exists() else (0, CELL_H - 141, 0, CELL_H - 1)
    k = (bb[3] - bb[1]) / fig.height
    fig = fig.resize((max(1, round(fig.width * k)), max(1, round(fig.height * k))), Image.NEAREST)
    if fig.width > RIG_W - 2:
        s = (RIG_W - 2) / fig.width
        fig = fig.resize((RIG_W - 2, round(fig.height * s)), Image.NEAREST)
    out = Image.new("RGBA", (RIG_W, RIG_H))
    ox, oy = (RIG_W - fig.width) // 2, bb[3] - fig.height
    out.alpha_composite(fig, (ox, oy))
    if info is not None:
        info.update(k=fig.width / big.width, ox=ox, oy=oy, big=big)
    return out


# ---------------------------------------------------------------- cutting
def _colour_gap(a, b) -> float:
    return sum(abs(x - y) for x, y in zip(a[:3], b[:3]))


def cut(fig: Image.Image) -> tuple[dict[str, Image.Image], dict]:
    px = fig.load()
    top, bottom = fig.getbbox()[1], fig.getbbox()[3]
    h = bottom - top
    neck, hip, knee = round(top + NECK * h), round(top + HIP * h), round(top + KNEE * h)
    legs = [r for y in range(hip + 2, knee) for r in _runs(px, y, RIG_W)]
    cx = (min(a for a, _ in legs) + max(b for _, b in legs)) / 2
    arm_px = {"l": set(), "r": set()}
    joints = {"cx": round(cx, 1), "neck": [round(cx, 1), neck], "hip": [round(cx, 1), hip],
              "knee": [round(cx, 1), knee], "top": top, "bottom": bottom}
    for s, d in (("l", -1), ("r", 1)):
        # rows where arm and body are apart: the arm is the run beyond the body's run
        gaps = {}
        for y in range(neck, hip):                       # arms only: the legs have gaps too
            if gaps and y - max(gaps) > 3:               # the arm has ended; below it the legs part
                break
            runs = _runs(px, y, RIG_W)
            body = min(runs, key=lambda r: 0 if r[0] <= cx <= r[1] else min(abs(r[0] - cx), abs(r[1] - cx)), default=None)
            if not body:
                continue
            outer = [r for r in runs if (r[1] < body[0] if d < 0 else r[0] > body[1])]
            if not gaps and sum(b - a + 1 for a, b in outer) < 3:   # a stray speck is no arm
                outer = []
            if outer:
                near = max(outer, key=lambda r: r[1]) if d < 0 else min(outer, key=lambda r: r[0])
                gaps[y] = ((near[1] + body[0]) / 2) if d < 0 else ((body[1] + near[0]) / 2)
                for a, b in outer:
                    arm_px[s].update((x, y) for x in range(a, b + 1))
        if not gaps:
            raise ValueError(f"no gap between the {s} arm and the body")
        # in each column the arm is the lowest stretch: hair lying on top of it is not arm
        by_col = {}
        for x, y in arm_px[s]:
            by_col.setdefault(x, []).append(y)
        keep = set()
        for x, ys in by_col.items():
            ys.sort(reverse=True)
            run = [ys[0]]
            for y in ys[1:]:
                if y != run[-1] - 1 or len(run) > 0.13 * h:
                    break
                run.append(y)
            keep.update((x, y) for y in run)
        arm_px[s] = keep
        armpit_y = min(gaps)
        gx = gaps[armpit_y]
        cols = {}
        for x, y in arm_px[s]:
            cols[x] = cols.get(x, 0) + 1
        thick = sorted(cols.values())[len(cols) * 3 // 4] if cols else 8     # fingers are thinner
        # above the armpit the arm joins the shoulder: everything beyond a line slanting outwards
        for y in range(max(top, armpit_y - round(thick * 1.4)), armpit_y):   # shoulders can sit above the neck line
            line = gx + d * (armpit_y - y) * 0.6
            for x in range(RIG_W):
                if _solid(px, x, y) and (x - line) * d > 0:
                    arm_px[s].add((x, y))
        sh = (gx + d * thick * 0.35, armpit_y - thick * 0.5)
        far = sorted(arm_px[s], key=lambda p: -math.hypot(p[0] - sh[0], p[1] - sh[1]))[:max(3, len(arm_px[s]) // 25)]
        tip = (sum(p[0] for p in far) / len(far), sum(p[1] for p in far) / len(far))
        length = math.hypot(tip[0] - sh[0], tip[1] - sh[1])
        ux, uy = (tip[0] - sh[0]) / length, (tip[1] - sh[1]) / length
        # only what lies along the arm is arm: long hair over the shoulder stays behind
        reach = thick * 0.65 + 2
        arm_px[s] = {p for p in arm_px[s]
                     if abs((p[0] - sh[0]) * uy - (p[1] - sh[1]) * ux) <= reach
                     and -thick <= (p[0] - sh[0]) * ux + (p[1] - sh[1]) * uy <= length + thick}
        t_of = {p: ((p[0] - sh[0]) * ux + (p[1] - sh[1]) * uy) / length for p in arm_px[s]}
        # the wrist: walking back from the fingertips, where the colour stops being the hand's
        bins = {}
        for p, t in t_of.items():
            bins.setdefault(round(t * 40), []).append(px[p])
        avg = {k: tuple(sum(c[i] for c in v) / len(v) for i in range(3)) for k, v in bins.items()}
        keys = sorted(avg)
        hand = tuple(sum(avg[k][i] for k in keys[-3:]) / 3 for i in range(3))
        wrist_t = 0.8
        for k in reversed(keys[:-3]):                    # the last bins are the hand itself
            if k / 40 < 0.6:
                break
            if _colour_gap(avg[k], hand) > 90:
                wrist_t = (k + 1) / 40
                break
        # a skin-coloured hand: the wrist is where the skin starts
        skin = {k: sum(_skin(c) for c in v) / len(v) for k, v in bins.items()}
        if len(keys) > 3 and (skin[keys[-1]] > 0.4 or skin[keys[-2]] > 0.4):
            k0 = len(keys) - 1
            while k0 > 0 and keys[k0 - 1] / 40 >= 0.55 and skin[keys[k0 - 1]] > 0.3:
                k0 -= 1
            wrist_t = keys[k0] / 40
        wrist_t = min(wrist_t, 0.88)
        elbow_t = wrist_t * 0.5
        at = lambda t: [round(sh[0] + ux * t * length, 1), round(sh[1] + uy * t * length, 1)]  # noqa: E731
        angle = math.degrees(math.atan2(abs(ux), uy))      # out from straight down
        joints[s] = {"shoulder": [round(sh[0], 1), round(sh[1], 1)], "elbow": at(elbow_t), "wrist": at(wrist_t),
                     "tip": [round(tip[0], 1), round(tip[1], 1)],
                     "rest": round(d * (angle - HANG), 1)}     # CSS turn that lets the arm hang
        joints[s]["_t"] = t_of
        joints[s]["_cap"] = thick * 0.75
        joints[s]["_pit"] = armpit_y
        joints[s]["_cut"] = (elbow_t, wrist_t)
    layers = {n: Image.new("RGBA", (RIG_W, RIG_H)) for n in LAYERS}
    lp = {n: im.load() for n, im in layers.items()}
    for s in ("l", "r"):
        e, w = joints[s].pop("_cut")
        cap, (sx, sy) = joints[s].pop("_cap"), joints[s]["shoulder"]
        for p, t in joints[s].pop("_t").items():
            part = f"hand_{s}" if t >= w else f"arm_{s}_lower" if t >= e else f"arm_{s}_upper"
            lp[part][p] = px[p]
            # the round of the shoulder stays on the body too, so a lowered arm leaves no notch
            # (only as wide as the hanging arm: further out it would stick out sideways)
            if part.endswith("upper") and math.hypot(p[0] - sx, p[1] - sy) <= cap \
                    and (p[0] - sx) * (-1 if s == "l" else 1) <= cap * 0.45:
                lp["torso"][p] = px[p]
    taken = arm_px["l"] | arm_px["r"]
    for s in ("l", "r"):
        joints[s]["armpit"] = joints[s].pop("_pit")
    flaps = {s: (joints[s]["armpit"], joints[s]["shoulder"][0], -1 if s == "l" else 1) for s in ("l", "r")}
    for y in range(RIG_H):
        for x in range(RIG_W):
            if (x, y) in taken or not _solid(px, x, y):
                continue
            part = "head" if y < neck else "torso" if y < hip else "legs_upper" if y < knee else "legs_lower"
            # above the armpit, past the shoulder joint, is sleeve the arm scan missed (arms drawn
            # level with the shoulders): on the body it would stick out as a flap
            if part == "torso" and any(y <= pit and (x - sx) * d > 2 for pit, sx, d in flaps.values()):
                continue
            lp[part][x, y] = px[x, y]
    return layers, joints


def _skin(c) -> bool:
    r, g, b = c[:3]
    return r > 170 and g > 110 and r > g > b and r - b > 40 and b > 0.5 * r   # blond hair is not skin


def long_hair(img: Image.Image, cx: float, neck: int, hip: int) -> set:
    """Hair hanging below the neck, beside the body: the colour a few pixels in from the outer
    edges of the head just above the neck, followed down from there. Short hair, or hair as dark
    as the outlines (it cannot be told from them): nothing."""
    px = img.load()
    w = img.width
    seeds = []
    for y in range(neck - 6, neck):
        runs = _runs(px, y, w)
        if not runs:
            continue
        for x in (runs[0][0] + 3, runs[-1][1] - 3):
            c = px[x, y]
            if not _skin(c) and sum(c[:3]) > 200:
                seeds.append((x, y))
    if len(seeds) < 6:
        return set()
    cols = [px[p][:3] for p in seeds]
    hair = tuple(sorted(c[i] for c in cols)[len(cols) // 2] for i in range(3))
    grey = max(hair) - min(hair) < 25                    # grey hair: a dull purple dress is as near, but it has a colour
    near = lambda c: c[3] > ALPHA and _colour_gap(c, hair) < 90 and not _skin(c) and not (grey and max(c[:3]) - min(c[:3]) > 32)   # noqa: E731
    # hair is on top of the head too: a colour found only at the sides (shoulders of a raised
    # arm, a collar) is not hair
    top = img.getbbox()[1]
    crown = [px[x, y] for y in range(top, top + max(4, (neck - top) // 4)) for x in range(w) if px[x, y][3] > ALPHA]
    tint = lambda c: sum(abs((v - sum(c[:3]) / 3) - (h - sum(hair) / 3)) for v, h in zip(c, hair))   # noqa: E731  (a dull purple dress is not grey hair)
    if not crown or sum(near(c) and tint(c) < 45 for c in crown) < 0.15 * len(crown):
        return set()
    out, todo = set(), [p for p in seeds if near(px[p])]
    while todo:
        x, y = todo.pop()
        if (x, y) in out or not (0 <= x < w and neck - 6 <= y < hip) or not near(px[x, y]):
            continue
        out.add((x, y))
        todo += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
    out = {p for p in out if p[1] >= neck}
    if len(out) < 12:
        return set()
    # the dark outline around it comes along, so the hair keeps its edge
    edge = {(x + dx, y + dy) for x, y in out for dx, dy in ((1, 0), (-1, 0), (0, 1))}
    edge = {p for p in edge - out if 0 <= p[0] < w and neck <= p[1] < hip
            and px[p][3] > ALPHA and sum(px[p][:3]) < 200}
    return out | edge


def walk_head(cid: str, j: dict, layers: dict, fig: Image.Image) -> None:
    """The head from the character's own walk frame, put where the rig's neck is: the face and
    hair stay exactly as when they walk (a second drawing never matches perfectly). Long hair
    comes along below the neck, and the drawing's own long hair is taken out of the torso."""
    base = base_frame(cid)
    bb = base.getbbox()
    bneck = round(bb[1] + NECK * (bb[3] - bb[1]))
    bhip = round(bb[1] + HIP * (bb[3] - bb[1]))
    bcx = (bb[0] + bb[2]) / 2
    dx, dy = round(j["cx"] - bcx), j["neck"][1] - bneck
    head = Image.new("RGBA", (RIG_W, RIG_H))
    head.alpha_composite(base.crop((0, 0, CELL_W, bneck)), (dx, dy))
    hp, bp = head.load(), base.load()
    for x, y in long_hair(base, bcx, bneck, bhip):
        if 0 <= x + dx < RIG_W and 0 <= y + dy < RIG_H:
            hp[x + dx, y + dy] = bp[x, y]
    tp = layers["torso"].load()
    for x, y in long_hair(fig, j["cx"], j["neck"][1], j["hip"][1]):
        tp[x, y] = (0, 0, 0, 0)
    layers["head"] = head


def side_head(cid: str, j: dict) -> None:
    """The head seen from the side (looking left), long hair and all: npcs/side/<id>.png. The page lays
    it over the puppet when somebody turns to one side."""
    im = Image.open(WALK / f"{cid}.png").convert("RGBA")
    f = im.crop((0, CELL_H, CELL_W, CELL_H * 2))
    bb, neck, hip = f.getbbox(), j["neck"][1] + 1, j["hip"][1]
    out = Image.new("RGBA", f.size)
    out.alpha_composite(f.crop((0, 0, CELL_W, neck)), (0, 0))
    op, fp = out.load(), f.load()
    cx = (bb[0] + bb[2]) / 2
    hair = long_hair(f, cx, neck, hip)
    for p in hair:
        op[p] = fp[p]
    for y in (neck - 2, neck - 1):                          # a shoulder just coming into view is not theirs
        for x in range(CELL_W):
            if op[x, y - 1][3] <= ALPHA:
                op[x, y] = (0, 0, 0, 0)
    if not hair:                                            # hair too dark to follow down: give it uneven ends, no straight cut
        back = [x for x in range(round(cx) + 5, CELL_W) if op[x, neck - 1][3] > ALPHA and not _skin(op[x, neck - 1])]
        for x in back:
            up = (0, 1, 3, 2, 0, 1, 2, 4)[x % 8] + max(0, 4 - 2 * (back[-1] - x))
            for y in range(neck - up, neck):
                op[x, y] = (0, 0, 0, 0)
            r, g, b, a = op[x, neck - up - 1]
            op[x, neck - up - 1] = (r // 2, g // 2, b // 2, a)
    (RIG.parent / "side").mkdir(exist_ok=True)
    out.save(RIG.parent / "side" / f"{cid}.png", optimize=True)


def despeckle(im: Image.Image, least: int = 6) -> None:
    """Drop specks: groups of fewer than `least` touching pixels left over from the cut."""
    px = im.load()
    seen = set()
    for y in range(im.height):
        for x in range(im.width):
            if (x, y) in seen or px[x, y][3] <= ALPHA:
                continue
            group, todo = [], [(x, y)]
            seen.add((x, y))
            while todo:
                p = todo.pop()
                group.append(p)
                for q in ((p[0] + 1, p[1]), (p[0] - 1, p[1]), (p[0], p[1] + 1), (p[0], p[1] - 1),
                          (p[0] + 1, p[1] + 1), (p[0] - 1, p[1] - 1), (p[0] + 1, p[1] - 1), (p[0] - 1, p[1] + 1)):
                    if q not in seen and 0 <= q[0] < im.width and 0 <= q[1] < im.height and px[q][3] > ALPHA:
                        seen.add(q)
                        todo.append(q)
            if len(group) < least:
                for p in group:
                    px[p] = (0, 0, 0, 0)


def build(cid: str) -> dict:
    fig = figure(cid)
    layers, j = cut(fig)
    walk_head(cid, j, layers, fig)
    for name, im in layers.items():         # bits cut off from an arm stay behind as specks
        despeckle(im, 6 if name.startswith(("arm", "hand")) else 14)
    # each upper part reaches one row into the part below, so no seam shows where they meet
    for upper, lower, y in (("torso", "legs_upper", j["hip"][1]), ("legs_upper", "legs_lower", j["knee"][1]),
                            ("head", "torso", j["neck"][1])):
        up, lo = layers[upper].load(), layers[lower].load()
        wide = min(abs(j[s]["shoulder"][0] - j["cx"]) for s in "lr") + 2 if upper == "head" else RIG_W   # not out over the sleeves
        for x in range(RIG_W):
            if up[x, y][3] == 0 and lo[x, y][3] > 0 and abs(x - j["cx"]) <= wide:
                up[x, y] = lo[x, y]
            if up[x, y - 1][3] > 0 and lo[x, y - 1][3] == 0 and (upper != "head" or lo[x, y][3] > 0):   # (hair wider than the shoulders is not theirs)
                lo[x, y - 1] = up[x, y - 1]
    RIG.mkdir(parents=True, exist_ok=True)
    strip = Image.new("RGBA", (RIG_W * len(LAYERS), RIG_H))
    for i, n in enumerate(LAYERS):
        strip.alpha_composite(layers[n], (i * RIG_W, 0))
    strip.save(RIG / f"{cid}.png", optimize=True)
    base_cx = (lambda b: (b[0] + b[2]) / 2)(base_frame(cid).getbbox())
    side_head(cid, j)
    data = {"cell": [RIG_W, RIG_H], "walk_cell": [CELL_W, CELL_H],
            "offset_x": round(base_cx - j["cx"], 1),       # where the rig sits over a walk frame
            "layers": LAYERS, "joints": j}
    (RIG / f"{cid}.json").write_text(json.dumps(data), encoding="utf-8")
    return {"fig": fig, "layers": layers, "joints": j}


# ---------------------------------------------------------------- check sheet
def pose(layers, j, turns: dict, sit: bool = False, resample=Image.NEAREST) -> Image.Image:
    """The parts put together with joints turned (CSS degrees: + = clockwise), the arms' rest
    turn included, as the page does it. Any size of parts (the portrait uses big ones)."""
    W, H = layers["torso"].size
    out = Image.new("RGBA", (W, H))
    lift = 0
    if sit:
        thigh = j["knee"][1] - j["hip"][1]
        lift = round(thigh * 0.7)
        out.alpha_composite(layers["legs_lower"])
        up = layers["legs_upper"].crop((0, j["hip"][1], W, j["knee"][1]))
        up = up.resize((W, max(1, thigh - lift)), Image.NEAREST)
        out.alpha_composite(up, (0, j["hip"][1] + lift))
    else:
        out.alpha_composite(layers["legs_upper"])
        out.alpha_composite(layers["legs_lower"])
    body = Image.new("RGBA", (W, H))
    body.alpha_composite(layers["torso"])
    head = layers["head"].rotate(-turns.get("head", 0), resample=resample, center=tuple(j["neck"]))
    body.alpha_composite(head)
    for s in ("l", "r"):
        a = j[s]
        chain = [(f"arm_{s}_upper", a["shoulder"], a["rest"] + turns.get(f"arm_{s}_upper", 0)),
                 (f"arm_{s}_lower", a["elbow"], turns.get(f"arm_{s}_lower", 0)),
                 (f"hand_{s}", a["wrist"], turns.get(f"hand_{s}", 0))]
        for k in range(len(chain)):
            im = layers[chain[k][0]]
            for _, piv, ang in reversed(chain[:k + 1]):          # own turn first, then each parent's
                im = im.rotate(-ang, resample=resample, center=tuple(piv))
            body.alpha_composite(im)
    out.alpha_composite(body, (0, lift))
    return out


# turns per joint, CSS degrees for the arm on the LEFT of the picture; the right arm mirrors them.
# + lifts the arm outwards / bends the forearm outwards, - brings it in front of the body.
POSES = {
    "rest": ({}, False),
    "eat": ({"r_upper": -20, "r_lower": -150, "r_hand": -15, "head": 3}, False),
    "book": ({"l_upper": -20, "l_lower": -95, "r_upper": -20, "r_lower": -95}, False),
    "write": ({"l_upper": -15, "l_lower": -95, "r_upper": -30, "r_lower": -75}, False),
    "hammer": ({"r_upper": 150, "r_lower": 30}, False),
    "lift": ({"l_upper": 5, "l_lower": -150, "r_upper": 5, "r_lower": -150}, False),
    "sit": ({"l_upper": -8, "l_lower": -40, "r_upper": -8, "r_lower": -40}, True),
}


def turns_for(pose_turns: dict) -> dict:
    """Pose turns (left-arm sense) -> the turn of every layer (right arm mirrored)."""
    out = {"head": pose_turns.get("head", 0)}
    for s, sign in (("l", 1), ("r", -1)):
        for part, layer in (("upper", f"arm_{s}_upper"), ("lower", f"arm_{s}_lower"), ("hand", f"hand_{s}")):
            out[layer] = sign * pose_turns.get(f"{s}_{part}", 0)
    return out


def preview(ids: list[str]) -> Path:
    S = 3
    rows = []
    for cid in ids:
        b = build(cid)
        cells = [b["fig"]] + [pose(b["layers"], b["joints"], turns_for(t), s) for t, s in POSES.values()]
        marked = b["fig"].copy()
        d = ImageDraw.Draw(marked)
        for s in ("l", "r"):
            for k in ("shoulder", "elbow", "wrist"):
                x, y = b["joints"][s][k]
                d.rectangle((round(x) - 1, round(y) - 1, round(x) + 1, round(y) + 1), fill=(0, 220, 0, 255))
        cells[0] = marked
        row = Image.new("RGBA", (RIG_W * S * len(cells), RIG_H * S), (205, 222, 205, 255))
        for i, c in enumerate(cells):
            row.alpha_composite(c.resize((RIG_W * S, RIG_H * S), Image.NEAREST), (i * RIG_W * S, 0))
        rows.append(row)
    sheet = Image.new("RGBA", (rows[0].width, sum(r.height for r in rows)))
    for i, r in enumerate(rows):
        sheet.alpha_composite(r, (0, i * r.height))
    path = Path("D:/ai-town-work/rig_preview.png")
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path)
    return path


def make(cid: str) -> str:
    """Draw (one Gemini image, about $0.13) and cut one character's puppet. Returns a status line."""
    if not draw(cid):
        return "FAIL drawing"
    try:
        j = build(cid)["joints"]
    except ValueError as e:
        return f"FAIL cutting: {e}"
    return f"ok, rest turns {j['l']['rest']} / {j['r']['rest']}"


def main(args: list[str]) -> None:
    show, recut = "--preview" in args, "--recut" in args
    named = [a for a in args if not a.startswith("--")]
    every = sorted(p.stem for p in WALK.glob("*.png"))
    if recut:
        ids = named or [c for c in every if (RAW / f"{c}.png").exists()]
    else:
        ids = named or [c for c in every if not (RIG / f"{c}.json").exists()]
        todo = [c for c in ids if named or not (RAW / f"{c}.png").exists()]
        with ThreadPoolExecutor(3) as pool:
            for cid, ok in zip(todo, pool.map(draw, todo)):
                print(("drawn  " if ok else "FAIL   ") + cid)
    for cid in ids:
        if not (RAW / f"{cid}.png").exists():
            continue
        try:
            j = build(cid)["joints"]
            print(f"ok     {cid}: rest turns {j['l']['rest']} / {j['r']['rest']}")
        except ValueError as e:
            print(f"FAIL   {cid}: {e}")
    if show and ids:
        print("check sheet:", preview([c for c in ids if (RIG / f"{c}.json").exists()]))


if __name__ == "__main__":
    main(sys.argv[1:])
