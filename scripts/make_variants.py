"""New people from the ones already drawn, free: one person's body, another one's head, new colours
for the clothes and the hair. Every picture a person needs (walk sheet, puppet, standing, sitting,
asleep, sad, card table, portrait) is made from the pictures of those two, so nothing is drawn again.

Their characters (name, job, how they talk) come from data/cast_spare.json: people written long ago
without pictures. Making one moves them to data/cast.json, the library newcomers are picked from.

    python scripts/make_variants.py               # make everyone in WHO
    python scripts/make_variants.py mina casper   # just these
    python scripts/make_variants.py --sheet D:/ai-town-work/variants.png     # and a contact sheet
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
NPCS = ROOT / "app" / "static" / "assets" / "npcs"
W, H, R = 96, 144, 144
# where the head comes off, in every frame of their walk sheet
NECK = dict(frank=64, alice=65, toby=66, henry=65, bob=67, player=65, jack=66, eve=66, carol=66, otis=66, inez=69,
            sasha=66, naomi=65, gus=64, kellan=64, jasper=67, beatrice=65, silas=66)
# each person's clothes: a name for every piece and the shades it is painted in ("card": what they wear at the card table)
CLOTHES = {
    "frank": {"suit": "2e3043 27273a 202132", "tie": "c4271c 8a1a14", "shirt": "faf0d7"},
    "alice": {"trousers": "ad3e25 86251c", "scarf": "e76a29 f08a40 d8601e", "shirt": "fae8d2 e8c4a5"},
    "toby": {"cardigan": "f6bb3c da8f2d a45825", "trousers": "815644 66372b", "tie": "3f62a8 2a3f78", "shirt": "ecf3f1"},
    "henry": {"shirt": "7a301f 4f2021 8f2a22 a83a30 5e1a1e", "apron": "f2e0b4 dbaf82 e3c397"},
    "bob": {"apron": "f2dfbf e1c1a0", "trim": "e97d30", "shirt": "4e271d 6a3a26", "jeans": "394761 212b43"},
    "player": {"hoodie": "e0a030 b87820 f0c050", "jeans": "34507a 25365a", "pack": "8a4a26 6a3018"},
    "jack": {"uniform": "3c6cb0 2c4f8c 24407a 4a7cc0", "trousers": "26345c 1c2748", "bag": "8a4a30 6a3022"},
    "eve": {"coat": "e8dccb fffaf0 f0dcc8 dcc4b0 c8b0a0 f4ecdc d8ccc0 b8a8a8 9a8890", "shirt": "e88a30 c86a20", "trousers": "34406a 262e50"},
    "carol": {"cardigan": "889871 5d6e52 84946d", "skirt": "2b3030 1f2426"},
    "otis": {"uniform": "2c3a70 222c58 3a4a88", "bag": "8a4a30 6a3022"},
    "inez": {"robe": "4c4148 372932 3e313c 50444c", "brooch": "e0602a"},
    "sasha": {"suit": "26948d 14686b 134950 2b7978", "stripe": "d7f4f1 9db6b9"},
    "naomi": {"coat": "dce6f0 ffffff edf6fc c1cada a6abbf 888897 6c6c80", "dress": "e3a41c f3d866"},
    "gus": {"overalls": "507289 3e566f 273b56 1e3049", "scarf": "c03028 8c1c22 a02420", "shirt": "8a4c30 6c3826"},
}
CARD = {        # what the one who lends the head wears in the card pictures
    "kellan": "8a8c92 6a6c74 a8aab0", "eve": "ece2d8 ffffff f8f4f0 e0d0c4 d8c8bc cfc4bc a89a98 867a7c", "frank": "2a3048 1e2438 3a4260", "otis": "2c3a70 222c58 3a4a88",
    "bob": "5a3420 3c2216 744830", "henry": "8a2220 661818 a03028", "toby": "f0b030 c88420 ffd050", "jasper": "3a3440 28242e d8d4dc 8a8494",
    "carol": "889871 5d6e52 a8b890", "beatrice": "4a7a48 345c36 6a9a60", "sasha": "26948d 14686b 38b0a4",
    "naomi": "edf6fc c1cada a6abbf", "silas": "2c2c30 1c1c20 44444a",
}
HAIR = {        # the shades of their hair
    "kellan": "b02c1a c0321b 982019 6a121e d8482c", "eve": "5c302b 401b20 472022 7a4636", "frank": "80665a a99786 6a5048", "otis": "e4e7eb b4b1bd cdcbd1 937784",
    "bob": "4a2a1f 3f1c20 6a4030", "henry": "6c3d26 4c251d 865033", "toby": "703e26 52231e 9c5a3c", "jasper": "892d6a 791052 74416c aa1c6d c194b8 d85aa0 e88cc0 f4b4d8 5a1040",
    "carol": "343434 252527 484a4c", "beatrice": "c0bbba 80777c a29a9b d0cdcc",
    "sasha": "412c29 361c26 4b312e", "naomi": "342e35 29272b 3e3c43", "silas": "3a3c34 2b2d29",
}
# who: body, head, hair colour (None = as it is), the new colours of the clothes, the card table's
# clothes, and what they look like now
WHO = {
    "caleb": ("frank", "kellan", "d8ac52", {"suit": "8a8e98", "tie": "2f7d6b"}, "8a8e98",
              "Short blonde hair, freckled fair skin, a light grey suit that is slightly too big, a green tie, and a shiny 'Junior Mayor' pin."),
    "mina": ("alice", "jasper", "c4622c", {"trousers": "35506e", "scarf": "e0b030"}, "e8dccb",
             "Short copper pixie cut, fair skin, a white shirt with a mustard-yellow neckerchief, and dark blue trousers."),
    "lionel": ("toby", "frank", "8a5a34", {"cardigan": "6f8a45", "trousers": "4a4650", "tie": "a8322c"}, "6f8a45",
               "Thinning brown hair, fair skin, a medium build, a moss-green cardigan over a white shirt with a red bow tie."),
    "eustace": ("henry", "otis", None, {"shirt": "4d6f9a", "apron": "4f7350"}, "4d6f9a",
                "Swept-back white hair, fair skin, a portly build, a blue shirt with rolled sleeves and a dark green shop apron."),
    "quincy": ("bob", "henry", "d9a648", {"apron": "7fa860", "trim": "4f7a3a", "shirt": "e39a78", "jeans": "6a5a4c"}, "e39a78",
               "Wavy blonde hair and a full blonde beard, light skin, a green apron over a peach-coloured shirt."),
    "casper": ("jack", "toby", "d9702c", {"uniform": "b23038", "trousers": "3a3440", "bag": "3d3a46"}, "b23038",
               "Floppy ginger hair, fair skin, a red bellhop's uniform with dark trousers and a dark shoulder bag."),
    "nico": ("player", "bob", "c9a066", {"hoodie": "8a6844", "jeans": "4d5a48", "pack": "5a6b8c"}, "8a6844",
             "Sandy hair, light stubble, a brown jacket, olive trousers, and a blue backpack overflowing with old maps."),
    "miriam": ("inez", "beatrice", "8f8a94", {"robe": "3a3a4a", "brooch": "e8e4d8"}, "3a3a4a",
               "Salt-and-pepper hair in a bun, fair skin, a simple long black robe with a small white brooch."),
    "tessa": ("carol", "eve", "d08a3c", {"cardigan": "2f9a94", "skirt": "6a3048"}, "2f9a94",
              "Honey-ginger hair in a bun, pale skin, a slim build, a teal cardigan and a dark burgundy skirt."),
    "kelsey": ("otis", "carol", "6a3e2c", {"uniform": "3f7a68", "bag": "b0402c"}, "3f7a68",
               "A dark brown bob, square glasses, pale skin, a green postal uniform with brass buttons and a red shoulder bag."),
    "felicity": ("eve", "jasper", "e4c474", {"coat": "5a5c68", "shirt": "e0709a", "trousers": "3c3e4a"}, "5a5c68",
                 "Short blonde hair, pale skin, a petite build, a sharp charcoal coat over a bright pink top."),
    "sloane": ("sasha", "naomi", None, {"suit": "e8792c"}, "e8792c",
               "Black braids tied back, dark skin, an athletic build, a bright orange tracksuit with a whistle around the neck."),
    "pippa": ("naomi", "sasha", "e0609c", {"coat": "3aa6a0", "dress": "f0c8d8"}, "3aa6a0",
              "Bright pink hair in a high ponytail, dark skin, a teal blazer over a pale pink dress, and yellow sneakers."),
    "arlo": ("gus", "silas", None, {"overalls": "6d7d4a", "scarf": "e0a82c", "shirt": "e0a82c"}, "d9a030",
             "Black hair in a top-knot, tan skin, an athletic build, olive-green overalls over a mustard-yellow shirt."),
}


def rgb(h: str) -> tuple[int, int, int]:
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


lum = lambda c: 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]                       # noqa: E731


def shades(text: str) -> list[tuple]:
    return [rgb(t) for t in text.split()]


def far(a, b) -> float:
    """How different two colours are: hue and saturation count more than how light they are."""
    la, lb = lum(a), lum(b)
    return 0.35 * (la - lb) ** 2 + sum(((x - la) - (y - lb)) ** 2 for x, y in zip(a, b))


class Paint:
    """Repaints pixels: each belongs to the piece with the nearest shade; a piece without a new
    colour stays as it is. Light and shadow are kept."""

    def __init__(self, pieces: list[tuple[list[tuple], tuple | None]], flat: float = 1, line: bool = True):
        self.pieces, self.flat, self.line = pieces, flat, line
        self.memo: dict = {}
        self.kind: dict = {}

    def __call__(self, c: tuple) -> tuple:
        if c[3] < 20:
            return c
        if c not in self.memo:
            self.memo[c] = self.paint(c, self.piece(c))
        return self.memo[c]

    def piece(self, c) -> int:
        """Which piece this colour belongs to; -1 = the outline."""
        if c not in self.kind:
            self.kind[c] = self._piece(c)
        return self.kind[c]

    def _piece(self, c) -> int:
        if self.line and max(c[:3]) < 34 or (self.line and c[1] < 30 and lum(c) < 45 and c[0] < 125 and min(c[0], c[2]) > c[1] + 8):   # the (purplish) outline
            return -1
        return min((min(far(c, s) for s in sh), i) for i, (sh, _) in enumerate(self.pieces))[1]

    def paint(self, c, i: int) -> tuple:
        if i < 0 or self.pieces[i][1] is None:
            return c
        sh, new = self.pieces[i]
        k = 1 + (lum(c) / lum(sh[0]) - 1) * self.flat
        out = [v * k for v in new] if k <= 1 else [v + (255 - v) * min(.75, (k - 1) * 0.6) for v in new]
        if k < 1:                                            # shadows a little cooler, never flat black
            out = [v + (1 - k) * d for v, d in zip(out, (14, 4, 16))]
        return (*(max(0, min(255, round(v))) for v in out), c[3])


@lru_cache(None)
def pic(path: str) -> Image.Image:
    return Image.open(NPCS / path).convert("RGBA")


@lru_cache(None)
def skin(who: str) -> tuple:
    """The shades of their skin, from the puppet's hands: light first."""
    s, got = pic(f"rig/{who}.png"), []
    for i in (6, 9):
        px = s.crop((i * R, 0, i * R + R, R)).load()
        got += [px[x, y][:3] for y in range(R) for x in range(R) if px[x, y][3] > 200 and px[x, y][0] > px[x, y][1] > px[x, y][2] and lum(px[x, y]) > 45]
    got.sort(key=lum, reverse=True)
    n = len(got)
    return tuple(got[int(n * f)] for f in (.05, .25, .5, .75, .95))


LEGS = ("trousers", "jeans", "skirt")                       # worn below the waist only


def repaint(im: Image.Image, paint, keep=None, legs=()) -> Image.Image:
    """`keep(x, y)`: leave this pixel as it is. A pixel or two of another piece in the middle of one (a
    light spot on a coat that looks like skin) belong to what is round them."""
    out = im.copy()
    px, src = out.load(), im.load()
    kind = {(x, y): paint.piece(src[x, y]) for y in range(im.height) for x in range(im.width) if src[x, y][3] >= 20}
    if legs:                                                 # (every frame is H high)
        for (x, y), k in kind.items():
            if k in legs and y % H < 92:
                kind[x, y] = min((min(far(src[x, y], s) for s in sh), i) for i, (sh, _) in enumerate(paint.pieces) if i not in legs)[1]
    for _ in range(2):
        was = dict(kind)
        for (x, y), k in was.items():
            if k < 0:
                continue
            near = [was.get((x + i, y + j), -1) for i in (-1, 0, 1) for j in (-1, 0, 1) if i or j]
            near = [n for n in near if n >= 0]
            if near and near.count(k) <= 2:
                most = max(set(near), key=near.count)
                if near.count(most) >= 4:
                    kind[x, y] = most
    for (x, y), k in kind.items():
        if not (keep and keep(x, y)):
            px[x, y] = paint.paint(src[x, y], k)
    return out


def biggest(im: Image.Image, least: int = 60) -> Image.Image:
    """Only what hangs together with the body: a cut-off end of a ponytail goes."""
    px, seen = im.load(), set()
    for y in range(im.height):
        for x in range(im.width):
            if (x, y) in seen or px[x, y][3] < 40:
                continue
            group, todo = [], [(x, y)]
            seen.add((x, y))
            while todo:
                p = todo.pop()
                group.append(p)
                for q in ((p[0] + 1, p[1]), (p[0] - 1, p[1]), (p[0], p[1] + 1), (p[0], p[1] - 1)):
                    if q not in seen and 0 <= q[0] < im.width and 0 <= q[1] < im.height and px[q][3] >= 40:
                        seen.add(q)
                        todo.append(q)
            if len(group) < least:
                for p in group:
                    px[p] = (0, 0, 0, 0)
    return im


def head_only(im: Image.Image, who: str, nb: int, mid: float) -> Image.Image:
    """Their head: down to the neck; in the last rows only the neck itself and the hair, not the
    collar and the shoulders that begin there."""
    out = im.copy()
    out.paste((0, 0, 0, 0), (0, nb + 2, im.width, im.height))
    worn = shades(CARD[who]) + [s for t in CLOTHES.get(who, {}).values() for s in shades(t)]
    look = Paint([(list(skin(who)), None), (shades(HAIR[who]), None), (worn, None)])
    px, src = out.load(), im.load()
    for y in range(nb - (8 if who == "naomi" else 3), nb + 2):       # (her braids end in a loose line)
        kinds = [look.piece(src[x, y]) if src[x, y][3] >= 20 else 9 for x in range(im.width)]
        for x, k in enumerate(kinds):
            hair_by = 1 in kinds[max(0, x - 1):x + 2]
            if (y > nb - 3 or who == "naomi") and not px[x, y - 1][3] or not (k == 1 or (k == 0 and abs(x - mid) < 13) or (k == -1 and (hair_by or abs(x - mid) < 11))):
                px[x, y] = (0, 0, 0, 0)
    return biggest(out)


def painters(who: str):
    body, head, hair, clothes, card, _ = WHO[who]
    sa, sb = list(skin(body)), list(skin(head))
    # the hands get the face's skin, if the two differ
    tone = None if abs(lum(sa[1]) - lum(sb[1])) < 12 else sb[0]
    on = Paint([(sa, tone)] + [(shades(s), rgb(clothes[n]) if n in clothes else None) for n, s in CLOTHES[body].items()])
    light = [(255, 255, 255)] if HAIR[head].split()[0] not in ("e4e7eb", "c0bbba") else []
    top = Paint([(sb + light, None), (shades(HAIR[head]), rgb(hair) if hair else None)])
    same = head in ("bob", "silas")                           # hair and shirt of one colour: told apart by where they are
    if head == "silas":                                      # the dark of his hands is the brown of his shirt
        sb = sb[:3]
    seat = Paint([(sb + ([(255, 255, 255)] if head not in ("eve", "naomi", "jasper") else []), None), (shades(CARD[head]), rgb(card))]
                 + ([] if same else [(shades(HAIR[head]), rgb(hair) if hair else None)])
                 + ([] if head == "toby" else [([(232, 190, 50), (250, 222, 110), (180, 130, 30)], None)]), flat=.3 if head == "jasper" else 1, line=head != "jasper")
    return on, top, seat


def middle(im: Image.Image, y: int, x0: int = 0) -> float:
    """The middle of what is drawn round this row."""
    px = im.load()
    xs = [x for yy in range(y - 3, y + 1) for x in range(im.width) if px[x, yy][3] > 60]
    return (min(xs) + max(xs)) / 2 if xs else im.width / 2


def neck_x(im: Image.Image, y: int, tones: tuple) -> float:
    px = im.load()
    xs = [x for yy in range(y - 4, y + 1) for x in range(im.width)
          if px[x, yy][3] > 60 and min(far(px[x, yy][:3], t) for t in tones) < 900]
    return sum(xs) / len(xs) if len(xs) > 8 else middle(im, y)


def join(a: Image.Image, head: Image.Image, na: int, nb: int, dx: int) -> Image.Image:
    """A head (head_only) on a's body (one frame)."""
    out = a.copy()
    out.paste((0, 0, 0, 0), (0, 0, a.width, na))
    out = biggest(out)
    over = Image.new("RGBA", a.size)
    over.paste(head, (dx, na - nb))
    out.alpha_composite(over)
    return out


def walk(who: str) -> Image.Image:
    body, head, *_ = WHO[who]
    on, top, _ = painters(who)
    legs = [i + 1 for i, n in enumerate(CLOTHES[body]) if n in LEGS]
    A = repaint(pic(f"walk/{body}.png"), on, legs=legs)
    na, nb = NECK[body], NECK[head]
    out = Image.new("RGBA", A.size)
    for r in range(4):
        for c in range(4):
            box = (c * W, r * H, c * W + W, r * H + H)
            a = A.crop(box)
            pa, pb = pic(f"walk/{body}.png").crop(box), pic(f"walk/{head}.png").crop(box)
            dx = round(middle(pa, 80) - middle(pb, 80)) if r in (0, 3) else round(middle(pa, 76) - middle(pb, 76))
            face = (lambda x, y, m=middle(pb, 80): 46 < y < nb and abs(x - m) < 14) if r == 0 and head == "beatrice" else None
            b = repaint(head_only(pb, head, nb, middle(pb, 80 if r in (0, 3) else 76)), top, face)
            out.paste(join(a, b, na, nb, max(-6, min(6, dx))), box)
    return out


def rig(who: str) -> tuple[Image.Image, dict]:
    body, head, *_ = WHO[who]
    on, top, _ = painters(who)
    info = json.loads((NPCS / "rig" / f"{body}.json").read_text(encoding="utf-8"))
    other = json.loads((NPCS / "rig" / f"{head}.json").read_text(encoding="utf-8"))
    A, B = pic(f"rig/{body}.png"), pic(f"rig/{head}.png")
    out = repaint(A, on, legs=[n + 1 for n, p in enumerate(CLOTHES[body]) if p in LEGS])
    i = info["layers"].index("head")
    out.paste((0, 0, 0, 0), (i * R, 0, i * R + R, R))
    j, k = info["joints"], other["joints"]
    # the walk sheet joined them at the neck of the walk frames: the same line here
    base = lambda w, o: o["joints"]["neck"][1] - (lambda b: round(b[1] + .47 * (b[3] - b[1])))(pic(f"walk/{w}.png").crop((0, 0, W, H)).getbbox())   # noqa: E731
    ya, yb = NECK[body] + base(body, info), NECK[head] + base(head, other)
    # what the body's own head picture has below that line (a collar, a scarf) stays
    own = repaint(A.crop((i * R, 0, i * R + R, R)), on, legs=[n + 1 for n, p in enumerate(CLOTHES[body]) if p in LEGS])
    own.paste((0, 0, 0, 0), (0, 0, R, ya))
    px = own.load()
    for y in range(ya, R):
        for x in range(R):
            if px[x, y][3] and (y > j["neck"][1] + 1):
                px[x, y] = (0, 0, 0, 0)                         # long hair over the shoulders goes with the old head
    face = (lambda x, y: yb - 19 < y < yb and abs(x - k["cx"]) < 14) if head == "beatrice" else None
    top_im = repaint(head_only(B.crop((i * R, 0, i * R + R, R)), head, yb, k["cx"]), top, face)
    cell = Image.new("RGBA", (R, R))
    cell.alpha_composite(own)
    moved = Image.new("RGBA", (R, R))
    moved.paste(top_im, (round(j["cx"] - k["cx"]), ya - yb))
    cell.alpha_composite(moved)
    out.paste(cell, (i * R, 0))
    j["top"] = cell.getbbox()[1]
    return out, info


def cards(who: str) -> Image.Image:
    """At the card table: the head's own pictures (its face makes the faces), in the new colours."""
    head = WHO[who][1]
    _, top, seat = painters(who)
    im = pic(f"cards/{head}.webp").copy()
    px, cw = im.load(), im.width // 6
    for c in range(6):
        rows = [sum(px[x, y][3] > 60 for x in range(c * cw, c * cw + cw, 2)) * 2 for y in range(im.height)]
        first = next(y for y, n in enumerate(rows) if n > 8)
        wide = max(rows[first:first + 90])
        # from the forehead down it may be hair, skin or clothes; hair like the shirt: from the shoulders
        neck = first + 118 if head not in ("bob", "silas") else next((y for y in range(first + 70, im.height) if rows[y] > wide * 1.12), first + 130)
        last = max(y for y, n in enumerate(rows) if n > 8)
        for y in range(im.height):
            for x in range(c * cw, c * cw + cw):
                # the coins they have won (fifth picture, in front of them) stay gold
                if c == 4 and y > last - (last - first) * 0.17 and 0.36 < (x - c * cw) / cw < 0.66:
                    r, g, b, _ = px[x, y]
                    if r > g > b and r - b > 70 and g > r * 0.55:
                        continue
                px[x, y] = (top if y < neck else seat)(px[x, y])
    return im


def portrait(strip: Image.Image, info: dict) -> Image.Image:
    import make_rigs
    layers = {n: strip.crop((i * R, 0, i * R + R, R)) for i, n in enumerate(info["layers"])}
    im = make_rigs.pose(layers, info["joints"], {}, resample=Image.NEAREST)
    im = im.crop(im.getbbox())
    f = min(128 / im.width, 192 / im.height)
    im = im.resize((round(im.width * f), round(im.height * f)), Image.LANCZOS)
    out = Image.new("RGBA", (128, 192))
    out.alpha_composite(im, ((128 - im.width) // 2, 192 - im.height))
    return out


def make(who: str) -> str:
    import make_sad_faces as sad
    import make_sit_frames
    import make_sleep_faces
    import make_stand_frames
    body, head, *_ = WHO[who]
    sheet = walk(who)
    sheet.save(NPCS / "walk" / f"{who}.png", optimize=True)
    strip, info = rig(who)
    strip.save(NPCS / "rig" / f"{who}.png", optimize=True)
    (NPCS / "rig" / f"{who}.json").write_text(json.dumps(info), encoding="utf-8")
    portrait(strip, info).save(NPCS / f"{who}.png", optimize=True)
    make_stand_frames.stand(sheet, make_stand_frames.HEM.get(body, make_stand_frames.KNEE)).save(NPCS / "stand" / f"{who}.png", optimize=True)
    make_sit_frames.save(who)
    face = strip.crop((R * sad.HEAD, 0, R * (sad.HEAD + 1), R))
    sad.sad(face, *sad.FACES[who]).save(NPCS / "sad" / f"{who}.png", optimize=True)
    make_sleep_faces.asleep(who).save(NPCS / "sleep" / f"{who}.png", optimize=True)
    cards(who).save(NPCS / "cards" / f"{who}.webp", quality=90, method=4)
    return who


def shift_faces(faces: dict) -> dict:
    """Where the eyes and the mouth are on the new people: where the head's owner has them, moved with it."""
    out = {}
    for who, (body, head, *_) in WHO.items():
        info, other = (json.loads((NPCS / "rig" / f"{w}.json").read_text(encoding="utf-8")) for w in (body, head))
        base = lambda w, o: o["joints"]["neck"][1] - (lambda b: round(b[1] + .47 * (b[3] - b[1])))(pic(f"walk/{w}.png").crop((0, 0, W, H)).getbbox())   # noqa: E731
        dx = round(info["joints"]["cx"] - other["joints"]["cx"])
        dy = NECK[body] + base(body, info) - NECK[head] - base(head, other)
        out[who] = tuple(b and (b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy) for b in faces[head])
    return out


def library(done: list[str], looks=lambda who: WHO[who][5]) -> None:
    """From the people without pictures to the ones who can move in."""
    cast_file, spare_file = ROOT / "data" / "cast.json", ROOT / "data" / "cast_spare.json"
    cast, spare = (json.loads(f.read_text(encoding="utf-8")) for f in (cast_file, spare_file))
    for c in [c for c in spare if c["id"] in done]:
        spare.remove(c)
        cast.append(c)
    for c in cast:
        if c["id"] in done:
            c["appearance"] = looks(c["id"])
    cast.sort(key=lambda c: c["slot"])
    for f, d in ((cast_file, cast), (spare_file, spare)):
        f.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def contact(ids: list[str], path: str) -> None:
    """Everyone: front, left, right, back, the puppet's portrait, sitting, asleep, sad."""
    page = Image.new("RGB", (W * 9 + 20, H * len(ids)), (200, 150, 100))
    for n, i in enumerate(ids):
        w, st, si = pic(f"walk/{i}.png"), pic(f"stand/{i}.png"), pic(f"sit/{i}.png")
        face = Image.alpha_composite(pic(f"rig/{i}.png").crop((R * 3, 0, R * 4, R)), pic(f"sad/{i}.png")).crop((24, 0, 120, R))
        cells = [w.crop((0, r * H, W, r * H + H)) for r in range(4)] + [pic(f"{i}.png").resize((W, H)), si.crop((W, 0, 2 * W, H)), si.crop((3 * W, 0, 4 * W, H)),
                                                                       pic(f"sleep/{i}.png"), face]
        for k, c in enumerate(cells):
            page.paste(c, (k * W + 10, n * H), c)
    page.save(path)


# (make_sad_faces.py and make_sleep_faces.py know the faces of these people too)
def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("who", nargs="*")
    a.add_argument("--sheet")
    a.add_argument("--no-library", action="store_true", help="only the pictures")
    a = a.parse_args()
    ids = a.who or list(WHO)
    with ProcessPoolExecutor(6) as pool:
        for who in pool.map(make, ids):
            print("ok", who, flush=True)
    if not a.no_library:
        library(ids)
    if a.sheet:
        contact(ids, a.sheet)


if __name__ == "__main__":
    main()
