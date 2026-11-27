"""Make two preview images from the current assets (handy after importing Flow art):
    docs/town_preview.png        map with every building pasted at its coordinates
    docs/characters_preview.png  all character sprites with names and jobs
"""
import json
from pathlib import Path

from PIL import Image, ImageDraw

from make_placeholder_assets import ASSETS, SEED, font

ROOT = Path(__file__).resolve().parents[1]


def main():
    seed = json.loads(SEED.read_text(encoding="utf-8"))
    town = Image.open(ASSETS / "map" / "village.png").convert("RGBA")
    for loc in seed["locations"]:
        b = Image.open(ASSETS / "locations" / f"{loc['id']}.png").convert("RGBA")
        b = b.resize((loc["width"], loc["height"]))
        town.alpha_composite(b, (loc["x"], loc["y"]))
    d = ImageDraw.Draw(town)
    lf = font(16)
    for loc in seed["locations"]:
        tw = d.textlength(loc["name"], font=lf)
        cx = loc["x"] + loc["width"] / 2
        d.rounded_rectangle([cx - tw / 2 - 6, loc["y"] - 12, cx + tw / 2 + 6, loc["y"] + 10], radius=5,
                            fill=(255, 252, 240), outline=(107, 90, 72))
        d.text((cx - tw / 2, loc["y"] - 11), loc["name"], font=lf, fill=(50, 40, 30))
    by_loc = {}
    for npc in seed["npcs"]:
        loc = next(l for l in seed["locations"] if l["id"] == npc["current_location"])
        i = by_loc.setdefault(loc["id"], 0)
        by_loc[loc["id"]] += 1
        s = Image.open(ASSETS / "npcs" / f"{npc['id']}.png").convert("RGBA").resize((40, 60))
        town.alpha_composite(s, (loc["x"] + loc["width"] // 2 + 14 + i * 40, loc["y"] + loc["height"] - 50))
    out = ROOT / "docs" / "town_preview.png"
    town.convert("RGB").save(out)
    print(out)

    people = [(n["id"], n["name"], n["occupation"]) for n in seed["npcs"]] + [("player", "玩家", "新居民")]
    cols = 6
    sheet = Image.new("RGB", (cols * 190, ((len(people) + cols - 1) // cols) * 290), (246, 241, 231))
    d = ImageDraw.Draw(sheet)
    f1, f2 = font(20), font(15)
    for i, (pid, name, job) in enumerate(people):
        x, y = (i % cols) * 190, (i // cols) * 290
        s = Image.open(ASSETS / "npcs" / f"{pid}.png").convert("RGBA").resize((128, 192), Image.NEAREST)
        sheet.paste(s, (x + 31, y + 20), s)
        d.text((x + 95 - d.textlength(name, font=f1) / 2, y + 220), name, font=f1, fill=(40, 30, 20))
        d.text((x + 95 - d.textlength(job, font=f2) / 2, y + 248), job, font=f2, fill=(110, 90, 70))
    out = ROOT / "docs" / "characters_preview.png"
    sheet.save(out)
    print(out)


if __name__ == "__main__":
    main()
