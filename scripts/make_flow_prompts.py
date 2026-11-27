"""Write docs/flow_prompts.md: one Google Flow prompt per image, generated from
data/world_seed.json (so new locations / NPCs get prompts automatically).

    python scripts/make_flow_prompts.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = json.loads((ROOT / "data" / "world_seed.json").read_text(encoding="utf-8"))

STYLE = ("cozy pixel art, life-simulation game asset, top-down three-quarter view, "
         "warm autumn palette with maple orange accents, soft lighting, clean outlines")
BUILDING_RULES = ("single isolated building, centered, the whole building and its front door visible, "
                  "front door facing the viewer at the bottom, plain pure white background, "
                  "no ground shadow, no text, no signs with letters, no people")
SPRITE_RULES = ("single full-body character sprite, standing, facing the viewer, chibi proportions, "
                "centered, plain pure white background, no shadow, no text")

TYPE_HINT = {
    "house": "small cottage home",
    "bakery": "bakery shop with striped awning, bread in the window",
    "cafe": "coffee shop with outdoor tables and a coffee cup sign",
    "town_hall": "town hall with white columns, flag, and wide stairs",
    "school": "small elementary school with a clock tower",
    "gym": "modern small gym with large windows and a dumbbell sign",
    "store": "general store with green awning and crates of goods",
    "flower": "flower shop with flower buckets at the entrance and living quarters upstairs",
    "salon": "hair salon with a barber pole",
    "library": "library with tall windows and stone steps",
    "plaza": "round town plaza with a stone fountain, seen from above",
    "tavern": "wooden tavern with a hanging beer mug sign and lanterns",
    "clinic": "small clinic with a red cross",
    "post": "post office with a red mailbox",
    "cinema": "small retro cinema with a marquee and movie posters",
    "museum": "small history museum with a classical facade",
    "hotel": "two-storey inn with flower boxes",
    "workshop": "carpenter's workshop with stacked wood and tools",
    "apartment": "three-storey apartment building with balconies",
    "chapel": "small white chapel with a steeple",
    "music_hall": "small concert hall with arched windows and a music note emblem",
    "park": "park lot seen from above: trees, flower beds, a bench, a small pond, footpaths",
    "fair": "festival ground seen from above: colorful tents, a small wooden stage, string lights",
    "farm": "farm lot seen from above: red barn, vegetable rows, a few maple trees",
    "pool": "outdoor swimming pool lot seen from above with deck chairs",
}


def ratio(w, h):
    r = w / h
    return "16:9" if r >= 1.6 else ("9:16" if r <= 0.6 else "1:1")


def main():
    lines = [
        "# Google Flow 生图清单",
        "",
        f"小镇：{SEED['town']['name']}。这份文件由 `scripts/make_flow_prompts.py` 根据 `data/world_seed.json` 自动生成。",
        "",
        "## 使用方法",
        "1. 打开 Google Flow，选择**图片**生成。每条提示词按表里的比例生成，挑一张最满意的。",
        "2. **所有图保持同一画风**：先生成 Alice 和面包店，满意后把这两张当参考图（Flow 的 ingredients / reference）再生成其余的图。",
        "3. 下载后**按“文件名”一栏改名**（扩展名 png/jpg/webp 都可以），全部放进同一个文件夹，例如 `D:\\flow_assets`。",
        "4. 运行：`.\\.venv\\Scripts\\python.exe scripts\\import_flow_images.py D:\\flow_assets --upload`",
        "   脚本会去掉白底、裁剪、按地块尺寸缩放，覆盖占位图并上传到 bucket。",
        "5. 地图背景（道路）由程序按坐标绘制，保证建筑精确放进地块。想要 Flow 画风的话，生成下面两张无缝贴图即可。",
        "",
        "## 统一画风（每条提示词都已包含）",
        f"> {STYLE}",
        "",
        "## 地图贴图（可选）",
        "| 文件名 | 比例 | 提示词 |",
        "|---|---|---|",
        f"| `grass.png` | 1:1 | seamless tileable texture of short green grass with tiny autumn leaves, top-down, {STYLE}, no objects |",
        f"| `road.png` | 1:1 | seamless tileable texture of a warm beige dirt road / cobblestone, top-down, {STYLE}, no objects |",
        "",
        f"## 地点（{len(SEED['locations'])} 张）",
        "| 文件名 | 地点 | 地块尺寸 | 比例 | 提示词 |",
        "|---|---|---|---|---|",
    ]
    for loc in SEED["locations"]:
        hint = TYPE_HINT.get(loc["type"], "building")
        if loc["type"] == "house":
            hint = f"small cottage home ({loc['description']})"
        rules = BUILDING_RULES if loc["type"] not in ("park", "fair", "farm", "pool", "plaza") else \
            "the whole lot fills the image, square-ish edges, plain pure white background outside the lot, no text, no people"
        prompt = f"{hint}, {STYLE}, {rules}"
        lines.append(f"| `{loc['id']}.png` | {loc['name']} | {loc['width']}×{loc['height']} | "
                     f"{ratio(loc['width'], loc['height'])} | {prompt} |")

    people = [(n["id"], n["name"], n["occupation"], n["appearance"]) for n in SEED["npcs"]]
    people.append(("player", "玩家", "新居民", SEED["map"]["player_appearance"]))
    lines += ["", f"## 人物（{len(people)} 张）", "| 文件名 | 人物 | 比例 | 提示词 |", "|---|---|---|---|"]
    for pid, name, job, look in people:
        lines.append(f"| `{pid}.png` | {name}（{job}） | 9:16 | {look}, {STYLE}, {SPRITE_RULES} |")

    out = ROOT / "docs" / "flow_prompts.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
