"""What the townspeople remember of a day they spent together (the player need not have been there).

At the end of a day (api.settle_town) their real lists are looked at: who had dinner with their child, who
raced whom at the pool, which children played together, who was at the festival. Each keeps a short memory
of it, from their own side, and they like each other a little better. No model calls; the same day always
gives the same memories. No Flask in this file.
"""
from __future__ import annotations

import random
import re

from . import family, festivals, life, routine, social

PER_DAY = 2                      # memories of this kind a person keeps from one day at most
# what they do at each festival (the same things you see there): "{a}" is the other one
FESTIVAL = {
    "market": ("{a} and I went round the stalls together at Market Day.", "I haggled over apples with {a} at Market Day.",
               "{a} and I danced to the fiddle at Market Day."),
    "lantern": ("{a} and I let our lanterns go together on Lantern Night.", "I stood by the fountain with {a} on Lantern Night and made a wish."),
    "harvest": ("{a} and I pulled on the same rope in the tug of war at the Harvest Fair.", "I ate far too much pie with {a} at the Harvest Fair.",
                "{a} and I danced in the ring at the Harvest Fair."),
    "music": ("I danced with {a} at Music Night.", "{a} and I sang along to every song at Music Night."),
}
QUIET = {"dinner": .3, "school": .4}      # everyday things: they do not remember every one of them


def _others(text: str, names: dict) -> list[str]:
    """The people named after "with" in "Having dinner with Sasha and Kellan"."""
    tail = text.partition(" with ")[2]
    return [i for n, i in names.items() if re.search(rf"\b{re.escape(n)}\b", tail)]


def memories(npcs: dict, locations: dict, day: int, low=(), temper=None, bonds=None, world=None) -> list[tuple]:
    """[(who, about whom, "18:30", text, importance, bond)] for game day `day` (1 = the first)."""
    names, out = {n.name: i for i, n in npcs.items()}, []
    lists = routine.today(npcs.values(), day - 1, locations, low)      # (life and routine count days from 0)
    for i in sorted(npcs):
        rng = random.Random(f"together:{day}:{i}")
        for e in lists[i].schedule:
            act, mates = e["activity"], _others(e["activity"], names)
            pick_up = re.match(r"Picking (.+) up from school", act)
            if pick_up and pick_up[1] in names:
                kid = names[pick_up[1]]
                if rng.random() < QUIET["school"]:
                    out.append((i, kid, e["time"], f"I picked {pick_up[1]} up from school, and we had a snack at home.", 3, 0))
                    out.append((kid, i, e["time"], f"{npcs[i].name} came to fetch me from school, and we had a snack at home.", 3, 0))
                continue
            if not mates:
                continue
            a = npcs[mates[0]].name
            place = locations[e["location"]].name if e["location"] in locations else "town"
            if "dinner" in act:
                if rng.random() < QUIET["dinner"]:
                    out.append((i, mates[0], e["time"], f"I had dinner at home with {' and '.join(npcs[m].name for m in mates)}.", 3, 0))
            elif "race" in act or "contest" in act:
                pair = sorted((i, mates[0]))
                won = random.Random(f"race:{day}:{pair}").choice(pair) == i
                what = "swam a race against" if "race" in act else "worked out against"
                out.append((i, mates[0], e["time"], f"I {what} {a} at the {place}. " + ("I won!" if won else f"{a} was too good for me."), 4, 3))
            elif family.child(npcs[i]) and family.child(npcs[mates[0]]):
                out.append((i, mates[0], e["time"], f"{a} and I played together: {place}.", 3, 2))
    out += _festival(npcs, locations, day, low, temper, world)
    count: dict[str, int] = {}
    keep = []
    for m in sorted(out, key=lambda m: -m[4]):
        count[m[0]] = count.get(m[0], 0) + 1
        if count[m[0]] <= PER_DAY:
            keep.append(m)
    return keep


def _festival(npcs, locations, day, low, temper, world) -> list[tuple]:
    """Who was with whom at that day's festival: people who like each other find each other."""
    f = festivals.on_day(day, locations)
    if not f or not temper:
        return []
    start, end = festivals._hm(f["from"]), festivals._hm(f["to"])
    mid = (start + end) // 2 // life.TICK * life.TICK
    if locations[f["venue"]].type in life.OPEN_AIR_TYPES and not life.weather.weather_at(day - 1, mid)["outdoor_ok"]:
        return []
    then = life.simulate_day(npcs, dict(locations), day - 1, mid, low=low)
    here = [i for i in sorted(npcs) if then[i].anim != "sleep" and not then[i].needs.get("sick") and festivals.goes(f, i, temper(i), mid)]
    rng, out, free = random.Random(f"festival:{day}"), [], list(here)
    rng.shuffle(free)
    while len(free) > 1:
        a = free.pop()
        kin = [b for b in free if family.related(npcs[a], npcs[b])]
        liked = sorted(free, key=lambda b: -social.bond(world, a, b, world.bonds) - 40 * rng.random()) if world else free
        b = kin[0] if kin and rng.random() < .5 else liked[0]
        free.remove(b)
        if world and social.bond(world, a, b, world.bonds) <= social.QUARREL:
            continue                                   # not those two
        text = rng.choice(FESTIVAL[f["id"]])
        out += [(a, b, f["to"], text.format(a=npcs[b].name), 5, 3), (b, a, f["to"], text.format(a=npcs[a].name), 5, 3)]
    return out
