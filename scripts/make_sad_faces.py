"""Sad faces for the funeral: everyone is drawn with a smile, and nobody smiles at a graveside.

For each character a small transparent picture (npcs/sad/<id>.png, one 144 x 144 cell of the
puppet's strip) that lies over the puppet's head: eyes closed, the corners of the mouth down, a
tear. It turns and nods with the head (village.js puppetHTML, style.css .sadface).

    python scripts/make_sad_faces.py [--sheet preview.png]
"""
import argparse
import statistics
from pathlib import Path

from PIL import Image

NPCS = Path(__file__).resolve().parents[1] / "app" / "static" / "assets" / "npcs"
HEAD = 3                                       # the head's cell in the strip
# id: left eye, right eye, mouth (x0, y0, x1, y1 in the cell; None = leave it as it is)
FACES = {
    "alice": ((58, 50, 66, 57), (76, 50, 84, 57), (67, 63, 75, 66)),
    "arthur": ((57, 31, 66, 36), (75, 31, 84, 36), None),            # his moustache hangs already
    "beatrice": ((57, 46, 66, 54), (74, 46, 85, 54), (62, 58, 79, 66)),
    "bob": ((55, 45, 65, 55), (78, 45, 88, 55), (62, 61, 80, 67)),
    "bram": ((57, 31, 66, 36), (77, 31, 86, 36), (62, 44, 80, 49)),
    "carol": ((57, 45, 65, 52), (75, 45, 84, 52), (67, 58, 75, 61)),
    "clara": ((54, 38, 65, 47), (75, 38, 86, 47), (63, 54, 76, 58)),
    "dave": ((56, 48, 66, 55), (75, 48, 86, 55), (65, 63, 77, 66)),
    "eleanor": (None, (76, 49, 86, 57), (64, 61, 76, 65)),           # the monocle stays
    "eve": ((55, 50, 66, 59), (75, 50, 86, 59), (65, 63, 77, 66)),
    "felix": ((57, 43, 68, 52), (75, 43, 86, 52), (64, 59, 78, 65)),
    "frank": ((56, 40, 66, 48), (77, 40, 88, 48), (63, 52, 81, 58)),
    "grace": ((56, 47, 66, 56), (75, 47, 86, 56), (65, 60, 76, 64)),
    "greta": ((57, 50, 67, 58), (74, 50, 85, 58), (66, 63, 76, 66)),
    "gus": ((56, 41, 66, 49), (75, 41, 85, 49), (63, 55, 77, 60)),
    "henry": ((57, 42, 67, 49), (76, 42, 87, 49), (65, 57, 78, 62)),
    "inez": ((55, 46, 66, 57), (75, 46, 87, 57), (64, 62, 77, 65)),
    "ivy": ((56, 41, 67, 51), (75, 41, 87, 51), (65, 56, 77, 59)),
    "jack": ((60, 49, 69, 59), (78, 49, 88, 59), (68, 62, 80, 65)),
    "jasper": ((57, 46, 67, 55), (77, 46, 88, 55), (65, 61, 77, 67)),
    "jonah": ((57, 41, 67, 51), (75, 41, 87, 51), (66, 57, 77, 60)),
    "kellan": ((55, 39, 67, 48), (77, 39, 88, 48), (65, 54, 79, 58)),
    "leo": ((56, 37, 67, 46), (75, 37, 87, 46), (64, 52, 78, 56)),
    "martha": ((57, 39, 67, 50), (76, 39, 87, 50), (63, 54, 78, 59)),
    "naomi": ((54, 40, 65, 49), (74, 40, 86, 49), (64, 54, 75, 58)),
    "oliver": ((55, 47, 66, 57), (74, 47, 85, 57), (65, 62, 75, 66)),
    "otis": ((51, 42, 62, 51), (72, 42, 84, 51), (60, 58, 75, 63)),
    "player": ((56, 40, 67, 50), (76, 40, 88, 50), (66, 54, 78, 58)),
    "rhonda": ((58, 51, 68, 57), (75, 51, 86, 57), (65, 62, 77, 66)),
    "sadie": ((52, 43, 64, 51), (72, 43, 84, 51), (63, 55, 72, 59)),
    "sasha": ((51, 44, 63, 53), (70, 44, 82, 53), (62, 58, 73, 62)),
    "silas": ((56, 48, 67, 54), (75, 48, 87, 54), (66, 60, 77, 64)),
    "toby": ((55, 46, 67, 55), (75, 46, 87, 55), (65, 59, 77, 63)),
    "vera": ((56, 46, 67, 55), (76, 46, 87, 55), (63, 60, 77, 65)),
    "victor": ((54, 46, 66, 54), (74, 46, 87, 54), (65, 60, 76, 65)),
    "wendy": ((57, 36, 68, 46), (78, 36, 90, 46), (68, 50, 79, 54)),
}
# the people put together from two others (scripts/make_variants.py): their eyes and mouth are where the
# head's owner has them
import make_variants  # noqa: E402
FACES.update(make_variants.shift_faces(FACES))
import make_recolors  # noqa: E402
FACES.update({who: FACES[w[0]] for who, w in make_recolors.LOOKS.items()})      # the same face in other colours
TEAR, SHINE = (120, 190, 245, 255), (225, 243, 255, 255)


def tone(px, spots) -> tuple:
    """The usual colour of these pixels."""
    cs = [px[p][:3] for p in spots if px[p][3] > 200]
    return tuple(int(statistics.median(c[i] for c in cs)) for i in range(3)) + (255,)


def sad(head: Image.Image, left, right, mouth, tear: bool = True) -> Image.Image:
    px, out = head.load(), Image.new("RGBA", head.size)
    o = out.load()
    eyes = [e for e in (left, right) if e]
    # skin between the eyes, a row at a time, so the face keeps its light and shade
    gap = range(left[2] + 2 if left else right[0] - 9, right[0] - 1)
    for x0, y0, x1, y1 in eyes:
        dark = min((px[x, y] for x in range(x0, x1) for y in range(y0, y1) if px[x, y][3] > 200), key=lambda c: sum(c[:3]))
        for y in range(y0, y1):
            skin = tone(px, [(x, yy) for x in gap for yy in (y - 1, y, y + 1)])
            for x in range(x0, x1):
                o[x, y] = skin
        line = y1 - 3
        for x in range(x0 + 1, x1 - 1):          # the closed lid: it hangs in the middle
            o[x, line - (x < x0 + 3 or x >= x1 - 3)] = dark
            if x0 + 3 <= x < x1 - 3:
                o[x, line + 1] = tuple((a + b) // 2 for a, b in zip(dark, o[x, line + 1]))
    if mouth:
        x0, y0, x1, y1 = mouth
        around = [(x, y) for x in range(x0, x1) for y in (y0 - 2, y0 - 1, y1, y1 + 1)] + \
                 [(x, y) for y in range(y0, y1) for x in (x0 - 2, x0 - 1, x1, x1 + 1)]
        dark, skin = min((px[x, y] for x in range(x0, x1) for y in range(y0, y1)), key=lambda c: sum(c[:3])), tone(px, around)
        for y in range(y0, y1):
            for x in range(x0, x1):
                o[x, y] = skin
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        for x in range(cx - 4, cx + 5):          # the corners down
            o[x, cy + (0 if abs(x - cx) < 3 else 1 if abs(x - cx) == 3 else 2)] = dark
    if not tear:
        return out
    ex0, _, ex1, ey1 = eyes[-1]
    tx = (ex0 + ex1) // 2 + 1
    for y in range(ey1 - 1, ey1 + 4):
        for x in (tx, tx + 1):
            o[x, y] = SHINE if (x, y) == (tx, ey1 + 1) else TEAR
    return out


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--sheet")
    a = a.parse_args()
    (NPCS / "sad").mkdir(exist_ok=True)
    shown = []
    for who, (left, right, mouth) in FACES.items():
        head = Image.open(NPCS / "rig" / f"{who}.png").convert("RGBA").crop((144 * HEAD, 0, 144 * (HEAD + 1), 144))
        face = sad(head, left, right, mouth)
        face.save(NPCS / "sad" / f"{who}.png", optimize=True)
        shown.append(Image.alpha_composite(head, face).crop((36, 0, 108, 76)))
    if a.sheet:
        im = Image.new("RGB", (9 * 216, 4 * 228), (110, 130, 70))
        for i, s in enumerate(shown):
            s = s.resize((216, 228), 0)
            im.paste(s, (i % 9 * 216, i // 9 * 228), s)
        im.save(a.sheet)
    print(len(shown), "faces")


if __name__ == "__main__":
    main()
