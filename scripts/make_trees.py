"""The trees of the map: eight whole ones cut out of the open-air scenes (see make_fronts.py), side by side
in one picture. village.js (drawTrees) stands them on the empty land in code, clear of every road and house,
so a road laid in god mode never runs over half a tree.

    python scripts/make_trees.py      ->  app/static/assets/map/trees.webp
"""
import json
from pathlib import Path

from PIL import Image

ASSETS = Path(__file__).resolve().parents[1] / "app/static/assets"
WHICH = [("square", 1), ("cemetery", 5), ("square", 2), ("cemetery", 6), ("festival_ground", 1),
         ("festival_ground", 3), ("festival_ground", 12), ("farm", 14)]
CELL = (140, 180)


def draw() -> Path:
    fronts = json.loads((ASSETS / "interiors/front/fronts.json").read_text(encoding="utf-8"))
    out = Image.new("RGBA", (CELL[0] * len(WHICH), CELL[1]), (0, 0, 0, 0))
    for i, (scene, n) in enumerate(WHICH):
        x, y, w, h, ax, ay = fronts[scene]["pieces"][n][:6]
        with Image.open(ASSETS / f"interiors/front/{scene}.webp") as im:
            tree = im.convert("RGBA").crop((ax, ay, ax + w, ay + h))
        tree = tree.crop(tree.getchannel("A").point(lambda a: 255 * (a > 40)).getbbox())
        k = min(CELL[0] / tree.width, CELL[1] / tree.height)
        tree = tree.resize((round(tree.width * k), round(tree.height * k)), Image.LANCZOS)
        out.alpha_composite(tree, (i * CELL[0] + (CELL[0] - tree.width) // 2, CELL[1] - tree.height))
    path = ASSETS / "map/trees.webp"
    out.save(path, quality=90, method=6)
    return path


if __name__ == "__main__":
    print(draw())
