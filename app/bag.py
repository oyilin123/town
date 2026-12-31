"""The backpack and the purse: what things there are, what they are good for, and who sells them.

The player's bag is {item id: how many}, their money a whole number of coins; both are kept with
their save (app/api.py: kept("bag"), kept("money")). Things come from shops, from townspeople and
from work (fish, vegetables), and go by being eaten, used or given away.
No Flask in this file.
"""
from __future__ import annotations

import re

START_MONEY = 60
# what a newcomer arrives with: a loaf, and a jar to bring to someone
START_BAG = {"bread": 1, "maple_syrup": 1}
BAG_SIZE = 20                    # things that fit in the backpack

# use: "eat" (used up), "read" / "play" (you keep it), "" (to give away). words: how people call it.
ITEMS: dict[str, dict] = {
    "bread":         dict(name="bread", icon="🍞", price=5, use="eat", effects={"hunger": -35},
                          words=["bread", "loaf", "面包"]),
    "cinnamon_roll": dict(name="cinnamon roll", icon="🥐", price=6, use="eat", effects={"hunger": -25, "fun": 6},
                          words=["cinnamon roll", "pastry", "肉桂卷"]),
    "cake":          dict(name="cake", icon="🍰", price=9, use="eat", effects={"hunger": -25, "fun": 12},
                          words=["cake", "蛋糕"]),
    "cookies":       dict(name="cookies", icon="🍪", price=5, use="eat", effects={"hunger": -15, "fun": 8},
                          words=["cookies", "cookie", "饼干", "曲奇"]),
    "sandwich":      dict(name="sandwich", icon="🥪", price=7, use="eat", effects={"hunger": -40},
                          words=["sandwich", "三明治"]),
    "coffee":        dict(name="coffee", icon="☕", price=4, use="eat", effects={"energy": 12, "fun": 3},
                          words=["coffee", "latte", "咖啡"]),
    "tea":           dict(name="hot tea", icon="🍵", price=4, use="eat", effects={"energy": 6, "fun": 5},
                          words=["hot tea", "tea", "茶"]),
    "stew":          dict(name="hot stew", icon="🍲", price=10, use="eat", effects={"hunger": -55, "fun": 5},
                          words=["hot stew", "stew", "soup", "炖菜", "汤"]),
    "snack":         dict(name="snack", icon="🥨", price=3, use="eat", effects={"hunger": -18},
                          words=["snack", "pretzel", "零食", "点心"]),
    "vegetables":    dict(name="vegetables", icon="🥕", price=4, use="eat", effects={"hunger": -20, "health": 3},
                          words=["vegetables", "vegetable", "carrots", "carrot", "蔬菜", "胡萝卜"]),
    "apple":         dict(name="apple", icon="🍎", price=2, use="eat", effects={"hunger": -12, "health": 2},
                          words=["apple", "apples", "fruit", "苹果", "水果"]),
    "fish":          dict(name="fish", icon="🐟", price=7, use="eat", effects={"hunger": -35, "health": 2},
                          words=["fish", "鱼"]),
    "chocolate":     dict(name="chocolate", icon="🍫", price=6, use="eat", effects={"hunger": -8, "fun": 10},
                          words=["chocolate", "巧克力"]),
    "maple_syrup":   dict(name="maple syrup", icon="🍁", price=8, use="eat", effects={"hunger": -5, "fun": 4},
                          words=["maple syrup", "syrup", "枫糖浆", "枫糖"]),
    "wine":          dict(name="wine", icon="🍷", price=12, use="eat", effects={"fun": 10, "energy": -5},
                          words=["wine", "红酒", "葡萄酒"]),
    "pumpkin":       dict(name="pumpkin", icon="🎃", price=6, use="", effects={}, words=["pumpkin", "pumpkins", "南瓜"]),
    "flowers":       dict(name="flowers", icon="💐", price=6, use="", effects={},
                          words=["flowers", "flower", "bouquet", "daisies", "花束", "鲜花", "花"]),
    "roses":         dict(name="roses", icon="🌹", price=12, use="", effects={}, words=["roses", "rose", "玫瑰花", "玫瑰"]),
    "mystery_novel": dict(name="mystery novel", icon="📕", price=10, use="read", effects={"fun": 18},
                          words=["mystery novel", "novel", "侦探小说", "推理小说", "小说"]),
    "old_book":      dict(name="old book", icon="📖", price=9, use="read", effects={"fun": 15},
                          words=["old book", "book", "旧书", "书"]),
    "toy":           dict(name="toy", icon="🧸", price=8, use="play", effects={"fun": 12},
                          words=["toy", "teddy", "kite", "玩具"]),
    "ring":          dict(name="ring", icon="💍", price=120, use="", effects={},
                          words=["engagement ring", "wedding ring", "ring", "戒指"]),
}
# made by hand (or picked by the roadside), so you never need to have bought them
HANDMADE = ("drawing", "letter", "card", "poem", "wildflower", "wildflowers", "画", "信", "贺卡", "诗", "野花")

# what each kind of shop sells over the counter (put in your bag, unlike eating there)
STOCK: dict[str, list[str]] = {
    "bakery": ["bread", "cinnamon_roll", "cake", "cookies"],
    "cafe": ["coffee", "sandwich"],
    "tavern": ["stew", "wine"],
    "store": ["snack", "apple", "vegetables", "chocolate", "maple_syrup", "old_book", "mystery_novel", "ring"],
    "farm": ["vegetables", "pumpkin"],
    "flower": ["flowers", "roses"],
    "bookshop": ["mystery_novel", "old_book"],
    "toy_shop": ["toy"],
    "tea_house": ["tea", "cake"],
    "fishing_hut": ["fish"],
}
# what a townsperson has to give, by a word in their job (the first is what they give when asked for food)
FROM_JOB = (("baker", ["bread", "cinnamon_roll", "cookies"]), ("pastry", ["cake", "cookies"]),
            ("barista", ["sandwich", "coffee"]), ("cafe", ["sandwich", "coffee"]),
            ("tavern", ["stew"]), ("cook", ["stew"]), ("chef", ["stew"]), ("innkeeper", ["stew"]),
            ("farmer", ["vegetables", "apple"]), ("gardener", ["apple", "flowers"]), ("fisher", ["fish"]),
            ("florist", ["snack", "flowers"]), ("librarian", ["snack", "old_book"]), ("tea", ["cake", "tea"]))


def stock(loc) -> list[str]:
    return STOCK.get(loc.type, [])


def view(item_id: str) -> dict:
    """An item as the page sees it."""
    i = ITEMS[item_id]
    return dict(id=item_id, name=i["name"], icon=i["icon"], price=i["price"], use=i["use"], effects=i["effects"])


def bag_view(bag: dict) -> list[dict]:
    return [dict(view(k), count=n) for k, n in bag.items() if k in ITEMS and n > 0]


def count(bag: dict) -> int:
    return sum(n for n in bag.values() if n > 0)


def change(bag: dict, delta: dict) -> tuple[dict, dict]:
    """The bag after putting in (+) and taking out (-); what no longer fits is returned too."""
    out, left = {k: n for k, n in bag.items() if k in ITEMS and n > 0}, {}
    for k, n in delta.items():
        if n > 0:
            fits = max(0, min(n, BAG_SIZE - count(out)))
            if n > fits:
                left[k] = n - fits
            n = fits
        have = out.get(k, 0) + n
        if have > 0:
            out[k] = have
        else:
            out.pop(k, None)
    return out, left


def find(text: str, only=None) -> str | None:
    """The item a text names ("some maple syrup", "一点面包"), the longest name first; `only`: among these."""
    t = str(text or "").lower().replace("_", " ")
    names = sorted(((w, k) for k, i in ITEMS.items() if only is None or k in only for w in i["words"]),
                   key=lambda x: -len(x[0]))
    for w, k in names:
        if (re.search(rf"\b{re.escape(w)}\b", t) if w.isascii() else w in t):
            return k
    return None


def handmade(text: str) -> bool:
    t = str(text or "").lower()
    return any(re.search(rf"\b{w}\b", t) if w.isascii() else w in t for w in HANDMADE)


def has_to_give(npc) -> list[str]:
    """What this person could hand the player, food first."""
    job = npc.occupation.lower()
    return next((items for w, items in FROM_JOB if w in job), ["snack", "apple"])


def food_from(npc, loc=None) -> str:
    """What they give someone hungry: what they make, else what the place they are at sells."""
    job = npc.occupation.lower()
    own = next((items[0] for w, items in FROM_JOB if w in job), None)
    here = next((i for i in stock(loc) if ITEMS[i]["effects"].get("hunger", 0) <= -18), None) if loc else None
    return own or here or "snack"


def best_food(bag: dict, hunger: float) -> str | None:
    """What to eat from the bag when this hungry: the most filling thing that is not wasted."""
    foods = [(k, -ITEMS[k]["effects"].get("hunger", 0)) for k, n in bag.items()
             if n > 0 and k in ITEMS and ITEMS[k]["use"] == "eat" and ITEMS[k]["effects"].get("hunger", 0) <= -10]
    if not foods:
        return None
    return min(foods, key=lambda f: (abs(hunger - f[1]) if f[1] <= hunger else 100 + f[1], f[0]))[0]


def text(delta: dict) -> str:
    """"2 bread and 1 fish" for the log."""
    bits = [f"{ITEMS[k]['name']}" + (f" x{abs(n)}" if abs(n) > 1 else "") for k, n in delta.items()]
    return " and ".join(bits)
