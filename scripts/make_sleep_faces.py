"""Asleep in bed: on their back, eyes closed. Makes npcs/sleep/<id>.png (96 x 144, one frame) from the
cut-out puppet's parts (npcs/rig/) and the eye boxes in make_sad_faces.py.

Nobody sleeps in a hat: whoever wears one gets the bare head of someone with hair like theirs
(BARE_HEAD), over their own shoulders.

    python scripts/make_sleep_faces.py [--sheet preview.png]
"""
import argparse
import json

from PIL import Image

from make_sad_faces import FACES, HEAD, NPCS, sad

BARE_HEAD = {"alice": "wendy", "dave": "toby", "greta": "vera", "gus": "henry", "jack": "jonah", "rhonda": "inez"}
CELL, W, H = 144, 96, 144


def parts(who: str) -> tuple[list[Image.Image], dict]:
    strip = Image.open(NPCS / "rig" / f"{who}.png").convert("RGBA")
    rig = json.loads((NPCS / "rig" / f"{who}.json").read_text(encoding="utf-8"))
    return [strip.crop((CELL * i, 0, CELL * (i + 1), CELL)) for i in range(strip.width // CELL)], rig


def asleep(who: str) -> Image.Image:
    own, rig = parts(who)
    donor = BARE_HEAD.get(who, who)
    theirs, other = parts(donor)
    left, right, _ = FACES[donor]
    head = theirs[HEAD]
    head = Image.alpha_composite(head, sad(head, left, right, None, tear=False))
    if donor != who:                               # their hair and face, not their collar
        head.paste((0, 0, 0, 0), (0, round(other["joints"]["neck"][1]) + 1, CELL, CELL))
    body = Image.new("RGBA", (CELL, CELL))
    for i, layer in enumerate(own):
        if i != HEAD and not rig["layers"][i].startswith(("arm", "hand")):     # the arms are under the blanket
            body.alpha_composite(layer)
    # rounded shoulders where the arms were cut off
    nx, ny, bp = rig["joints"]["neck"][0], rig["joints"]["neck"][1], body.load()
    for y in range(CELL):
        half = 23 - max(0, ny + 9 - y) * 0.7
        for x in range(CELL):
            if abs(x - nx) > half:
                bp[x, y] = (0, 0, 0, 0)
    dx = round(rig["joints"]["neck"][0] - other["joints"]["neck"][0])
    dy = round(rig["joints"]["neck"][1] - other["joints"]["neck"][1])
    moved = Image.new("RGBA", (CELL, CELL))
    moved.paste(head, (dx, dy))
    body.alpha_composite(moved)
    x = (CELL - W) // 2
    return body.crop((x, 0, x + W, H))


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--sheet")
    a = a.parse_args()
    (NPCS / "sleep").mkdir(exist_ok=True)
    shown = []
    for who in FACES:
        im = asleep(who)
        im.save(NPCS / "sleep" / f"{who}.png", optimize=True)
        shown.append(im)
    if a.sheet:
        sheet = Image.new("RGB", (9 * 192, 4 * 200), (225, 215, 190))
        for i, im in enumerate(shown):
            im = im.resize((192, 288), 0).crop((0, 0, 192, 200))
            sheet.paste(im, (i % 9 * 192, i // 9 * 200), im)
        sheet.save(a.sheet)
    print(len(shown), "asleep")


if __name__ == "__main__":
    main()
