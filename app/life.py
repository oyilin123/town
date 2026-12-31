"""Daily life: what every building is FOR, and the needs that send people there.

Needs (0-100 each, plus a sick flag):
    hunger  0 = full,      100 = starving       -> eat at a food place
    energy  100 = rested,  0 = exhausted        -> sleep at home (or the inn)
    health  100 = healthy, 0 = very ill         -> the clinic cures sickness
    fun     100 = cheerful, 0 = bored           -> cinema, park, music hall...
    hygiene 100 = clean,    0 = filthy          -> a shower at home, the bathhouse, a swim
    social  100 = good company, 0 = lonely      -> talk to people, go where they are

NPCs: simulate_day() replays the current game day in 10-minute steps. Each NPC
follows their schedule, but a need can send them on an errand first: sick ->
clinic, starving -> nearest food place, exhausted -> home. The replay is
deterministic (seeded by day and NPC), so every request sees the same town and
nothing has to be written to the database every few seconds.

Player: needs are stored with the time they were last updated and decay
lazily (decay_player). Using a building applies its effects (use_function).

No Flask in this file.
"""
from __future__ import annotations

import math
import random
import re
from dataclasses import dataclass

from . import family, weather

STATS = ("hunger", "energy", "health", "fun", "hygiene", "social")
TICK = 10                         # game minutes per simulation step

# ---------------------------------------------------------------- building functions
# kind: eat / sleep / heal / fun / work / visit. "owner": only whoever lives there.
# words: phrases in a chat message that ask for this function ("watch a movie").
# price: coins you pay when you start; credit: you are never turned away for want of money (you pay
# what you have); wage: coins you are paid when done (a part of it when you stop early);
# gives: what goes into your backpack when done (app/bag.py).
FUNCTIONS: dict[str, dict] = {
    "buy_bread":   dict(kind="eat", icon="🍞", label="Eat fresh bread", minutes=20, price=5,
                        effects={"hunger": -45, "fun": 5}, words=["fresh bread"]),
    "cafe_meal":   dict(kind="eat", icon="☕", label="Coffee and a sandwich", minutes=30, price=8,
                        effects={"hunger": -35, "energy": 15, "social": 5}, words=["coffee", "sandwich", "latte"]),
    "hot_dinner":  dict(kind="eat", icon="🍲", label="Have a hot dinner", minutes=45, price=12,
                        effects={"hunger": -60, "fun": 10, "social": 8}, words=["dinner", "stew", "a drink", "beer"]),
    "buy_snack":   dict(kind="eat", icon="🥨", label="Have a snack", minutes=10, price=3,
                        effects={"hunger": -20}, words=["snack", "groceries"]),
    "fresh_food":  dict(kind="eat", icon="🥕", label="Eat fresh produce", minutes=20, price=4,
                        effects={"hunger": -30, "health": 3}, words=["vegetables", "produce", "fruit"]),
    "cook":        dict(kind="eat", icon="🍳", label="Cook a meal at home", minutes=40, owner=True, price=3, credit=True,
                        effects={"hunger": -40}, words=["cook"]),
    "inn_breakfast": dict(kind="eat", icon="🥞", label="Inn breakfast", minutes=30, price=7,
                          effects={"hunger": -40, "fun": 5}, words=["pancakes", "buffet"]),
    "tea_and_cake": dict(kind="eat", icon="🍵", label="Tea and a slice of cake", minutes=30, price=6,
                         effects={"hunger": -25, "fun": 10, "energy": 5}, words=["tea", "cake", "scone"]),
    "ice_cream":   dict(kind="eat", icon="🍦", label="Have an ice cream", minutes=15, price=4,
                        effects={"hunger": -10, "fun": 15}, words=["ice cream", "ice-cream", "sundae", "gelato"]),
    "grilled_fish": dict(kind="eat", icon="🐟", label="Eat grilled fish by the water", minutes=30, price=7,
                         effects={"hunger": -40, "fun": 5}, words=["fish", "grilled fish"]),
    "fair_stalls": dict(kind="fun", icon="🎪", label="Enjoy the festival stalls", minutes=60, price=5,
                        effects={"fun": 30, "hunger": -15, "social": 20}, words=["stalls", "fair", "carnival"]),

    "sleep":       dict(kind="sleep", icon="🛏️", label="Sleep", minutes=480, owner=True,
                        effects={"energy": 70, "health": 5}, words=[]),
    "inn_room":    dict(kind="sleep", icon="🛏️", label="Rent a room and sleep", minutes=480, price=20,
                        effects={"energy": 70, "health": 5, "hygiene": 30}, words=["rent a room"]),

    "see_doctor":  dict(kind="heal", icon="🩺", label="See the doctor", minutes=40, cures=True, price=10, credit=True,
                        effects={"health": 40}, words=[]),
    "pray":        dict(kind="heal", icon="🕯️", label="Sit quietly for a while", minutes=30,
                        effects={"health": 5, "fun": 10}, words=["pray", "meditate", "sit quietly"]),

    "workout":     dict(kind="fun", icon="🏋️", label="Work out", minutes=60, price=4,
                        effects={"health": 10, "energy": -20, "fun": 5, "hygiene": -20}, words=["work out", "workout", "exercise", "lift"]),
    "swim":        dict(kind="fun", icon="🏊", label="Go for a swim", minutes=45, price=3,
                        effects={"health": 8, "fun": 20, "energy": -15, "hygiene": 25}, words=["swim", "swimming"]),
    "read":        dict(kind="fun", icon="📚", label="Read a book", minutes=60,
                        effects={"fun": 20}, words=["read", "borrow a book"]),
    "haircut":     dict(kind="fun", icon="✂️", label="Get a haircut", minutes=40, price=10,
                        effects={"fun": 15, "hygiene": 15}, words=["haircut", "hair cut", "trim"]),
    "browse_books": dict(kind="fun", icon="📖", label="Browse and buy a book", minutes=30, price=9, gives="old_book",
                         effects={"fun": 15}, words=["buy a book", "bookshop", "bookstore", "browse books"]),
    "buy_toy":     dict(kind="fun", icon="🧸", label="Buy a toy", minutes=15, price=8, gives="toy",
                        effects={"fun": 20}, words=["toy", "teddy", "kite"]),
    "hot_bath":    dict(kind="heal", icon="♨️", label="Take a hot bath", minutes=60, price=6,
                        effects={"energy": 30, "health": 10, "fun": 10, "hygiene": 80}, words=["bathhouse", "hot spring", "soak", "sauna"]),
    "pay_respects": dict(kind="fun", icon="🪦", label="Pay your respects", minutes=20,
                         effects={"fun": -5, "health": 2}, words=["pay respects", "visit the grave", "graveyard", "cemetery"]),
    "fire_tour":   dict(kind="fun", icon="🚒", label="Look at the fire engine", minutes=20,
                        effects={"fun": 15}, words=["fire engine", "firefighters"]),
    "buy_flowers": dict(kind="fun", icon="💐", label="Buy a bouquet", minutes=10, price=6, gives="flowers",
                        effects={"fun": 10}, words=["bouquet"]),
    "fountain":    dict(kind="fun", icon="⛲", label="Relax by the fountain", minutes=20,
                        effects={"fun": 10, "energy": 5, "social": 25}, words=["relax", "people-watch", "sit by the fountain"]),
    "send_letter": dict(kind="fun", icon="✉️", label="Send a letter", minutes=15, price=2,
                        effects={"fun": 10, "social": 5}, words=["letter", "mail", "postcard"]),
    "movie":       dict(kind="fun", icon="🎬", label="Watch a movie", minutes=120, price=8,
                        effects={"fun": 40, "energy": -5}, words=["movie", "film"]),
    "stroll":      dict(kind="fun", icon="🌳", label="Take a walk in the park", minutes=40,
                        effects={"fun": 20, "health": 5, "social": 8}, words=["take a walk", "stroll"]),
    "swing":       dict(kind="fun", icon="🤸", label="Go on the swings", minutes=25,
                        effects={"fun": 12}, words=["swing", "swings"]),
    "slide":       dict(kind="fun", icon="🛝", label="Go down the slide", minutes=25,
                        effects={"fun": 9}, words=["slide"]),
    "hoops":       dict(kind="fun", icon="🏀", label="Shoot some hoops", minutes=40,
                        effects={"fun": 22, "health": 4, "energy": -8, "hygiene": -8}, words=["basketball", "hoops"]),
    "park_chess":  dict(kind="fun", icon="♟️", label="Play a game of chess", minutes=40,
                        effects={"fun": 20, "social": 8}, words=["chess"]),
    "picnic":      dict(kind="eat", icon="🧺", label="Have a picnic", minutes=30, price=5,
                        effects={"hunger": -30, "fun": 12, "social": 5}, words=["picnic"]),
    "carousel":    dict(kind="fun", icon="🎠", label="Ride the carousel", minutes=25, price=2,
                        effects={"fun": 16}, words=["carousel", "merry-go-round"]),
    "ferris_wheel": dict(kind="fun", icon="🎡", label="Ride the Ferris wheel", minutes=35, price=3,
                        effects={"fun": 24}, words=["ferris wheel", "big wheel"]),
    "archery":     dict(kind="fun", icon="🏹", label="Try the archery", minutes=25, price=1,
                        effects={"fun": 16}, words=["archery", "bow and arrow"]),
    "ring_toss":   dict(kind="fun", icon="🎯", label="Play the stall games", minutes=25, price=1,
                        effects={"fun": 15}, words=["ring toss", "stall games"]),
    "campfire":    dict(kind="eat", icon="🔥", label="Roast something at the campfire", minutes=30, price=2,
                        effects={"hunger": -20, "fun": 12, "social": 6}, words=["campfire", "roast"]),
    "pick_apples": dict(kind="fun", icon="🍎", label="Pick apples", minutes=30,
                        effects={"hunger": -12, "fun": 14, "energy": -4}, words=["pick apples", "apples"]),
    "hay_maze":    dict(kind="fun", icon="🌾", label="Walk the hay maze", minutes=30,
                        effects={"fun": 16}, words=["maze"]),
    "tyre_swing":  dict(kind="fun", icon="🛞", label="Swing in the tyre", minutes=25,
                        effects={"fun": 12}, words=["tyre swing", "tire swing"]),
    "water_slide": dict(kind="fun", icon="🛝", label="Go down the water slide", minutes=30, price=2,
                        effects={"fun": 20, "hygiene": 10}, words=["water slide"]),
    "volleyball":  dict(kind="fun", icon="🏐", label="Play volleyball", minutes=40,
                        effects={"fun": 22, "health": 4, "social": 6, "energy": -10, "hygiene": -8}, words=["volleyball"]),
    "hot_tub":     dict(kind="fun", icon="♨️", label="Sit in the hot tub", minutes=30, price=3,
                        effects={"fun": 14, "energy": 6, "hygiene": 15}, words=["hot tub"]),
    "sunbathe":    dict(kind="fun", icon="☀️", label="Lie in the sun", minutes=40,
                        effects={"fun": 12, "energy": 8}, words=["sunbathe", "lie in the sun"]),
    "busk":        dict(kind="fun", icon="🎤", label="Sing on the little stage", minutes=30,
                        effects={"fun": 16, "social": 8}, words=["sing on the stage", "busk"]),
    "feed_ducks":  dict(kind="fun", icon="🦆", label="Feed the ducks", minutes=20, price=1,
                        effects={"fun": 12}, words=["feed the ducks", "ducks"]),
    "exhibits":    dict(kind="fun", icon="🏺", label="Look at the exhibits", minutes=60, price=3,
                        effects={"fun": 25}, words=["exhibits", "exhibit", "history"]),
    "concert":     dict(kind="fun", icon="🎵", label="Listen to a concert", minutes=90, price=10,
                        effects={"fun": 35, "social": 8}, words=["concert", "band", "listen to music"]),
    "visit":       dict(kind="visit", icon="🏠", label="Visit the neighbors", minutes=30,
                        effects={"fun": 10, "social": 25}, words=["say hi to the neighbors", "drop by"]),

    "farm_work":   dict(kind="work", icon="🌾", label="Help in the fields", minutes=120, points=3, wage=26, gives="vegetables",
                        effects={"energy": -20, "hunger": 10, "fun": 10, "hygiene": -25}, words=["help in the fields", "farm work", "harvest"]),
    "repairs":     dict(kind="work", icon="🔨", label="Help with repairs", minutes=90, points=2, wage=20,
                        effects={"energy": -15, "fun": 5, "hygiene": -15}, words=["repair", "fix", "build"]),
    "take_class":  dict(kind="work", icon="✏️", label="Take an evening class", minutes=60, points=1, price=4,
                        effects={"fun": 10, "energy": -5, "social": 10}, words=["class", "learn", "lesson"]),
    "mill_work":   dict(kind="work", icon="🌾", label="Help at the mill", minutes=90, points=2, wage=20,
                        effects={"energy": -15, "hunger": 10, "fun": 8, "hygiene": -15}, words=["mill", "grind", "flour"]),
    "tend_plants": dict(kind="work", icon="🪴", label="Tend the plants", minutes=60, points=1, wage=10,
                        effects={"fun": 15, "energy": -5}, words=["water the plants", "garden", "plants"]),
    "go_fishing":  dict(kind="fun", icon="🎣", label="Go fishing", minutes=90, gives="fish",
                        effects={"fun": 25, "energy": -5}, words=["go fishing", "fishing"]),
    "festival_signup": dict(kind="work", icon="📜", label="Sign up for the Maple Festival", minutes=15, points=1,
                            effects={"fun": 10}, words=["sign up", "register for the festival"]),
    "shift":       dict(kind="work", icon="💼", label="Work a shift", minutes=180, points=2, wage=36,
                        effects={"energy": -20, "hunger": 10, "fun": -5, "hygiene": -10, "social": 15},
                        words=["work a shift", "work here", "a job", "earn money", "earn some money", "上班", "打工", "赚钱", "挣钱"]),
    "shower":      dict(kind="wash", icon="🛁", label="Take a bath", minutes=20, owner=True,
                        effects={"hygiene": 85, "energy": 3}, words=["shower", "take a bath", "wash myself", "wash up", "洗澡", "冲凉", "淋浴"]),
    # not offered anywhere: things from your backpack (their effects and length come with them)
    "eat_item":    dict(kind="eat", icon="🍽️", label="Eat something from your backpack", minutes=10, hidden=True,
                        effects={"hunger": -10}, words=[]),
    "enjoy_item":  dict(kind="fun", icon="📖", label="Enjoy something from your backpack", minutes=40, hidden=True,
                        effects={"fun": 10}, words=[]),
    # not offered anywhere: what happens when your energy runs out (api.settle_busy)
    "pass_out":    dict(kind="sleep", icon="😵", label="Passed out", minutes=240, hidden=True,
                        effects={"energy": 35, "fun": -10}, words=[]),
}

# how the log tells it: "You {did} at the Cafe."
DID = {
    "buy_bread": "ate fresh bread", "cafe_meal": "had coffee and a sandwich", "hot_dinner": "had a hot dinner",
    "buy_snack": "had a snack", "fresh_food": "ate fresh produce", "cook": "cooked a meal",
    "inn_breakfast": "had the inn breakfast", "fair_stalls": "enjoyed the festival stalls",
    "sleep": "slept", "inn_room": "rented a room and slept", "see_doctor": "saw the doctor",
    "pray": "sat quietly for a while", "workout": "worked out", "swim": "went for a swim",
    "read": "read a book", "haircut": "got a haircut", "browse_books": "browsed the shelves and bought a book",
    "tea_and_cake": "had tea and a slice of cake", "ice_cream": "had an ice cream",
    "grilled_fish": "ate grilled fish", "buy_toy": "bought a toy", "hot_bath": "took a hot bath",
    "pay_respects": "paid their respects", "fire_tour": "looked at the fire engine", "mill_work": "helped at the mill",
    "tend_plants": "tended the plants", "go_fishing": "went fishing", "buy_flowers": "bought a bouquet",
    "fountain": "relaxed by the fountain", "send_letter": "sent a letter", "movie": "watched a movie",
    "swing": "went on the swings", "slide": "went down the slide", "hoops": "shot some hoops", "park_chess": "played a game of chess",
    "picnic": "had a picnic", "feed_ducks": "fed the ducks",
    "carousel": "rode the carousel", "ferris_wheel": "rode the Ferris wheel", "archery": "tried the archery", "ring_toss": "played the stall games",
    "campfire": "roasted a skewer at the campfire", "pick_apples": "picked apples", "hay_maze": "walked the hay maze", "tyre_swing": "swung in the tyre",
    "water_slide": "went down the water slide", "volleyball": "played volleyball", "hot_tub": "sat in the hot tub", "sunbathe": "lay in the sun",
    "busk": "sang on the little stage",
    "stroll": "took a walk", "exhibits": "looked at the exhibits", "concert": "listened to a concert",
    "visit": "visited the neighbors", "farm_work": "helped in the fields", "repairs": "helped with repairs",
    "shift": "worked a shift", "shower": "took a bath", "eat_item": "ate something", "enjoy_item": "enjoyed something",
    "pass_out": "passed out from exhaustion and came round",
    "take_class": "took an evening class", "festival_signup": "signed up for the Maple Festival",
}

# places with no roof: people stay visible there instead of going inside
OPEN_AIR_TYPES = ("plaza", "park", "fair", "pool", "farm", "cemetery")

# what each kind of building offers (every type must be listed: tests/test_buildings.py)
TYPE_FUNCTIONS: dict[str, list[str]] = {
    "house":      ["sleep", "cook", "shower", "visit"],
    "apartment":  ["sleep", "cook", "shower", "visit"],
    "bakery":     ["buy_bread", "shift"],
    "cafe":       ["cafe_meal", "shift"],
    "tavern":     ["hot_dinner", "shift"],
    "store":      ["buy_snack", "shift"],
    "farm":       ["fresh_food", "farm_work", "pick_apples", "hay_maze", "tyre_swing", "feed_ducks"],
    "hotel":      ["inn_room", "inn_breakfast", "shift"],
    "clinic":     ["see_doctor"],
    "chapel":     ["pray"],
    "gym":        ["workout"],
    "pool":       ["swim", "water_slide", "volleyball", "hot_tub", "sunbathe"],
    "library":    ["read"],
    "salon":      ["haircut"],
    "flower":     ["buy_flowers", "shift"],
    "plaza":      ["fountain", "carousel", "park_chess", "busk"],
    "post":       ["send_letter", "shift"],
    "cinema":     ["movie"],
    "park":       ["stroll", "swing", "slide", "hoops", "park_chess", "go_fishing", "picnic", "feed_ducks", "ice_cream"],
    "museum":     ["exhibits"],
    "music_hall": ["concert"],
    "fair":       ["fair_stalls", "ferris_wheel", "carousel", "archery", "ring_toss", "campfire"],
    "workshop":   ["repairs"],
    "school":     ["take_class"],
    "town_hall":  ["festival_signup"],
    "bookshop":   ["browse_books", "shift"],      # the kinds below only come from god mode (data/building_variants.json)
    "tea_house":  ["tea_and_cake", "shift"],
    "ice_cream":  ["ice_cream", "shift"],
    "cemetery":   ["pay_respects"],
    "windmill":   ["mill_work"],
    "fire_station": ["fire_tour"],
    "toy_shop":   ["buy_toy", "shift"],
    "bathhouse":  ["hot_bath"],
    "greenhouse": ["tend_plants"],
    "fishing_hut": ["go_fishing", "grilled_fish"],
}

EAT_WORDS = ("eat", "hungry", "starving", "food", "lunch", "breakfast", "meal", "something to eat")
SLEEP_WORDS = ("sleep", "nap", "tired", "go to bed", "exhausted", "get some rest")
HEAL_WORDS = ("doctor", "sick", "ill", "fever", "checkup", "check-up", "medicine", "feel unwell", "hurt")


def functions_for(loc) -> list[dict]:
    """Functions a location offers: its own "functions" list if set, else by type."""
    ids = getattr(loc, "functions", None) or TYPE_FUNCTIONS.get(loc.type, [])
    return [dict(FUNCTIONS[f], id=f) for f in ids if f in FUNCTIONS]


# ---------------------------------------------------------------- opening hours
# When the doors are open, by type of building; a type that is not here never closes (the inn, the
# clinic with its night bell, every open-air place but the pool). A closing time past midnight
# is smaller than the opening one. People who live or work there come and go as they like.
HOURS = {
    "bakery": ("06:00", "18:00"), "cafe": ("07:00", "20:00"), "tavern": ("11:00", "02:00"),
    "store": ("08:00", "20:00"), "flower": ("08:00", "18:00"), "post": ("07:00", "18:00"),
    "chapel": ("06:00", "22:00"), "gym": ("06:00", "22:00"), "pool": ("07:00", "21:00"),
    "library": ("08:00", "20:00"), "salon": ("08:00", "18:00"), "cinema": ("12:00", "00:00"),
    "museum": ("08:00", "18:00"), "music_hall": ("12:00", "23:00"), "workshop": ("08:00", "18:00"),
    "school": ("07:00", "21:00"), "town_hall": ("08:00", "18:00"), "bookshop": ("08:00", "19:00"),
    "tea_house": ("08:00", "21:00"), "ice_cream": ("10:00", "22:00"), "windmill": ("08:00", "18:00"),
    "toy_shop": ("09:00", "18:00"), "bathhouse": ("08:00", "23:00"), "greenhouse": ("08:00", "18:00"),
    "fishing_hut": ("06:00", "20:00"), "fire_station": ("08:00", "20:00"),
}
# things only done at some hours, in a place that is open longer
FN_HOURS = {"inn_breakfast": ("06:00", "12:00"), "take_class": ("16:00", "21:00"),
            "farm_work": ("05:00", "20:00"), "fresh_food": ("05:00", "20:00"), "visit": ("07:00", "22:00")}


def in_hours(span, hhmm: str) -> bool:
    if not span:
        return True
    a, b = span
    return a <= hhmm < b if a < b else (hhmm >= a or hhmm < b)


def price(fn: dict) -> int:
    return int(fn.get("price", 0))


def wage(fn: dict) -> int:
    return int(fn.get("wage", 0))


def is_open(loc, hhmm: str) -> bool:
    return in_hours(HOURS.get(loc.type), hhmm)


def sleep_plan(energy: float) -> tuple[int, dict]:
    """How long the player sleeps, and what it does: until they are rested (a full night gives 70
    energy in 8 hours, a short nap less), 1 to 11 hours."""
    minutes = int(max(60, min(660, math.ceil((100 - energy) * 480 / 70 / 10) * 10)))
    return minutes, {"energy": round(minutes * 70 / 480), "health": max(1, round(minutes * 5 / 480))}


def can_use(fn: dict, loc_id: str, home: str) -> bool:
    return not fn.get("owner") or loc_id == home


def public_functions(loc) -> list[dict]:
    """For the API: what to show on a building's hover card and buttons."""
    return [dict(id=f["id"], kind=f["kind"], icon=f["icon"], label=f["label"], minutes=f["minutes"],
                 effects=f["effects"], points=f.get("points", 0), price=price(f), wage=wage(f), gives=f.get("gives"), cures=bool(f.get("cures")),
                 hours=FN_HOURS.get(f["id"]), owner_only=bool(f.get("owner")))
            for f in functions_for(loc)]


# ---------------------------------------------------------------- needs
def fresh_needs() -> dict:
    return {"hunger": 20.0, "energy": 85.0, "health": 100.0, "fun": 70.0, "hygiene": 80.0, "social": 60.0, "sick": False}


def full(needs: dict) -> dict:
    """Needs with every bar there (a save from before hygiene and social has neither)."""
    return needs if all(k in needs for k in STATS) else {**fresh_needs(), **needs}


def _clamp(v: float) -> float:
    return max(0.0, min(100.0, v))


def apply_effects(needs: dict, fn: dict) -> dict:
    out = dict(full(needs))
    for k, v in fn["effects"].items():
        out[k] = _clamp(out[k] + v)
    if fn.get("cures"):
        out["sick"] = False
    return out


def rounded(needs: dict) -> dict:
    return {**{k: round(needs[k]) for k in STATS}, "sick": bool(needs["sick"])}


def status_icons(needs: dict) -> list[str]:
    """Little icons over a head: what this person needs most."""
    icons = []
    if needs["sick"]:
        icons.append("🤒")
    if needs["hunger"] >= 70:
        icons.append("🍽️")
    if needs["energy"] <= 15:
        icons.append("😴")
    if needs.get("hygiene", 100) <= 15:
        icons.append("🪰")
    return icons


# per game minute, for the player (NPCs use the same rates per 10-minute tick)
RATE = {"hunger": 0.06, "energy": -0.08, "fun": -0.035, "hygiene": -0.045, "social": -0.025}
LONELY = 20                # below this much company you cheer down faster (LONELY_FUN per minute)
LONELY_FUN = 0.02


def gloom(mood: float) -> float:
    """How much a bad mood wears down health: 0 down to mood -40 (of -100..100), 1 at -100."""
    return max(0.0, min(1.0, (-40 - mood) / 60))


PLAYER_GLOOM_FUN = 20      # the player's mood is their fun: below this, health starts to go


def busy_needs(needs: dict, minutes: float, fn: dict, frac: float = 1.0) -> dict:
    """Needs `minutes` after `needs` were saved, all of them spent doing `fn`, of which `frac` is
    done: what it gives you comes bit by bit (you wake up as you sleep), a cure only at the end."""
    out = decay_player(needs, minutes, asleep=fn["kind"] == "sleep")
    part = {k: v * frac for k, v in fn["effects"].items()}
    return apply_effects(out, dict(fn, effects=part, cures=fn.get("cures") and frac >= 1))


def decay_player(needs: dict, minutes: int, asleep: bool = False) -> dict:
    """Needs after `minutes` of game time with no food or sleep. Deterministic:
    being starving or exhausted for a while makes you sick (no dice rolls)."""
    needs = full(needs)
    out = dict(needs)
    minutes = max(0, minutes)        # no cap: the clock stops while you are away, so a long gap is real play
                                     # (a 24 h cap froze health at ~14 and a player who did nothing never died)
    rate = dict(RATE, energy=0, fun=0, social=0, hygiene=-0.02) if asleep else RATE     # asleep you get neither tired nor bored
    for k, r in rate.items():
        out[k] = _clamp(out[k] + r * minutes)
    if not asleep:                   # nobody to talk to for a long time: it gets you down
        alone = max(0.0, minutes - max(0.0, (needs["social"] - LONELY) / -RATE["social"]))
        out["fun"] = _clamp(out["fun"] - LONELY_FUN * alone)
    starving = max(0.0, minutes - max(0.0, (90 - needs["hunger"]) / RATE["hunger"]))
    worn_out = 0.0 if asleep else max(0.0, minutes - max(0.0, (needs["energy"] - 5) / -RATE["energy"]))
    bad = max(starving, worn_out)
    # miserable (fun low) for a while: health goes too, faster the lower it is (about 25 a day at 0)
    low = 0.0 if asleep else max(0.0, minutes - max(0.0, (needs["fun"] - PLAYER_GLOOM_FUN) / -RATE["fun"]))
    misery = 0.018 * low * (1 - min(out["fun"], PLAYER_GLOOM_FUN) / (2 * PLAYER_GLOOM_FUN))
    out["health"] = _clamp(out["health"] - 0.1 * bad - (0.03 * minutes if out["sick"] else 0) - misery)
    if bad >= 120:                   # (staying up until you drop, once, does not make you ill by itself)
        out["sick"] = True
    return out


def death_cause(needs: dict) -> str | None:
    """The player's character dies when health reaches 0. Returns why, or None if alive."""
    if needs["health"] > 0:
        return None
    if needs["hunger"] >= 90:
        return "hunger"
    if needs["energy"] <= 5:
        return "exhaustion"
    if needs["fun"] <= PLAYER_GLOOM_FUN:
        return "despair"
    return "illness"


# ---------------------------------------------------------------- NPC day
@dataclass
class NPCDay:
    needs: dict
    location: str
    activity: str
    anim: str
    errand: str | None = None        # "eat" / "heal" / "sleep" while away from the schedule
    sheltering: bool = False         # stayed home because it is raining
    died: int | None = None          # the minute of the day their health ran out (they died)


def _hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def _door(loc):
    return loc.x + loc.width / 2, loc.y + loc.height


def _nearest(locations: dict, frm: str, kind: str):
    """Closest visible location offering a function of this kind (and that function)."""
    here = locations.get(frm)
    best = None
    for loc in locations.values():
        if not loc.visible:
            continue
        for fn in functions_for(loc):
            if fn["kind"] == kind and not fn.get("owner"):
                d = math.dist(_door(here), _door(loc)) if here else 0
                if best is None or d < best[0]:
                    best = (d, loc, fn)
    return best


def _schedule_entry(npc, hhmm: str) -> dict:
    if not npc.schedule:
        return {"location": npc.current_location, "activity": ""}
    cur = npc.schedule[-1]
    for s in npc.schedule:
        if s["time"] <= hhmm:
            cur = s
    return cur


def _hm(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


_OFF_DUTY = ("sleep", "rest", "relax", "heading home", "lunch", "dinner", "breakfast", "eating", "having a drink",
             "having coffee", "nap", "fresh air", "walk",
             # a newcomer's evenings (godworld.daily_routine): being at the tavern till late is no job there
             "over a drink", "chatting with neighbors", "telling stories", "looking for some excitement", "lazing",
             "quiet corner", "reading quietly")
_OFF = re.compile(r"\b(?:" + "|".join(map(re.escape, _OFF_DUTY)) + r")(?<!rest)|\brest(?:s|ing)?\b")   # "heating the baths" and "restocking" are work


# a plan the player made for them ("Silas goes to the concert at four every day") is no new job, unless it says so
_AT_WORK = re.compile(r"\bwork(?:s|ing)?\b(?! ?out)|\b(?:shift|job|serv\w*|teach\w*|running the|helping (?:out|at|in)|behind the (?:bar|counter))", re.I)


def off_duty(activity: str) -> bool:
    return bool(_OFF.search((activity or "").lower()))


def workplace(npc) -> str | None:
    """Where an NPC works: the place their schedule keeps them at longest while on duty (not
    sleeping, eating, resting...). Time at home counts 3/4, so live-in work (a farm, a tavern
    with rooms upstairs) still wins, but an evening of reading at home does not.
    In a room only they do the place's work; everyone else there is a visitor. (A child has no work.)"""
    if family.child(npc):
        return None
    sched = sorted(npc.schedule, key=lambda e: e["time"])
    hours: dict[str, float] = {}
    for i, e in enumerate(sched):
        if off_duty(e.get("activity", "")) or e.get("fixed") and not _AT_WORK.search(e.get("activity", "")):
            continue
        end = _hm(sched[i + 1]["time"]) if i + 1 < len(sched) else 24 * 60   # the night is not work
        span = end - _hm(e["time"])
        hours[e["location"]] = hours.get(e["location"], 0) + span * (0.75 if e["location"] == npc.home else 1)
    return max(hours, key=hours.get) if hours else None


def planned_place(entry: dict, t: int) -> str:
    """Where a schedule entry puts someone at minute `t`. An entry with "route"
    (e.g. the mail round) walks from stop to stop, `stop` minutes at each (default 30, never less: nobody rushes)."""
    route = entry.get("route")
    if not route:
        return entry["location"]
    i = max(0, t - _hm(entry["time"])) // max(30, entry.get("stop", 30))
    return route[i % len(route)]


# places where a shift is hard physical work: more tiring, more hungry
HEAVY_WORK = {"farm", "workshop"}

DEFAULT_SLEEP = {"from": "22:00", "to": "06:00"}


def sleep_time(npc, hhmm: str) -> bool:
    """Inside this person's sleep hours? Most sleep 22:00-06:00; night owls have their own."""
    s = getattr(npc, "sleep", None) or DEFAULT_SLEEP
    a, b = s["from"], s["to"]
    return a <= hhmm < b if a < b else (hhmm >= a or hhmm < b)


def _asleep(npc, at: str, hhmm: str) -> bool:
    return at == npc.home and sleep_time(npc, hhmm)


# ---------------------------------------------------------------- room for everyone
# How many people fit in a place at once (people who live there always get in).
# When a place is full nobody else goes in: they eat somewhere else or wait and try again.
CAPACITY = {
    "house": 4, "apartment": 8, "bakery": 9, "cafe": 10, "tavern": 14, "store": 6, "flower": 4,
    "salon": 4, "post": 5, "clinic": 6, "school": 30, "library": 10, "town_hall": 24, "museum": 12,
    "cinema": 20, "music_hall": 36, "gym": 8, "pool": 16, "hotel": 12, "workshop": 4, "chapel": 36,
    # the big places, where the whole town meets
    "farm": 24, "park": 36, "plaza": 60, "fair": 60, "bookshop": 6, "tea_house": 8, "ice_cream": 6,
    "cemetery": 60, "windmill": 4, "fire_station": 6, "toy_shop": 5, "bathhouse": 10, "greenhouse": 5, "fishing_hut": 4,
}


def capacity(loc) -> int:
    return getattr(loc, "capacity", 0) or CAPACITY.get(loc.type, 8)


def has_room(loc_id: str, occupancy: dict, locations: dict, home: str | None = None) -> bool:
    return loc_id == home or occupancy.get(loc_id, 0) < capacity(locations[loc_id])


def _eat_places(locations: dict, frm: str):
    """Places to eat, nearest first."""
    here = locations.get(frm)
    found = []
    for loc in locations.values():
        if not loc.visible:
            continue
        fn = next((f for f in functions_for(loc) if f["kind"] == "eat" and not f.get("owner")), None)
        if fn:
            found.append((math.dist(_door(here), _door(loc)) if here else 0, loc.id, fn))
    return sorted(found, key=lambda x: (x[0], x[1]))


def _open_eat_places(locations: dict, frm: str, hhmm: str):
    """The ones serving food at this hour."""
    return [p for p in _eat_places(locations, frm)
            if is_open(locations[p[1]], hhmm) and in_hours(FN_HOURS.get(next(
                (i for i, f in FUNCTIONS.items() if f["label"] == p[2]["label"]), "")), hhmm)]


@dataclass
class _Life:
    """One NPC's state while the day is replayed."""
    npc: object
    rng: random.Random
    needs: dict
    location: str
    errand: str | None = None
    errand_until: int = -1
    errand_place: str | None = None
    errand_fn: dict | None = None
    sheltering: bool = False
    waiting: str | None = None
    # their plan for this part of the day was full: {"slot": schedule time, "place", "full"}.
    # The schedule itself does not change; this only stands in until the next entry.
    alt: dict | None = None
    slot: str = ""
    died: int | None = None
    day: int = 0
    cured: bool = False         # saw the doctor today: not ill again before tomorrow
    wash_until: int = -1        # in the shower until this minute
    meal_until: int = -1        # having a meal (at home, or a bite where they are) until this minute


# where someone can go instead when their place is full: public places, not homes
NOT_A_STANDIN = {"house", "apartment", "hotel", "clinic"}


def _barred(npc, locations: dict) -> dict:
    """The places without those they may not go to (a child: the tavern)."""
    return {k: l for k, l in locations.items() if family.allowed(npc, l)} if family.child(npc) else locations


def _stand_in(lf: "_Life", full: str, slot: str, day: int, occupancy: dict, locations: dict, wet: bool, hhmm: str):
    """A random other place with room, the same every time this day is replayed."""
    rng = random.Random(f"{day}:{lf.npc.id}:{slot}:{full}")
    options = sorted(l.id for l in locations.values()
                     if l.visible and l.id != full and l.type not in NOT_A_STANDIN and is_open(l, hhmm)
                     and not (wet and l.type in weather.OUTDOOR_TYPES)
                     and has_room(l.id, occupancy, locations) and family.allowed(lf.npc, l))
    from . import routine                              # (not at the other end of a town that has grown)
    near = [i for i in options if routine._reach(lf.npc, locations[i], locations) <= routine.FAR]
    return rng.choice(near or options) if options else None


def _fallback(locations: dict) -> str:
    """Where people go when the place they want is gone: the square, else any open place."""
    if "square" in locations:
        return "square"
    return next((k for k, l in locations.items() if l.type in OPEN_AIR_TYPES), next(iter(locations)))


def simulate_day(npcs: dict, locations: dict, day: int, minute: int,
                 reserved: dict | None = None, vitals: dict | None = None, low=()) -> dict[str, NPCDay]:
    """Replay game day `day` from 00:00 up to `minute`, everyone together, 10 minutes a step.
    Places have room for `capacity` people; `reserved` = {location: people} already there
    (the player). Deterministic: the same day always plays out the same way.
    vitals: {npc_id: {"health", "sick"}} carried over from the day before (api.npc_vitals): health
    is not new every morning, so someone ill for days, or miserable for days, can die of it.
    What is on their list today, working day or day off: routine.today (low = who needs cheering up)."""
    from . import routine
    closed = {*routine.resting(npcs.values(), day, locations), *routine.unmanned(npcs.values(), locations)}      # nobody serves a meal there today
    serving = {k: l for k, l in locations.items() if k not in closed}
    npcs = routine.today(npcs.values(), day, locations, low)
    lives = []
    for npc in sorted(npcs.values(), key=lambda n: n.id):
        rng = random.Random(f"{day}:{npc.id}")
        n = {"hunger": rng.uniform(5, 25), "energy": rng.uniform(60, 80),
             "health": rng.uniform(88, 100), "fun": rng.uniform(50, 80), "sick": False}
        own = random.Random(f"{day}:{npc.id}:wash")      # (its own draw: the rest of the day stays as it was)
        n["hygiene"], n["social"] = own.uniform(45, 75), own.uniform(45, 80)
        if npc.schedule and npc.schedule[0]["time"] <= (getattr(npc, "sleep", None) or DEFAULT_SLEEP)["to"]:
            n["hygiene"] = 100.0                      # straight to work in the morning: they washed the night before
        carried = (vitals or {}).get(npc.id)
        if carried:
            n["health"], n["sick"] = float(carried.get("health", n["health"])), bool(carried.get("sick"))
        start = npc.home if npc.home in locations else npc.current_location
        lives.append(_Life(npc, rng, n, start if start in locations else _fallback(locations), day=day))

    for t in range(0, minute + 1, TICK):
        hhmm = _hhmm(t)
        wx = weather.weather_at(day, t)
        # 1. where everyone wants to be
        wants = {}
        for lf in lives:
            npc, n = lf.npc, lf.needs
            entry = _schedule_entry(npc, hhmm)
            spot = planned_place(entry, t)
            # a place that is gone (collapsed in god mode): the square instead, the town's meeting point
            planned = spot if spot in locations else (lf.location if lf.location in locations else _fallback(locations))
            if not family.allowed(npc, locations[planned]):
                planned = npc.home if npc.home in locations else _fallback(locations)
            lf.slot = entry.get("time", "")
            if lf.alt and lf.alt["slot"] == lf.slot and lf.alt["full"] == planned:
                planned = lf.alt["place"]           # still standing in for the full place
            else:
                lf.alt = None
            outdoors = locations[planned].type in weather.OUTDOOR_TYPES
            lf.sheltering = not wx["outdoor_ok"] and outdoors and npc.home in locations
            if lf.sheltering:                   # nobody sits in the park in the pouring rain
                planned = npc.home
            if lf.errand and t >= lf.errand_until:
                lf.errand = None
            if lf.errand is None and not sleep_time(npc, hhmm):
                if n["sick"] and planned != "clinic" and "clinic" in locations and locations["clinic"].visible \
                        and is_open(locations["clinic"], hhmm):
                    lf.errand, lf.errand_place, lf.errand_fn = "heal", "clinic", FUNCTIONS["see_doctor"]
                elif n["hunger"] >= 70 and not any(f["kind"] == "eat" for f in functions_for(locations[planned])):
                    places = _open_eat_places(_barred(npc, serving), planned, hhmm)
                    if places:
                        lf.errand, lf.errand_place, lf.errand_fn = "eat", places[0][1], places[0][2]
                elif n["energy"] <= 10 and planned != npc.home and npc.home in locations:
                    lf.errand, lf.errand_place, lf.errand_fn = "sleep", npc.home, FUNCTIONS["sleep"]
                if lf.errand:
                    lf.errand_until = t + max(TICK, lf.errand_fn["minutes"])
            wants[npc.id] = lf.errand_place if lf.errand else planned

        # 2. who gets in: whoever is already there, then people going home, then people
        #    on their schedule, then errands. A full place lets nobody else in.
        occupancy = dict(reserved or {})
        staying = [lf for lf in lives if wants[lf.npc.id] == lf.location]
        moving = [lf for lf in lives if wants[lf.npc.id] != lf.location]
        moving.sort(key=lambda lf: (wants[lf.npc.id] != lf.npc.home, lf.errand is not None, lf.npc.id))
        for lf in staying:
            lf.waiting = None
            occupancy[lf.location] = occupancy.get(lf.location, 0) + 1
        for lf in moving:
            goal = wants[lf.npc.id]
            if not has_room(goal, occupancy, locations, lf.npc.home) and lf.errand == "eat":
                other = next((p for p in _open_eat_places(_barred(lf.npc, serving), lf.location, hhmm)
                              if has_room(p[1], occupancy, locations, lf.npc.home)), None)
                if other:                       # the nearest is full: eat somewhere else
                    goal, lf.errand_place, lf.errand_fn = other[1], other[1], other[2]
            if not has_room(goal, occupancy, locations, lf.npc.home) and not lf.errand:
                # the plan for now is full: go somewhere else at random instead
                other = _stand_in(lf, goal, lf.slot, day, occupancy, serving, not wx["outdoor_ok"], hhmm)
                if other:
                    lf.alt = {"slot": lf.slot, "place": other, "full": goal}
                    goal = other
            if has_room(goal, occupancy, locations, lf.npc.home):
                lf.location, lf.waiting = goal, None
                lf.meal_until = lf.wash_until = -1             # what they were eating stays behind
            else:
                lf.waiting = goal               # full and nowhere else to go: wait, try again
            occupancy[lf.location] = occupancy.get(lf.location, 0) + 1

        # 3. how the step changes them
        for lf in lives:
            _live_step(lf, locations, hhmm, t, wx, occupancy.get(lf.location, 1) - 1)

    out = {}
    for lf in lives:
        npc, n, location, errand = lf.npc, lf.needs, lf.location, lf.errand
        place = locations[location].name
        if lf.waiting:
            activity, anim = f"Waiting: the {locations[lf.waiting].name} is full", "idle"
        elif lf.alt and not errand:
            activity = f"The {locations[lf.alt['full']].name} was full, so spending time at the {place}"
            anim = "idle"
        elif errand == "heal":
            activity, anim = f"Feeling sick, seeing the doctor at the {place}", "sick"
        elif errand == "eat":
            activity, anim = f"Grabbing a bite at the {place}", "eat"
        elif errand == "sleep":
            activity, anim = "Too tired, taking a nap at home", "sleep"
        elif lf.sheltering:
            activity, anim = "Staying in, out of the rain", "idle"
        else:
            now = _hhmm(minute // TICK * TICK)           # (the last step: they are not there before it)
            entry = _schedule_entry(npc, now)
            asleep = _asleep(npc, location, _hhmm(minute))
            activity = "Sleeping" if asleep else entry["activity"]
            anim = "sleep" if asleep else (entry.get("anim") or "idle")
            if not asleep and location == npc.home:
                if _before_work(npc, now):        # the list says what they did last night
                    activity = "Getting ready for the day"
                elif "heading home" in activity.lower():
                    activity = "Relaxing at home"
            if not asleep and location == npc.home and lf.wash_until > minute:
                activity, anim = "Taking a bath", "idle"
            elif not asleep and lf.meal_until > minute and not _is_meal(activity):
                h = minute // 60
                meal = "breakfast" if h < 11 else "lunch" if h < 16 else "dinner"
                activity = f"Having {meal} at home" if location == npc.home else f"Having a bite at the {place}"
                anim = "eat"
        if n["sick"] and not lf.waiting:
            anim = "sick" if anim != "sleep" else anim          # ill or not, asleep is asleep
        out[npc.id] = NPCDay(needs=n, location=location, activity=activity, anim=anim, errand=errand,
                             sheltering=lf.sheltering and not errand, died=lf.died)
    return out


_MEALS = ("lunch", "dinner", "breakfast", "eating", "sandwich", "supper")


def _is_meal(activity: str) -> bool:
    return any(w in activity.lower() for w in _MEALS)


def _before_work(npc, hhmm: str) -> bool:
    """Up, but nothing on their list has started yet today (a night owl's list may run past midnight:
    only the hours after they get up count)."""
    s = getattr(npc, "sleep", None) or DEFAULT_SLEEP
    return bool(npc.schedule) and s["to"] <= hhmm < npc.schedule[0]["time"]


def _meal_soon(npc, hhmm: str, within: int = 140) -> bool:
    """Is a meal next on their list? Then they wait for it."""
    ahead = [e for e in npc.schedule if e["time"] > hhmm]
    return bool(ahead) and _is_meal(ahead[0]["activity"]) and _hm(ahead[0]["time"]) - _hm(hhmm) <= within


def _live_step(lf: _Life, locations: dict, hhmm: str, t: int, wx: dict, company: int = 0) -> None:
    npc, n, location, errand = lf.npc, lf.needs, lf.location, lf.errand
    here = locations[location]
    at_goal = not lf.waiting
    awake = not sleep_time(npc, hhmm)
    # needs drift, by what they are doing: what a person does changes how they feel
    fns = functions_for(here)
    sleeping = _asleep(npc, location, hhmm) or (errand == "sleep" and at_goal)
    at_home = location == npc.home
    playing = any(f["kind"] == "fun" for f in fns) and not errand
    working = awake and not at_home and not playing and not errand and not lf.sheltering and at_goal
    if sleeping:
        d_hunger, d_energy, d_fun = 0.6, 5.0, 0.0
    elif working:                       # a shift at the bakery, the farm, the school...
        heavy = here.type in HEAVY_WORK
        d_hunger, d_energy, d_fun = (1.8, -1.3, -0.8) if heavy else (1.3, -1.0, -0.6)
    elif at_home:                       # resting at home
        d_hunger, d_energy, d_fun = 1.0, -0.3, -0.2
    else:
        d_hunger, d_energy, d_fun = 1.2, -0.8, -0.5
    n["hunger"] = _clamp(n["hunger"] + d_hunger)
    n["energy"] = _clamp(n["energy"] + d_energy)
    n["fun"] = _clamp(n["fun"] + d_fun)

    n["hygiene"] = _clamp(n["hygiene"] - (0.2 if sleeping else 0.9 if working and here.type in HEAVY_WORK else 0.45))
    if not sleeping:
        n["social"] = _clamp(n["social"] + (1.2 if company > 0 else -0.5))
    # a shower: after getting up, and at home later when they need one
    if at_home and awake and at_goal and n["hygiene"] < (70 if _before_work(npc, hhmm) else 40):
        n["hygiene"] = 100.0
        lf.wash_until = t + 2 * TICK

    # what the place does for them
    # they eat when hungry where there is food, at home too; breakfast before the day starts, and
    # at the meals on their list (a lunch break is for lunch)
    mealtime = not errand and at_goal and (at_home and _before_work(npc, hhmm)
                                           or _is_meal(_schedule_entry(npc, hhmm).get("activity", "")))
    if awake and n["hunger"] > (75 if _meal_soon(npc, hhmm) else 25 if mealtime else 45):
        food = next((f for f in fns if f["kind"] == "eat" and can_use(f, location, npc.home)), None)
        if food or at_home or mealtime:
            n["hunger"] = _clamp(n["hunger"] - max(45, -food["effects"].get("hunger", 0) if food else 0))
            if mealtime:
                n["hunger"] = min(n["hunger"], 15.0)     # a proper meal: nobody sits down to a second one
            lf.meal_until = t + 3 * TICK
    if location == "clinic" and n["sick"] and errand == "heal" and t + TICK >= lf.errand_until:
        lf.needs = n = apply_effects(n, FUNCTIONS["see_doctor"])
        lf.cured = True
    if any(f["kind"] == "fun" for f in fns):
        n["fun"] = _clamp(n["fun"] + 3)

    # health. A very bad mood wears it down too (gloom 0 at mood -40, 1 at -100): no getting better,
    # then a slow loss, and sickness comes more easily
    g = gloom(getattr(npc, "mood", 0))
    if n["hunger"] >= 90 or n["energy"] <= 5:
        n["health"] = _clamp(n["health"] - 1 - 0.3 * g)
    elif n["sick"]:
        n["health"] = _clamp(n["health"] - 0.4 - 0.3 * g)
    else:
        n["health"] = _clamp(n["health"] + 0.2 - 0.5 * g)
    if family.child(npc):
        n["health"] = max(30.0, n["health"])    # children fall ill, but always get over it
    if n["health"] <= 0 and lf.died is None:
        lf.died = t                     # their health ran out: they die (api.py lays them to rest)
    risk = 0.0004 + 0.004 * g + (0.01 if n["hunger"] >= 80 or n["energy"] <= 15 else 0)
    if not wx["outdoor_ok"] and (here.type in weather.OUTDOOR_TYPES or here.type == "farm"):
        risk += 0.002                   # caught in the rain
    if lf.rng.random() < risk and not n["sick"] and not lf.cured and not (lf.day <= 1 and family.child(npc)):     # (well on the first day: all three in class)
        n["sick"] = True
