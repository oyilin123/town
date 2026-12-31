"""Pictures for the card table (app/static/js/cards.js): everybody at the table from the waist up in six
poses, and your own two hands as you see them.

  * One sheet per person, drawn once by Gemini (about $0.13 each) from their own portrait: 3 x 2 poses,
    forearms on a table that is not drawn, on magenta. This script keys the magenta out, cuts the six
    poses, and lines them up so that the table's edge is on the same line in all of them.
  * "hands" is one more sheet: your left hand holding cards (drawn as a flat green patch that is keyed
    out as well: the real cards show through the hole, under the thumb) and your right hand in five poses.
  * "<id>_deal" is the sheet of whoever stands behind the bar and deals.

    python scripts/make_card_poses.py                  # everyone who has no sheet yet, 5 at a time
    python scripts/make_card_poses.py bob hands henry_deal   # just these, drawn again
    python scripts/make_card_poses.py --recut          # only cut again from the saved drawings (free)

Output: app/static/assets/npcs/cards/<name>.webp (6 cells in a row) and D:/flow_assets/cards_raw/<name>.png.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from make_interiors_ai import gemini_image  # noqa: E402

RAW = Path("D:/flow_assets/cards_raw")
OUT = ROOT / "app/static/assets/npcs/cards"
NPCS = ROOT / "app/static/assets/npcs"
DEALERS = ["henry"]
GREEN = {"jasper"}               # purple hair: drawn on green, which the magenta key would eat
# said in so many words, where the model once made something up (Wendy got a cowboy hat and glasses)
LOOKS = {"wendy": "She wears NO hat and NO glasses in any cell: her head is bare. Short, smooth, bright orange hair to the jaw with a side fringe, "
                  "brown eyes, a young friendly face, a blue denim work shirt, and the brown leather strap of a mail bag running diagonally across her chest. "}
CELL = 420                       # a pose on the page's sheet (px, square)
TALL = 290                       # everybody sits this high above the table (px of a cell, waiting pose)
SIZE = {"alice": 1.14, "dave": 1.08, "eleanor": 1.07, "eve": 1.05, "jack": 1.06}   # a hat or a bun on top is not part of the height
TABLE = 0.85                     # how far down a cell the table's edge is (cards.js too)
COLS, ROWS = 3, 2

STYLE = ("Style: detailed, painterly high-resolution pixel art with warm, soft light on the figures, like the portraits of a "
         "story-driven adventure game. No lamp, no furniture, no scenery, nothing but the figures. Hands are anatomically correct: four fingers and a thumb, "
         "visible knuckles, joints, fingernails and soft shading; sleeves have real cloth folds and cuffs. ")
SHEET = ("One picture divided into an even grid of 3 columns and 2 rows, no lines or gaps or text between the cells. "
         "The whole background, everywhere, is flat pure magenta (#FF00FF), with no shadows on it. Nothing crosses from one cell into another; "
         "leave a margin of magenta around every figure, above hats too. ")
SEATED = ("The reference is a character of the game. Draw this same person (same face, hair, hat, skin colour, age, clothes and colours) "
          "with natural adult proportions, not chibi: a normal-sized head, shoulders, arms. Seen from straight across a card table, "
          "sitting and facing the viewer, from the top of the head down to the table. The table itself is NOT drawn: "
          "the body simply ends in a straight horizontal line where the table edge would be, and the forearms and hands rest in front of it, "
          "on that line. No table, no table edge or line, no chair, no cards. " + SHEET +
          "The person has the same size and the same place in every cell and wears exactly the same clothes, hat and glasses in all six. The six poses, left to right, top row first: {poses}. " + STYLE)
PLAYER_POSES = ("1) waiting: forearms on the table, hands loosely together, eyes on the viewer; "
                "2) thinking: eyes down at the cards on the table, one hand at the chin, the other flat on the table; "
                "3) asking for a card: leaning in, one arm reaching forward, the index finger tapping the table, eyes on that spot; "
                "4) refusing a card: one hand held out low over the table, palm down, fingers spread, waving it off, head slightly shaking; "
                "5) has won: big happy grin, both hands pulling a small pile of gold coins towards the chest; "
                "6) has lost: shoulders down, eyes closed, one hand on the forehead, the other lying open on the table")
DEALER_POSES = ("1) waiting: the deck of cards (patterned dark red backs) in the left hand at chest height, the right hand resting on top of it; "
                "2) dealing to one side: deck in one hand, the other arm stretched out low towards the left edge of the cell, sliding one card (red back) over the table with two fingers; "
                "3) dealing to the viewer: deck in one hand, the other arm stretched forward towards the viewer, sliding one card (red back) forward with two fingers; "
                "4) turning over a card: bent forward, eyes down, the fingertips of one hand flipping one card on the table by its edge; "
                "5) paying: friendly smile, one hand pushing a small stack of gold coins forward; "
                "6) the house has lost: a wry smile, eyebrows up, both palms turned up over the table")
HANDS = ("The reference is the player's character: yellow-ochre hoodie, light warm skin. Draw ONLY this person's own hands and forearms as they see "
         "them in first person, looking down at a card table from their own chair: the forearms come in from the bottom edge of the cell, in thick "
         "yellow-ochre hoodie sleeves with soft folds and ribbed knitted cuffs at the wrist. Adult hands. No body, no table, nothing else. " + SHEET +
         "The six cells, left to right, top row first: "
         "1) the LEFT hand, coming in from the bottom left, holds a small fan of two playing cards upright, facing the viewer: the thumb lies across the "
         "lower front of the cards, the fingers are curled behind them, only their tips showing at the far edge. Both cards are drawn as ONE flat, "
         "featureless shape in pure green (#00FF00), without outlines or shading; "
         "2) the RIGHT hand, coming in from the bottom right, resting relaxed on the table, back of the hand up, fingers slightly curled; "
         "3) the same RIGHT hand with the index finger stretched out and pressed down on the table, tapping it, the other fingers curled in; "
         "4) the same RIGHT hand flat over the table, palm down, all five fingers stretched and slightly spread, waving a card away; "
         "5) the same RIGHT hand pushing a small stack of gold coins forward with the fingertips; "
         "6) the same RIGHT hand sliding one playing card (dark red patterned back) towards itself, two fingers on top of the card. " + STYLE)


def is_key(r: int, g: int, b: int) -> bool:
    return r > 120 and b > 110 and g < min(r, b) * .55 and abs(r - b) < 95


def is_green_key(r: int, g: int, b: int) -> bool:
    return g > 120 and r < g * .7 and b < g * .7


def is_green(r: int, g: int, b: int) -> bool:
    return g > 110 and r < g * .62 and b < g * .62


def cut(im: Image.Image, green: bool, key=is_key) -> Image.Image:
    """The magenta (and the green cards) away, with the coloured fringe along the edges."""
    im = im.convert("RGBA")
    px, (w, h) = im.load(), im.size
    gone = [[False] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            r, g, b, _ = px[x, y]
            gone[y][x] = key(r, g, b) or (green and is_green(r, g, b))
    for y in range(h):
        for x in range(w):
            if gone[y][x]:
                px[x, y] = (0, 0, 0, 0)
                continue
            near = [(i, j) for j in range(max(0, y - 2), min(h, y + 3)) for i in range(max(0, x - 2), min(w, x + 3)) if gone[j][i]]
            if near:
                r, g, b, _ = px[x, y]
                if key is is_key and r > g and b > g * 1.15 and r + b > 2.5 * g:         # pink spill: take it out of the colour
                    b = min(b, g)
                    r = min(r, int(g * 1.35) + 20)
                if (green or key is is_green_key) and g > r and g > b:
                    g = max(r, b)
                px[x, y] = (r, g, b, 255 if len(near) < 13 else 150)
    return im


def draw(name: str) -> bool:
    who = name.removesuffix("_deal")
    ref = NPCS / f"{'player' if who == 'hands' else who}.png"
    prompt = HANDS if name == "hands" else SEATED.format(poses=DEALER_POSES if name.endswith("_deal") else PLAYER_POSES)
    if name in LOOKS:
        prompt = LOOKS[name] + prompt.replace("clothes, hat and glasses in all six", "clothes in all six").replace("hair, hat, skin", "hair, skin")
    if name in GREEN:
        prompt = prompt.replace("pure magenta (#FF00FF)", "pure green (#00FF00)").replace("margin of magenta", "margin of green")
    RAW.mkdir(parents=True, exist_ok=True)
    for _ in range(3):
        data = gemini_image(ref, prompt, "3:2")
        if data:
            (RAW / f"{name}.png").write_bytes(data)
            if not misdrawn(name):
                return True
            print(f"  {name}: misdrawn, once more", flush=True)
    return False


def pieces(c: Image.Image) -> list[tuple[list[tuple[int, int]], bool]]:
    """The separate bits of one cell: (its pixels, does it touch the top or the bottom)."""
    a, (w, h) = c.getchannel("A").load(), c.size
    seen, out = set(), []
    for y in range(h):
        for x in range(w):
            if a[x, y] and (x, y) not in seen:
                seen.add((x, y))
                bit = [(x, y)]
                for i, j in bit:                       # (grows while it is walked)
                    for n in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                        if 0 <= n[0] < w and 0 <= n[1] < h and a[n] and n not in seen:
                            seen.add(n)
                            bit.append(n)
                out.append((bit, max(q[1] for q in bit) >= h - 2 or min(q[1] for q in bit) < h // 25))
    return out


def tidy(c: Image.Image, green: Image.Image | None) -> Image.Image:
    """Thin dark lines (a drawn table edge, the outline of the keyed-out cards) and stray bits away."""
    px, (w, h) = c.load(), c.size
    if green:                                          # the pale rim of the green cards
        near = green.filter(ImageFilter.MaxFilter(11)).load()
        for y in range(h):
            for x in range(w):
                r, g, b, a = px[x, y]
                if a and near[x, y] and (max(r, g, b) - min(r, g, b) < 55 and max(r, g, b) > 70 or g > max(r, b)):
                    px[x, y] = (0, 0, 0, 0)
    dark = lambda x, y: px[x, y][3] and max(px[x, y][:3]) < 105
    thin = []
    for x in range(w):
        y = 0
        while y < h:
            top = y
            while y < h and dark(x, y):
                y += 1
            if 0 < y - top <= 6 and (top == 0 or not px[x, top - 1][3]) and (y == h or not px[x, y][3]):
                thin += [(x, j) for j in range(top, y)]
            y = max(y, top + 1)
    for y in range(h if green else 0):
        x = 0
        while x < w:
            left = x
            while x < w and dark(x, y):
                x += 1
            if 0 < x - left <= 6 and (left == 0 or not px[left - 1, y][3]) and (x == w or not px[x, y][3]):
                thin += [(i, y) for i in range(left, x)]
            x = max(x, left + 1)
    for q in thin:
        px[q] = (0, 0, 0, 0)
    bits = pieces(c)
    main = max(len(b) for b, _ in bits)
    for bit, edge in bits:
        if len(bit) < 260 or (edge and len(bit) < main):
            for q in bit:
                px[q] = (0, 0, 0, 0)
    return c


def round_top(c: Image.Image) -> None:
    """A head or a hat drawn right up to the edge of its cell has a flat top: give it a curve and an outline."""
    px, (w, h) = c.load(), c.size
    top = c.getbbox()[1]
    run = [x for x in range(w) if px[x, top][3] > 60]
    if top > 3 or len(run) < 24:
        return
    mid, half = (run[0] + run[-1]) / 2, (run[-1] - run[0]) / 2 + 1
    more = round(half * .35)                               # past the flat part too, or the corners stay as horns

    def falls(x: int) -> int:                              # how far the outline has dropped at this column
        return next((y - top for y in range(top, h) if 0 <= x < w and px[x, y][3] > 60), h)
    # Meet the outline where the curve ends: a deeper one would leave a step there.
    deep = min(12, half * .3, min(falls(run[0] - more), falls(run[-1] + more)) / 1.35 ** 2)
    for x in range(max(0, run[0] - more), min(w, run[-1] + more + 1)):
        cut_to = top + round(deep * ((x - mid) / half) ** 2)
        for y in range(top, cut_to):
            px[x, y] = (0, 0, 0, 0)
        for y in range(cut_to, min(h, cut_to + 3)):
            if px[x, y][3]:
                px[x, y] = (38, 24, 20, 255)


def table_line(cells: list[Image.Image]) -> int:
    """Where the bodies are cut off at the table: the row with the longest straight bottom edge."""
    w, h = cells[0].size
    edge = [0] * h
    for c in cells:
        a = c.getchannel("A").load()
        for y in range(h // 2, h - 1):
            edge[y] += sum(1 for x in range(w) if a[x, y] and not a[x, y + 1])
    return max(range(h // 2, h - 3), key=lambda y: edge[y] + edge[y + 1] + edge[y - 1])


def misdrawn(name: str) -> bool:
    """Not one figure in every cell (now and then a row gets four), or something hanging over them."""
    raw = Image.open(RAW / f"{name}.png").convert("RGB")
    if name == "hands":
        return False
    cw, ch, m = raw.width // COLS, raw.height // ROWS, 4
    for i in range(COLS * ROWS):
        x, y = i % COLS * cw, i // COLS * ch
        c = tidy(cut(raw.crop((x + m, y + m, x + cw - m, y + ch - m)), False, is_green_key if name in GREEN else is_key), None)
        a, sizes = c.getchannel("A").point(lambda v: v > 60), sorted((len(b) for b, _ in pieces(c)), reverse=True)
        w, h, top = c.width, c.height, a.getbbox()[1]
        solid = lambda box: sum(a.crop(box).getdata())
        if len(sizes) > 1 and sizes[1] > sizes[0] * .2 or max(solid((0, 0, 1, h)), solid((w - 1, 0, w, h))) > h * .3:
            return True                                    # somebody else in the cell, or cut in two by its edge
        if top < h * .25 and solid((0, top + 3, w, top + 4)) > w * .3:
            return True                                    # a lamp: a wide flat top instead of a head
    return False


def recut(name: str) -> str:
    raw = Image.open(RAW / f"{name}.png").convert("RGB")
    cw, ch, m = raw.width // COLS, raw.height // ROWS, 4       # m: the lines some sheets have between the cells
    hands, sheet = name == "hands", Image.new("RGBA", (CELL * 6, CELL), (0, 0, 0, 0))
    k, rows = CELL / max(cw, ch), []
    for r in range(ROWS):
        row = []
        for c in range(COLS):
            src = raw.crop((c * cw + m, r * ch + m, (c + 1) * cw - m, (r + 1) * ch - m))
            green = None
            if hands and r == c == 0:
                green = Image.new("L", src.size)
                green.putdata([255 * is_green(*p) for p in src.getdata()])
            row.append(tidy(cut(src, green is not None, is_green_key if name in GREEN else is_key), green))
        line = 0 if hands else table_line(row)
        for im in row if not hands else []:
            round_top(im)
        if not hands:                                          # nobody's hair or hand past the edge of the cell
            top = min(im.getbbox()[1] for im in row)
            low = max(im.getbbox()[3] for im in row)
            if r == 0:
                k = TALL * SIZE.get(name.removesuffix("_deal"), 1) / (line - row[0].getbbox()[1])
            k = min(k, (CELL * TABLE - 3) / (line - top), (CELL * (1 - TABLE) - 1) / max(1, low - line))
        rows.append((row, line))
    for r, (row, line) in enumerate(rows):
        # the hands come in from the bottom corner; the people sit with the table on the same line
        dy = 0 if hands else round(CELL * TABLE - line * k)
        for c, im in enumerate(row):
            if hands and (r, c) == (1, 0) and im.getchannel("A").crop((0, im.height * 3 // 4, im.width // 3, im.height)).getbbox():
                im = ImageOps.mirror(im)                       # drawn as a left hand: the wave is your right one
            im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
            cell = Image.new("RGBA", (CELL, CELL), (0, 0, 0, 0))
            cell.paste(im, ((CELL - im.width) // 2, CELL - im.height if hands else dy))
            sheet.paste(cell, ((r * COLS + c) * CELL, 0))
    OUT.mkdir(parents=True, exist_ok=True)
    sheet.save(OUT / f"{name}.webp", quality=86, method=6)
    return name


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    everyone = ["hands"] + [d + "_deal" for d in DEALERS] + sorted(p.stem for p in NPCS.glob("*.png") if p.stem != "player")
    if "--recut" in sys.argv:
        names = args or [p.stem for p in sorted(RAW.glob("*.png"))]
    else:
        names = args or [n for n in everyone if not (RAW / f"{n}.png").exists()]
        with ThreadPoolExecutor(5) as pool:
            ok = dict(zip(names, pool.map(draw, names)))
        print("not drawn:", [n for n in names if not ok[n]] or "none", flush=True)
        names = [n for n in names if ok[n]]
    with ProcessPoolExecutor(6) as pool:
        for n in pool.map(recut, names):
            print(n, "cut", flush=True)


if __name__ == "__main__":
    main()
