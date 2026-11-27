"""Draw simple placeholder images so the map works before real art exists.

Replace these later with images generated in Google Flow / Gemini
(keep the same file names), then run scripts/upload_assets.py.

    python scripts/make_placeholder_assets.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

ASSETS = Path(__file__).resolve().parents[1] / "app" / "static" / "assets"

BUILDINGS = {
    "square":     ((200, 200, 200), (150, 150, 150)),
    "bakery":     ((245, 222, 179), (196, 80, 60)),
    "cafe":       ((222, 200, 170), (110, 70, 40)),
    "library":    ((210, 210, 230), (70, 80, 140)),
    "alice_home": ((255, 240, 220), (220, 110, 140)),
}
PEOPLE = {
    "alice":  (220, 90, 110),
    "bob":    (70, 120, 200),
    "carol":  (90, 160, 100),
    "player": (240, 180, 40),
}


def village_map():
    img = Image.new("RGB", (960, 640), (155, 196, 122))
    d = ImageDraw.Draw(img)
    path = (214, 190, 150)
    d.rectangle([0, 300, 960, 340], fill=path)          # main road
    d.rectangle([460, 0, 500, 640], fill=path)          # cross road
    d.ellipse([380, 220, 580, 420], fill=path)          # plaza
    for x, y in [(60, 60), (880, 40), (60, 580), (900, 590), (360, 560), (600, 40)]:
        d.ellipse([x - 22, y - 22, x + 22, y + 22], fill=(90, 150, 80))   # trees
    d.ellipse([820, 230, 940, 290], fill=(120, 180, 220))                 # pond
    img.save(ASSETS / "map" / "village.png")


def building(name, wall, roof):
    img = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if name == "square":
        d.ellipse([14, 14, 114, 114], fill=wall, outline=roof, width=4)
        d.ellipse([46, 46, 82, 82], fill=(120, 180, 220))               # fountain
    else:
        d.rectangle([20, 56, 108, 118], fill=wall, outline=(60, 50, 40), width=2)
        d.polygon([(10, 60), (64, 14), (118, 60)], fill=roof, outline=(60, 50, 40))
        d.rectangle([54, 84, 74, 118], fill=(120, 80, 50))              # door
        d.rectangle([30, 70, 46, 86], fill=(170, 210, 240))             # windows
        d.rectangle([82, 70, 98, 86], fill=(170, 210, 240))
    img.save(ASSETS / "locations" / f"{name}.png")


def person(name, color):
    img = Image.new("RGBA", (48, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([14, 4, 34, 24], fill=(250, 220, 190), outline=(60, 40, 30))   # head
    d.rounded_rectangle([10, 24, 38, 54], radius=6, fill=color)              # body
    d.rectangle([14, 54, 21, 62], fill=(60, 60, 80))                         # legs
    d.rectangle([27, 54, 34, 62], fill=(60, 60, 80))
    img.save(ASSETS / "npcs" / f"{name}.png")


if __name__ == "__main__":
    for sub in ("map", "locations", "npcs"):
        (ASSETS / sub).mkdir(parents=True, exist_ok=True)
    village_map()
    for n, (w, r) in BUILDINGS.items():
        building(n, w, r)
    for n, c in PEOPLE.items():
        person(n, c)
    print("Placeholder assets written to", ASSETS)
