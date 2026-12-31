"""Weather in Maple Creek: one plan per game day, the same for everyone.

weather_at(day, minute) -> {"kind", "label", "icon", "intensity", "temp_c", "outdoor_ok"}

kind: clear / cloudy / windy / fog / rain / storm. A day picks a main pattern
from a seeded die (autumn: rain and wind are common), e.g. "rain from 14:20
for 3 hours, the middle hour a thunderstorm" or "fog until 09:30". It only
depends on the day number, so the server, every browser and the NPC
simulation always agree, and nothing is stored.
No Flask in this file.
"""
from __future__ import annotations

import math
import random
from functools import lru_cache

LABEL = {"clear": "Clear", "cloudy": "Cloudy", "windy": "Windy", "fog": "Foggy",
         "rain": "Rain", "storm": "Thunderstorm"}
ICON = {"clear": "☀️", "cloudy": "☁️", "windy": "🍂", "fog": "🌫️", "rain": "🌧️", "storm": "⛈️"}
WET = ("rain", "storm")
OUTDOOR_TYPES = ("plaza", "park", "fair", "pool")     # places people skip when it pours


@lru_cache(maxsize=64)
def day_plan(day: int) -> dict:
    rng = random.Random(f"weather:{day}")
    main = rng.choices(["clear", "cloudy", "windy", "rain", "fog"], weights=[34, 24, 16, 18, 8])[0]
    plan = {"main": main, "base_temp": rng.uniform(8, 15), "segments": []}
    if main == "rain":
        start = rng.randint(6 * 60, 17 * 60)
        length = rng.randint(90, 300)
        plan["segments"].append((start, start + length, "rain"))
        if rng.random() < 0.35:                       # the heaviest part is a thunderstorm
            mid = start + length // 3
            plan["segments"].append((mid, mid + length // 3, "storm"))
        plan["rest"] = "cloudy"
    elif main == "fog":
        plan["segments"].append((0, rng.randint(8 * 60, 10 * 60), "fog"))
        plan["rest"] = "clear"
    else:
        plan["rest"] = main
    return plan


def weather_at(day: int, minute: int) -> dict:
    plan = day_plan(day)
    kind = plan["rest"]
    for start, end, k in plan["segments"]:          # later segments (storm) win
        if start <= minute < end:
            kind = k
    # warmest around 14:00, coldest before dawn
    temp = plan["base_temp"] + 5 * math.cos((minute - 14 * 60) / (24 * 60) * 2 * math.pi)
    if kind in WET:
        temp -= 3
    intensity = {"storm": 1.0, "rain": 0.6, "fog": 0.7, "windy": 0.6, "cloudy": 0.4}.get(kind, 0.0)
    return {"kind": kind, "label": LABEL[kind], "icon": ICON[kind], "intensity": intensity,
            "temp_c": round(temp), "outdoor_ok": kind not in WET}
