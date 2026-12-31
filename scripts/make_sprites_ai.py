"""Walk animations for every character: one formula, so every character moves the same way
and adding a new one is a single command.

The formula
  * Gemini (image generation on Vertex AI) gets two pictures: the character's own picture
    (app/static/assets/npcs/<id>.png) and the TEMPLATE sheet (data/templates/walk_template.png).
    It redraws the template frame for frame with the new character: same 4 x 4 grid, same
    row order, same size, same poses and steps.
        rows:    1 walking down (towards you)   2 left   3 right   4 up (away from you)
        columns: the 4 steps of one walk cycle
  * This script then treats every sheet the same way: keys out the magenta, scales every
    character to the same height, puts the feet on the bottom edge of each cell, makes
    every left frame look left and builds the right row as its mirror image, and checks
    the result (clean background, no empty frames). A sheet that fails is drawn again.
  * The template's side rows have the same leg in front in all four frames (it slides). So the
    side rows are rebuilt as a real walk cycle: step, pass, step, pass. "pass" is the widest
    step with the feet brought in under the hips and the body 2 px higher (side_steps()).
  * Output: app/static/assets/npcs/walk/<id>.png, 4 x 4 cells of CELL_W x CELL_H.
    The page (village.js pose()) picks the row from the walking direction and the column
    from the distance walked, the same for everyone.

    python scripts/make_sprites_ai.py               # every character without a sheet
    python scripts/make_sprites_ai.py lily bob      # just these (new or redo)
    python scripts/make_sprites_ai.py --recut       # only redo the cutting from saved raw sheets
    python scripts/make_sprites_ai.py --steps       # only rebuild the side rows of the finished sheets

A new character: scripts/add_npc.py calls this for you (see docs/characters.md).
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_interiors_ai import MODEL, ROOT, gemini_image   # noqa: E402

RAW = Path("D:/flow_assets/sprites_raw")
SRC = ROOT / "app/static/assets/npcs"
OUT = SRC / "walk"
CELL_W, CELL_H = 96, 144          # one frame; the page shows it at 48 x 72 on the map

TEMPLATE = ROOT / "data/templates/walk_template.png"
PROMPT = ("Picture 1 is a game character. Picture 2 is a TEMPLATE sprite sheet. Redraw the template with "
          "the character from picture 1: keep EXACTLY the template's layout (a 4 x 4 grid on a plain flat "
          "magenta #FF00FF background, the same cell size, the same row order: row 1 walking towards the "
          "viewer, row 2 walking to the left, row 3 walking to the right, row 4 walking away), the same body "
          "size and position in every cell, and the same pose and step in every frame. Only the character "
          "changes: same face, hair, clothes and colours as picture 1, in the same pixel-art style. Full "
          "body, feet visible, no shadows, no text, no grid lines, no borders or cards around the frames.")


def is_key(r: int, g: int, b: int) -> bool:
    """Magenta background, including the soft pink fringe around the character."""
    return r > 150 and b > 150 and g < 120 and abs(r - b) < 90


def _facing(fig: Image.Image) -> float:
    """Which way a side view looks: the face (skin) is at the front of the head, the hair at
    the back. > 0 = looks right, < 0 = looks left, near 0 = can't tell."""
    head = fig.crop((0, 0, fig.width, int(fig.height * .38)))
    px = head.load()
    sx = sn = ax = an = 0
    for y in range(head.height):
        for x in range(head.width):
            r, g, b, a = px[x, y]
            if a < 128:
                continue
            ax += x
            an += 1
            if r > 170 and r > g + 15 and g > b and g > 110 and b > 70 and 40 < r - b < 140:
                sx += x
                sn += 1
    return sx / sn - ax / an if sn and an else 0.0


def _unlike(a: Image.Image, b: Image.Image) -> float:
    """How different two frames look (small, blurred copies, colour and shape)."""
    size = (24, 36)
    pa, pb = a.resize(size, Image.BILINEAR).get_flattened_data(), b.resize(size, Image.BILINEAR).get_flattened_data()
    return sum(abs(x - y) for p, q in zip(pa, pb) for x, y in zip(p, q))


def _feet_spread(fig: Image.Image) -> int:
    a, box = fig.getchannel("A"), fig.getbbox()
    if not box:
        return 0
    xs = [x for x in range(fig.width) if a.getpixel((x, box[3] - 3)) > 0]
    return max(xs) - min(xs) if xs else 0


def legs_together(fig: Image.Image, frac: float = 0.30) -> Image.Image:
    """The "passing" frame of a walk, from a side view in mid-step: the lower `frac` of the
    figure (the legs) is pulled in under the hips, more at the feet than at the hips."""
    w, h = fig.size
    box = fig.getbbox()
    top = box[1] + int((box[3] - box[1]) * (1 - frac))
    a = fig.getchannel("A")
    xs = [x for x in range(w) if a.getpixel((x, top)) > 0]
    cx = (min(xs) + max(xs)) / 2 if xs else w / 2
    half = _feet_spread(fig) / 2
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.alpha_composite(fig.crop((0, 0, w, top)), (0, 0))
    back, front = Image.new("RGBA", (w, h), (0, 0, 0, 0)), Image.new("RGBA", (w, h), (0, 0, 0, 0))
    src, bp, fp = fig.load(), back.load(), front.load()
    for y in range(top, h):
        d = round((y - top) / max(1, box[3] - top) * half * 0.8)
        for x in range(w):
            p = src[x, y]
            if p[3] == 0:
                continue
            nx, layer = (x + d, bp) if x < cx else (x - d, fp)
            if 0 <= nx < w:
                layer[nx, y] = p
    out.alpha_composite(back)
    out.alpha_composite(front)
    return out


def side_steps(sheet: Image.Image) -> Image.Image:
    """Side rows (2 = left, 3 = its mirror) -> step, pass, step, pass, from the widest step."""
    left = [sheet.crop((c * CELL_W, CELL_H, (c + 1) * CELL_W, 2 * CELL_H)) for c in range(4)]
    step = max(left, key=_feet_spread)
    passing = Image.new("RGBA", (CELL_W, CELL_H), (0, 0, 0, 0))
    passing.alpha_composite(legs_together(step), (0, -2))           # the body rises as the legs pass
    out = sheet.copy()
    blank = Image.new("RGBA", (CELL_W, CELL_H), (0, 0, 0, 0))
    for c, f in enumerate((step, passing, step, passing)):
        for row, g in ((1, f), (2, f.transpose(Image.FLIP_LEFT_RIGHT))):
            out.paste(blank, (c * CELL_W, row * CELL_H))
            out.alpha_composite(g, (c * CELL_W, row * CELL_H))
    return out


def cut(raw: Path, out: Path) -> str:
    im = Image.open(raw).convert("RGBA")
    px = im.load()
    for y in range(im.height):
        for x in range(im.width):
            r, g, b, _ = px[x, y]
            if is_key(r, g, b):
                px[x, y] = (0, 0, 0, 0)
            elif r > 120 and b > 120 and g < r - 40 and g < b - 40:     # pink edge pixel: take the pink out
                px[x, y] = (min(r, g + 40), g, min(b, g + 40), 255)
    cw, ch = im.width / 4, im.height / 4
    frames, boxes = [], []
    for row in range(4):
        for col in range(4):
            cell = im.crop((round(col * cw), round(row * ch), round((col + 1) * cw), round((row + 1) * ch)))
            box = cell.getbbox()
            if not box:
                return f"FAIL {raw.stem}: empty frame {row},{col}"
            # the cell's edge must be background: a frame drawn on its own white card is no good
            a = cell.getchannel("A")
            edge = [a.getpixel((x, y)) for x in range(0, cell.width, 4) for y in (int(cell.height * .06), int(cell.height * .94))]
            if sum(v > 0 for v in edge) > len(edge) * 0.3:
                return f"FAIL {raw.stem}: frame {row},{col} is not on a clean background"
            frames.append(cell)
            boxes.append(box)
    # one scale for the whole sheet (the tallest frame fills the cell), feet on the bottom edge
    tallest = max(b[3] - b[1] for b in boxes)
    widest = max(b[2] - b[0] for b in boxes)
    k = min((CELL_H - 4) / tallest, (CELL_W - 2) / widest)
    figs = []
    for cell, box in zip(frames, boxes):
        fig = cell.crop(box)
        fig = fig.resize((max(1, round(fig.width * k)), max(1, round(fig.height * k))), Image.NEAREST)
        sway = round((box[0] + box[2]) / 2 * k) - round(cell.width * k / 2)   # keep the frame's own sway
        figs.append((fig, max(-6, min(6, sway))))
    # Gemini mixes up left and right inside the side rows. The first frame of row 2 does face
    # left, so: turn every side frame that faces the other way, keep row 2 as "left", and make
    # "right" its mirror image. Then walking right always faces right.
    ref = figs[4][0]
    side = []
    for fig, sway in figs[4:8]:
        flipped = fig.transpose(Image.FLIP_LEFT_RIGHT)
        look = _facing(fig)
        if look > 3 or (abs(look) <= 3 and _unlike(flipped, ref) < _unlike(fig, ref)):
            fig, sway = flipped, -sway
        side.append((fig, sway))
    figs[4:8] = side
    figs[8:12] = [(fig.transpose(Image.FLIP_LEFT_RIGHT), -sway) for fig, sway in side]
    sheet = Image.new("RGBA", (CELL_W * 4, CELL_H * 4), (0, 0, 0, 0))
    for i, (fig, sway) in enumerate(figs):
        x = (i % 4) * CELL_W + (CELL_W - fig.width) // 2 + sway
        y = (i // 4) * CELL_H + CELL_H - fig.height - 1
        sheet.alpha_composite(fig, (max(0, x), y))
    side_steps(sheet).save(out)
    return f"ok   {raw.stem}"


def generate(cid: str, tries: int = 3, model: str = MODEL) -> str:
    """Draw and cut the walk sheet of one character; returns "ok <id>" or "FAIL ..."."""
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    raw = RAW / f"{cid}.png"
    data = gemini_image([SRC / f"{cid}.png", TEMPLATE], PROMPT, "1:1", model=model)
    if not data:
        return f"FAIL {cid} (no image)"
    raw.write_bytes(data)
    result = cut(raw, OUT / f"{cid}.png")
    if result.startswith("FAIL") and tries > 1:          # a sheet that can't be cut cleanly: draw it again
        return generate(cid, tries - 1, model)
    return result


def main(ids: list[str]) -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    if ids == ["--steps"]:
        for p in sorted(OUT.glob("*.png")):
            side_steps(Image.open(p).convert("RGBA")).save(p)
            print("ok  ", p.stem)
        return
    if ids == ["--recut"]:
        for raw in sorted(RAW.glob("*.png")):
            print(cut(raw, OUT / raw.name))
        return
    everyone = sorted(p.stem for p in SRC.glob("*.png"))
    todo = ids or [c for c in everyone if not (OUT / f"{c}.png").exists()]
    with ThreadPoolExecutor(2) as pool:
        for line in pool.map(generate, todo):
            print(line, flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
