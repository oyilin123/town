"""What the player's character does when the player does nothing: they look after themselves.

Seldom, not all the time: outings are OUTING_GAP apart and at most OUTINGS_A_DAY.
After IDLE_AFTER game minutes without any key, click or message, the character does the most
pressing thing: eats (from the backpack first, else cooks or goes out), sleeps, washes, sees the
doctor, earns some money when broke, finds company or some fun. Nothing pressing: they do nothing.
Any input from the player stops it and they are in charge again (app/api.py settle_auto).
Pure rules, no model call, no Flask.
"""
from __future__ import annotations

import math

from . import bag as bags
from . import life

IDLE_AFTER = 60              # game minutes (the page also waits for some real time, village.js idleMinutes)
OUTING_GAP = 240             # game minutes between two outings (company, fun, work) of their own...
OUTINGS_A_DAY = 2            # ...and no more than this in a day: they live quietly, they don't rush about
BROKE = 15                   # coins: below this they look for work
DAY = ("08:00", "20:00")     # when they go out for company, fun and work


def _places(locations: dict, frm: str, hhmm: str, money: int, wet: bool, ok):
    """(location, function) pairs the player could use now, nearest first."""
    from . import weather
    here, out = locations.get(frm), []
    for loc in locations.values():
        if not loc.visible or not life.is_open(loc, hhmm) or (wet and loc.type in weather.OUTDOOR_TYPES):
            continue
        for f in life.functions_for(loc):
            if f.get("owner") or not ok(f) or not life.in_hours(life.FN_HOURS.get(f["id"]), hhmm) or f["id"] == "fair_stalls":
                continue
            if life.price(f) > money and not f.get("credit"):
                continue
            d = math.dist(life._door(here), life._door(loc)) if here else 0
            out.append((d, loc.id, f))
    return sorted(out, key=lambda x: (x[0], x[1], x[2]["id"]))


def choose(needs: dict, hhmm: str, bag: dict, money: int, locations: dict, here: str, home: str,
           wet: bool = False, rest: bool = False) -> dict | None:
    """The next thing to do, {"fn", "loc", "why"[, "item"]}, or None when nothing presses.
    `rest`: they were out not long ago, so only what the body needs counts."""
    n = needs
    use = lambda fid, loc, why, out=False: {"fn": fid, "loc": loc, "why": why, "outing": out}      # noqa: E731
    find = lambda ok: next(iter(_places(locations, here, hhmm, money, wet, ok)), None)   # noqa: E731
    def one_of(ok):                      # not always the nearest: another place at another hour
        near = _places(locations, here, hhmm, money, wet, ok)[:4]
        return near[int(hhmm[:2]) % len(near)] if near else None
    at_home = home in locations
    if n["sick"] or n["health"] < 35:
        doc = find(lambda f: f.get("cures"))
        if doc:
            return use(doc[2]["id"], doc[1], "You don't feel well")
    late = life.in_hours(("22:30", "05:30"), hhmm)
    if n["hunger"] >= 60:
        food = bags.best_food(bag, n["hunger"])
        if food:
            return {"fn": "eat_item", "loc": here, "item": food, "why": "You are hungry"}
        if at_home and (late or here == home or money < 8):
            return use("cook", home, "You are hungry")
        out = find(lambda f: f["kind"] == "eat" and f["effects"].get("hunger", 0) <= -25)
        if out:
            return use(out[2]["id"], out[1], "You are hungry")
        if at_home:
            return use("cook", home, "You are hungry")
    if n["energy"] <= 22 or (late and n["energy"] <= 80):
        if at_home:
            return use("sleep", home, "It is late" if late and n["energy"] > 22 else "You are tired")
    if n["hygiene"] <= 40 and at_home:
        return use("shower", home, "You need a wash")
    if rest or not life.in_hours(DAY, hhmm):
        return None
    if money < BROKE and n["energy"] >= 45 and n["hunger"] < 50:
        job = find(lambda f: life.wage(f) > 0)
        if job:
            return use(job[2]["id"], job[1], "You are nearly out of money", True)
    if n["social"] <= 25:
        out = one_of(lambda f: f["kind"] == "fun" and f["effects"].get("social", 0) >= 8 and n["energy"] >= 25)
        if out:
            return use(out[2]["id"], out[1], "You feel lonely", True)
    if n["fun"] <= 30:
        out = one_of(lambda f: f["kind"] == "fun" and f["effects"].get("fun", 0) >= 15
                   and n["energy"] + f["effects"].get("energy", 0) > 20)
        if out:
            return use(out[2]["id"], out[1], "You are bored", True)
    return None
