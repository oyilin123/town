"""What a townsperson does on a given day: their usual list (NPC.schedule), but not the same every day.

- Day 1 is a Monday. On working days people work as their list says. The evening after work varies:
  about half the time it is the usual one, otherwise the tavern, a film, a walk, an evening at home...
  Everybody has their own tastes. On Friday and Saturday more people go to the tavern.
- Days off: offices, the school, the library... are off at the weekend; shops and other places people
  go to in their free time stay open then, and whoever works there has one day off during the week.
  The tavern and the inn always have somebody (two who share a bar take turns).
- Somebody in low spirits (`low`), or who simply had a bad day, does something to unwind that evening, in
  their own way: a drink at the tavern (the favourite), a swim, the gym, a walk, a film, music.
- Now and then a few people meet after work for a friendly contest at the pool or the gym.
- After school a parent fetches their child (_school_run); they have dinner together at home most evenings, and
  after 20:00 one of the parents is at home (_family_evening). The children often play together (_playmates).
- On working days too no two are the same: lunch somewhere else, a walk before work, another errand after it,
  up and to bed a little earlier or later (_vary, _hours).
- When the town has grown, people keep to their own part of it (_reach): the old residents to the old town and
  what is new round the corner, those in the new quarter to theirs. Every few days (about one in six, some
  people more, some less) somebody goes further for once and has a look at a place in the other part.
- The first day, and anybody whose day was changed in god mode ("fixed" entries), stay as listed.

Drawn from the day and the person, so the same day always plays out the same way. No Flask in this file.
"""
from __future__ import annotations

import hashlib
import math
import random
import re
from copy import copy

from . import family, life

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
WEEKEND_OFF = {"school", "town_hall", "library", "museum", "post", "workshop", "fire_station"}
SUNDAY_OFF = {"clinic", "farm"}
NEVER_OFF = {"tavern", "hotel"}
SHOPS = {"bakery", "cafe", "tea_house", "ice_cream", "salon", "store", "flower", "bookshop", "toy_shop"}   # no owner, no shop
MANNED = {"tavern", "cafe", "bakery", "tea_house", "ice_cream"}      # nobody there to serve: nobody comes for a meal or a drink
USUAL = .5                          # how often the evening is the usual one
BAD_DAY = .04                       # how often a day simply went badly
EVENING = 17 * 60                   # nothing before this hour depends on how somebody feels today
LOW_MOOD = 10                       # below this mood somebody needs cheering up

# (type of place, what they do there, how popular): only words the page can act out (roomMode)
BY_DAY = [("park", "Taking a walk in the park", 1.2), ("park", "Playing chess in the park", .7), ("park", "Fishing off the pier", .5),
          ("park", "Having a picnic in the park", .6), ("park", "Shooting hoops in the park", .4), ("park", "Feeding the ducks", .3),
          ("cafe", "Having coffee", 3), ("library", "Reading", 1.5),
          ("pool", "Swimming a few lengths", 2), ("gym", "Working out", 1.5), ("museum", "Visiting the museum", 1),
          ("plaza", "Chatting with friends", 2.5), ("cinema", "Watching a film", 1.5), ("flower", "Browsing the flowers", .7),
          ("store", "Shopping", 1), ("home", "Relaxing at home", 2), ("bookshop", "Browsing the shelves", 1),
          ("farm", "Picking apples at the farm", .7), ("plaza", "Playing chess on the square", .4), ("plaza", "Riding the carousel", .25), ("plaza", "Singing on the little stage", .3),
          ("pool", "Playing volleyball", .5), ("pool", "Sitting in the hot tub", .5), ("pool", "Sunbathing by the pool", .5), ("fair", "Trying the archery at the fair", .4), ("fair", "Riding the Ferris wheel", .5), ("fair", "Sitting by the campfire", .3),
          ("tea_house", "Having coffee", 1), ("ice_cream", "Having a snack", 1)]
BY_NIGHT = [("tavern", "Having a drink", 4), ("tavern", "Chatting with friends", 2), ("cinema", "Watching a film", 2),
            ("music_hall", "Listening to the concert", 2), ("park", "Taking an evening walk", 1),
            ("plaza", "Chatting with friends", 1), ("home", "Relaxing at home", 3), ("home", "Reading at home", 1.5),
            ("gym", "Working out", .7), ("pool", "Swimming a few lengths", .7), ("bathhouse", "Taking a bath", 1)]
UNWIND = [("tavern", "Having a quiet drink to cheer up", 4), ("pool", "Swimming to clear their head", 2),
          ("gym", "Working out to blow off steam", 2), ("park", "Taking a walk to clear their head", 1.5),
          ("cinema", "Watching a film to cheer up", 1.5), ("music_hall", "Listening to the music to cheer up", 1.5),
          ("bathhouse", "Taking a bath to unwind", 1)]
CONTESTS = [("pool", "Swimming a race"), ("gym", "Working out in a friendly contest")]
CONTEST_EVERY = 3                   # one in so many days, on any of them; the pool and the gym take turns
CONTEST = (18 * 60 + 30, 20 * 60)
SMALL = 7                           # a child up to this age never walks home from school alone
SNACK = 50                          # minutes at home together after school
LUNCH = [("cafe", "Having lunch", 2.5), ("tavern", "Having lunch", 1.5), ("bakery", "Having lunch", 1.5), ("park", "Eating a sandwich on a bench", 1), ("tea_house", "Having lunch", 1)]
MORNING = ("Taking a morning jog", "Taking a morning walk")
DINNER = [("home", "Having dinner at home", 3), ("tavern", "Having dinner at the tavern", 2.5), ("cafe", "Having dinner", 1.5)]


OLD_TOWN = (-40, -40, 2440, 1540)   # the town as it was before it grew (map px): in it nothing is far
FAR = 900                           # px from home and from work: further than this is another part of town
OUTING = (.08, .16)                 # how often somebody goes that far: at least so often, and up to so much more
OUTING_PULL = 3                     # that day a place over there tempts them so much more


def _at(loc) -> tuple[float, float]:
    d = getattr(loc, "door", None)
    return (d["x"], d["y"]) if d else (loc.x + loc.width / 2, loc.y + loc.height)


def _in_old_town(loc) -> bool:
    (x, y), (x0, y0, x1, y1) = _at(loc), OLD_TOWN
    return x0 <= x <= x1 and y0 <= y <= y1


def _reach(npc, loc, locations: dict) -> float:
    """How far a place is from somebody's home or work, whichever is closer; 0 = both in the old town."""
    own = [locations[i] for i in {npc.home, life.workplace(npc)} if i in locations]
    if not own or _in_old_town(loc) and any(_in_old_town(o) for o in own):
        return 0
    return min(math.dist(_at(o), _at(loc)) for o in own)


def outing_day(npc, day: int) -> bool:
    """Do they feel like going to the other part of town today?"""
    return not family.child(npc) and _draw("outing", day, npc.id) < OUTING[0] + OUTING[1] * _draw("roams", npc.id)


def weekday(day: int) -> int:
    """0 = Monday ... 6 = Sunday. Day 1 is a Monday."""
    return (day - 1) % 7


def _draw(*key) -> float:
    return int.from_bytes(hashlib.sha256(":".join(map(str, key)).encode()).digest()[:4], "big") / 2 ** 32


def day_off(npc, day: int, locations: dict) -> bool:
    """Is this one of their days off? (Not on the very first day.)"""
    job = locations.get(life.workplace(npc) or "")
    if day <= 1 or job is None or job.type in NEVER_OFF:
        return False
    wd = weekday(day)
    if job.type in WEEKEND_OFF:
        return wd >= 5
    if job.type in SUNDAY_OFF:
        return wd == 6
    return wd == int(_draw("off", npc.id) * 5)


def resting(npcs, day: int, locations: dict) -> dict[str, list[str]]:
    """The shops that stay closed today because everyone who works there has the day off: {place: names}."""
    staff: dict[str, list] = {}
    for n in npcs:
        place = life.workplace(n)
        if place in locations and locations[place].type in SHOPS:
            staff.setdefault(place, []).append(n)
    return {p: [n.name for n in who] for p, who in staff.items()
            if all(day_off(n, day, locations) and not any(e.get("fixed") for e in n.schedule) for n in who)}


def unmanned(npcs, locations: dict) -> set[str]:
    """New places for a meal or a drink where nobody works yet."""
    staffed = {life.workplace(n) for n in npcs}
    return {i for i, l in locations.items() if l.type in MANNED and i not in staffed}


def _sleep(npc) -> tuple[int, int]:
    """(gets up, goes to bed) in minutes of the day; a bedtime after midnight counts as just before it."""
    s = getattr(npc, "sleep", None) or life.DEFAULT_SLEEP
    bed = life._hm(s["from"])
    return life._hm(s["to"]), bed if bed >= 12 * 60 else 24 * 60 - 10


def _step(m: float) -> int:
    return int(m) // life.TICK * life.TICK


class _Day:
    def __init__(self, npc, day: int, locations: dict, shut: set):
        self.npc, self.day, self.locations, self.shut = npc, day, locations, shut
        self.rng = random.Random(f"routine:{day}:{npc.id}")
        self.done: set[str] = set()                   # not the same place twice in a day
        self.roams = outing_day(npc, day)             # one place in the other part of town, today
        self.reach = {i: _reach(npc, l, locations) for i, l in locations.items()}

    def pick(self, options, a: int, b: int, boost: dict | None = None) -> tuple[str, str]:
        """(place, activity) for the time from a to b: somewhere open all that time, with its staff there."""
        found, weights = [], []
        for kind, act, much in options:
            much *= .3 + 2.2 * _draw("taste", self.npc.id, kind)
            much *= (boost or {}).get(kind, 1)
            if kind == "home":
                places = [self.npc.home]
            else:
                places = sorted(l.id for l in self.locations.values() if l.type == kind and l.visible
                                and l.id not in self.shut and l.id not in self.done and l.id != life.workplace(self.npc)
                                and life.is_open(l, life._hhmm(a)) and life.is_open(l, life._hhmm(b - life.TICK)))
            there = [p for p in places if self.reach.get(p, 0) > FAR]
            if there and self.roams and b - a >= 60:
                places, much = there, much * OUTING_PULL
            elif there:
                places = [p for p in places if p not in there]
            if places:
                if any(self.reach.get(p, 0) for p in places) and len(places) > 1:      # rather the one close by
                    place = self.rng.choices(places, [1 / (300 + self.reach.get(p, 0)) ** 2 for p in places])[0]
                else:
                    place = self.rng.choice(places)
                found.append((place, act))
                weights.append(much)
        place, act = self.rng.choices(found, weights)[0] if found else (self.npc.home, "Relaxing at home")
        if place != self.npc.home:
            self.done.add(place)
            self.roams = self.roams and self.reach.get(place, 0) <= FAR
        return place, act


def _entry(m: int, place: str, act: str) -> dict:
    return {"time": life._hhmm(m), "location": place, "activity": act}


def _evening(d: _Day, start: int, low: bool, regular: bool) -> list[dict]:
    """From `start` to bed: dinner if there is time for it, somewhere for the evening, home."""
    bed = _sleep(d.npc)[1]
    home_by = max(_step(bed - d.rng.choice((20, 30, 50, 80))), min(_step(bed - 20), start + 80))
    tavern = {l.id for l in d.locations.values() if l.type == "tavern"}
    if home_by - start < 60:
        return [_entry(start, d.npc.home, "Relaxing at home")]
    out, t = [], start
    if low:
        home_by = min(home_by, t + d.rng.choice((90, 120, 150)))
        out = [_entry(t, *d.pick(UNWIND, t, home_by))]
    else:
        boost = {"tavern": (1.7 if weekday(d.day) in (4, 5) else 1) * (1.6 if regular else 1)}
        if start < 19 * 60 + 30 and home_by - start >= 110:
            place, act = d.pick(DINNER, t, t + 60, boost)
            out.append(_entry(t, place, act))
            t += 60
            if place in tavern and d.rng.random() < .6:   # already there: they stay for a drink
                out.append(_entry(t, place, "Having a drink"))
                return out + [_entry(home_by, d.npc.home, "Relaxing at home")]
        until = min(home_by, t + d.rng.choice((60, 90, 120, 180)))
        place, act = d.pick(BY_NIGHT, t, until, boost)
        out.append(_entry(t, place, act))
        home_by = until
    if out[-1]["location"] != d.npc.home:
        out.append(_entry(home_by, d.npc.home, "Relaxing at home"))
    return out


def _free_day(d: _Day, low: bool) -> list[dict]:
    """A day off: a slow morning, out and about, and an evening."""
    up = _sleep(d.npc)[0]
    out, t = [], _step(max(up + 60, 8 * 60) + d.rng.randrange(0, 50))
    if d.locations[life.workplace(d.npc)].type == "farm":    # the animals don't know what day it is
        out.append(_entry(up, d.npc.home, "Feeding the animals"))
    out.append(_entry(t, d.npc.home, "Having a slow breakfast at home"))
    t = _step(max(t + 60, 9 * 60 + 30 + d.rng.randrange(0, 60)))
    lunch = _step(12 * 60 + d.rng.randrange(0, 60))
    if lunch - t >= 50:
        out.append(_entry(t, *d.pick(BY_DAY, t, lunch)))
    out.append(_entry(lunch, *d.pick([("home", "Having lunch at home", 2), ("cafe", "Having lunch", 2.5),
                                      ("tavern", "Having lunch", 1.5), ("bakery", "Having lunch", 1)], lunch, lunch + 60)))
    t, mid = lunch + 60, _step(15 * 60 + d.rng.randrange(0, 60))
    out.append(_entry(t, *d.pick(BY_DAY, t, mid)))
    start = _step(17 * 60 + 30 + d.rng.randrange(0, 60))
    out.append(_entry(mid, *d.pick(BY_DAY, mid, start)))
    d.done -= {l.id for l in d.locations.values() if l.type == "tavern"}      # lunch there and a drink later is fine
    return out + _evening(d, start, low, False)


KID_PLAY = [("park", "Playing in the park", 4), ("plaza", "Playing on the square", 3), ("pool", "Swimming a few lengths", 2),
            ("library", "Reading", 1.2), ("ice_cream", "Having a snack", 2), ("bakery", "Having a snack", 1.2), ("farm", "Playing at the farm", 1.5), ("fair", "Playing at the fair", 2),
            ("toy_shop", "Browsing the shelves", 1.5), ("cinema", "Watching a film", 1.2), ("home", "Playing at home", 1)]


def _kid_day(npc, day: int, locations: dict, shut: set) -> list[dict]:
    """A child's day: school on weekdays, playing in the afternoon, home for dinner. Free at the weekend."""
    d, usual = _Day(npc, day, locations, shut), sorted(npc.schedule, key=lambda e: e["time"])
    home = _step(17 * 60 + 40 + d.rng.randrange(0, 40))
    evening = [_entry(home, npc.home, "Having dinner at home"), _entry(home + 60, npc.home, d.rng.choice(("Playing at home", "Reading at home")))]
    if weekday(day) < 5:
        after = [i for i, e in enumerate(usual) if locations.get(e["location"]) and locations[e["location"]].type == "school"]
        if not after or after[-1] + 1 >= len(usual):
            return usual
        i = after[-1] + 1
        t = life._hm(usual[i]["time"])
        mid = t + _step(60 + d.rng.randrange(0, 40))
        return usual[:i] + [_entry(t, *d.pick(KID_PLAY, t, mid)), _entry(mid, *d.pick(KID_PLAY, mid, home))] + evening
    out, t = [_entry(8 * 60 + 30, npc.home, "Having a slow breakfast at home")], _step(10 * 60 + d.rng.randrange(0, 40))
    out.append(_entry(t, *d.pick(KID_PLAY, t, 12 * 60)))
    out.append(_entry(12 * 60, npc.home, "Having lunch at home"))
    mid = _step(15 * 60 + d.rng.randrange(0, 40))
    return out + [_entry(13 * 60, *d.pick(KID_PLAY, 13 * 60, mid)), _entry(mid, *d.pick(KID_PLAY, mid, home))] + evening


def _after_work(schedule: list[dict], job: str) -> int:
    """Index of the first thing on the list after their last work of the day, not before EVENING."""
    last = max((i for i, e in enumerate(schedule) if e["location"] == job
                and not life.off_duty(e["activity"])), default=-1)
    i = last + 1
    while i < len(schedule) and life._hm(schedule[i]["time"]) < EVENING:
        i += 1
    return i


def _vary(d: _Day, usual: list[dict], job: str, after: int) -> list[dict]:
    """A working day with small differences: a turn in the park first, lunch somewhere else than usual, and what
    they do between the end of work and the evening (index `after`)."""
    out, up = [dict(e) for e in usual], _sleep(d.npc)[0]
    last = max((i for i, e in enumerate(usual[:after]) if e["location"] == job), default=-1)
    first = next((i for i, e in enumerate(usual) if e["location"] == job and not life._is_meal(e["activity"])), 0)         # (some start at noon)
    for i, e in enumerate(out):
        t = life._hm(e["time"])
        end = life._hm(out[i + 1]["time"]) if i + 1 < len(out) else t + 60
        kind = getattr(d.locations.get(e["location"]), "type", "")
        if "having lunch" in e["activity"].lower() and kind in {k for k, _, _ in LUNCH} and (d.rng.random() < .55 or e["location"] in d.shut):
            place, act = d.pick(LUNCH, t, end)
            if place != d.npc.home or e["location"] in d.shut:
                e.pop("route", None)
                e.update(location=place, activity=act)
        elif (last < i < after and t >= 14 * 60 or i < first and t >= 9 * 60 and e["location"] != d.npc.home) and not life._is_meal(e["activity"]) and end - t >= 40 and (d.rng.random() < .55 or e["location"] in d.shut):
            place, act = d.pick(BY_DAY, t, end)
            e.pop("route", None)                       # (the mayor's round of the town: not today)
            e.update(location=place, activity=act)
    parks = [l.id for l in d.locations.values() if l.type == "park" and l.visible]
    work = next((life._hm(e["time"]) for e in out if e["location"] != d.npc.home), 0)
    a, b = _step(up + 40), work - life.TICK
    if parks and job != d.npc.home and b - a >= 40 and life.weather.weather_at(d.day, a)["outdoor_ok"] and d.rng.random() < .1 + .35 * _draw("early", d.npc.id):
        out = [e for e in out if life._hm(e["time"]) >= work]
        out = [_entry(a, d.npc.home, "Having breakfast at home"), _entry(a + 20, parks[0], MORNING[int(_draw("jog", d.npc.id) * 2)])] + out
    return out


def _hours(npc, day: int) -> dict | None:
    """Up and to bed a little earlier or later than usual."""
    s, rng = getattr(npc, "sleep", None) or life.DEFAULT_SLEEP, random.Random(f"hours:{day}:{npc.id}")
    if day <= 1 or family.child(npc):
        return getattr(npc, "sleep", None)
    first = min((life._hm(e["time"]) for e in npc.schedule), default=0)
    up, bed = life._hm(s["to"]), life._hm(s["from"])
    late = up + rng.choice((-20, -10, 0, 0, 10, 20, 30))
    if late > up and first - late < 50:
        late = up
    if up <= first < 12 * 60 and first - up < 30:
        late = up                                  # straight from bed to work
    if 21 * 60 <= bed <= 23 * 60:
        bed += rng.choice((-20, -10, 0, 0, 10, 20, 30))
    return {"from": life._hhmm(bed), "to": life._hhmm(late)}


def _todays(npc, day: int, locations: dict, off: bool, shut: set, low: bool) -> list[dict]:
    usual = sorted(npc.schedule, key=lambda e: e["time"])
    job = life.workplace(npc)
    if day <= 1 or not usual or npc.home not in locations or any(e.get("fixed") for e in usual):
        return usual
    if family.child(npc):
        return _kid_day(npc, day, locations, shut)
    d = _Day(npc, day, locations, shut)
    low = low or d.rng.random() < BAD_DAY
    if off:
        return _free_day(d, low)
    i = _after_work(usual, job)
    stays_in = .85 if (getattr(npc, "family", None) or {}).get("children") else USUAL      # a child waits at home
    if i >= len(usual) or not (low or d.rng.random() > stays_in):
        return _vary(d, usual, job, i)
    start = life._hm(usual[i]["time"])
    if start >= _sleep(npc)[1] - 80:                       # they work late: straight home, as always
        return _vary(d, usual, job, i)
    tavern = {l.id for l in locations.values() if l.type == "tavern"}
    regular = any(e["location"] in tavern for e in usual[i:])
    return _vary(d, usual, job, i)[:-len(usual[i:])] + _evening(d, start, low, regular)


def _contest(people: dict, npcs: dict, day: int, locations: dict, shut: set, low) -> None:
    """Two to four people who are free after work race each other: put into their lists for today."""
    rng = random.Random(f"contest:{day}")
    a, b = CONTEST
    turn, on = divmod(day - 2, CONTEST_EVERY)
    if day <= 1 or on != int(_draw("contest", turn) * CONTEST_EVERY):
        return
    dry = life.weather.weather_at(day, a)["outdoor_ok"]
    spots = [(l.id, act) for kind, act in CONTESTS for l in sorted(locations.values(), key=lambda l: l.id)
             if l.type == kind and l.visible and l.id not in shut and life.is_open(l, life._hhmm(b)) and (dry or kind != "pool")]
    if not spots:
        return
    # (not one in the other part of town, where hardly anybody would come)
    spots = [s for s in spots if sum(_reach(n, locations[s[0]], locations) <= FAR for n in npcs.values()) >= 4] or spots[:1]
    place, act = spots[turn % len(spots)]

    def free(i: str) -> bool:
        n = people[i]
        if _reach(npcs[i], locations[place], locations) > FAR:
            return False
        if family.child(n) or n.home not in locations or any(e.get("fixed") for e in n.schedule) or _sleep(n)[1] < b + 60 or life.workplace(npcs[i]) == place:
            return False
        during = [life._schedule_entry(n, life._hhmm(m)) for m in range(a, b, life.TICK)]
        if any("dinner with" in e["activity"] for e in during):
            return False                               # they eat with their child
        return all(e["location"] != life.workplace(npcs[i]) or e["location"] == n.home for e in during) and i not in low
    keen = [i for i in sorted(people) if free(i)]
    keen.sort(key=lambda i: -_draw("taste", i, locations[place].type) - rng.random())
    team = keen[:rng.choice((2, 2, 3, 4))]
    if len(team) < 2:
        return
    for i in team:
        n, others = people[i], [people[x].name for x in team if x != i]
        after = life._schedule_entry(n, life._hhmm(b))
        n.schedule = sorted([e for e in n.schedule if not life._hhmm(a) <= e["time"] <= life._hhmm(b)]
                            + [_entry(a, place, f"{act} with {others[0]}"), dict(after, time=life._hhmm(b))], key=lambda e: e["time"])


def _school_run(people: dict, day: int, locations: dict) -> None:
    """After school a parent comes for the child: they walk home, have a snack together, then the parent goes
    back to what they were doing and the child out to play. A small child is fetched every day, a bigger one
    most days when there are two parents (they take turns), now and then by a parent on their own."""
    if weekday(day) >= 5:
        return
    for i in sorted(people):
        kid = people[i]
        folks = [people[p] for p in family.parents(kid, people)] if family.child(kid) else []
        school = [k for k, e in enumerate(kid.schedule) if getattr(locations.get(e["location"]), "type", "") == "school"]
        if not folks or not school or school[-1] + 1 >= len(kid.schedule) or any(e.get("fixed") for n in (kid, *folks) for e in n.schedule):
            continue
        age = re.match(r"(\d+)-year-old", kid.appearance or "")
        often = 1 if age and int(age[1]) <= SMALL else .8 if len(folks) > 1 else .3
        if _draw("school run", day, i) >= often:
            continue
        who = folks[day % len(folks)]
        out = life._hm(kid.schedule[school[-1] + 1]["time"])
        back, come = out + SNACK, out - 2 * life.TICK
        place = kid.schedule[school[-1]]["location"]
        _put(who, come, back, [_entry(come, place, f"Picking {kid.name} up from school"), _entry(out, kid.home, f"Having a snack with {kid.name}")])
        _put(kid, out, back, [_entry(out, kid.home, f"Having a snack with {who.name}")])


def _put(n, a: int, back: int, entries: list[dict]) -> None:
    """These from a to back, then on with their day."""
    on = life._hhmm(back + 2 * life.TICK)                       # (what would have ended by now is left out)
    then = life._schedule_entry(n, on)
    n.schedule = sorted([e for e in n.schedule if not life._hhmm(a) <= e["time"] <= on]
                        + entries + [dict(then, time=life._hhmm(back))], key=lambda e: e["time"])


def _families(people: dict):
    for i in sorted(people):
        kid = people[i]
        folks = [people[p] for p in family.parents(kid, people)] if family.child(kid) else []
        if folks and not any(e.get("fixed") for n in (kid, *folks) for e in n.schedule):
            yield kid, folks


def _family_evening(people: dict, day: int) -> None:
    """Dinner at home together, whoever of the parents can; and somebody at home once the child is in bed."""
    for kid, folks in _families(people):
        sit = next((k for k, e in enumerate(kid.schedule) if "Having dinner" in e["activity"]), None)
        if sit is None:
            continue
        at = life._hm(kid.schedule[sit]["time"])
        come = {}                                   # who is there, and from when they can be
        for p in folks:
            job = life.workplace(p)
            busy = [life._hm(p.schedule[k + 1]["time"]) for k, e in enumerate(p.schedule[:-1])
                    if e["location"] == job and job != p.home and life._hm(e["time"]) >= 12 * 60 and not life._is_meal(e["activity"])]
            free = max([at] + [_step(m + life.TICK + 9) for m in busy])
            own = next((life._hm(e["time"]) for e in p.schedule if "Having dinner" in e["activity"] and e["location"] == kid.home), None)
            if own is not None and own <= at + 60:      # they eat at home anyway: at one table, then
                come[p.id] = max(free, own)
            elif free <= 19 * 60 and _draw("family dinner", day, p.id) < (.8 if len(folks) > 1 else .9):
                come[p.id] = free
        if come:
            at = max(come.values())
            out = [e for e in kid.schedule if e["time"] < life._hhmm(at) and "Having dinner" not in e["activity"]]
            kid.schedule = out + [_entry(at, kid.home, "Having dinner with " + " and ".join(people[i].name for i in come)),
                                  _entry(at + 50, kid.home, kid.schedule[-1]["activity"])]
            for i in come:
                p = people[i]
                _put(p, at, at + 50, [_entry(at, kid.home, f"Having dinner with {kid.name}")])
                was = life._schedule_entry(p, life._hhmm(at - 1))
                if at - 40 <= life._hm(was["time"]) < at and (was["location"] != life.workplace(p) or life._is_meal(was["activity"])):   # not worth going out for: straight home
                    p.schedule = [_entry(life._hm(e["time"]), kid.home, "Cooking dinner") if e is was else e for e in p.schedule]
                then = life._schedule_entry(p, life._hhmm(at + 50))
                if life._is_meal(then["activity"]):
                    then.update(location=kid.home, activity="Relaxing at home")
        # after 20:00
        a = 20 * 60
        out = [p for p in folks if any(life._schedule_entry(p, life._hhmm(m))["location"] != kid.home for m in range(a, 23 * 60, 30))]
        if len(out) == len(folks):
            p = folks[day % len(folks)]
            p.schedule = [e for e in p.schedule if e["time"] < life._hhmm(a)] + [_entry(a, kid.home, "Relaxing at home")]


def _playmates(people: dict, day: int) -> None:
    """The children often play together: one of them says where, the others come along."""
    play, kids = {act for _, act, _ in KID_PLAY}, [k for k, _ in _families(people)]
    if len(kids) < 2 or day <= 1:
        return
    lead = kids[day % len(kids)]
    for k in [x for x in kids if x is not lead and _draw("playmates", day, x.id) < .6]:
        for j, e in enumerate(lead.schedule[:-1]):
            a, b, act = life._hm(e["time"]), life._hm(lead.schedule[j + 1]["time"]), e["activity"].split(" with ")[0]
            during = [life._schedule_entry(k, life._hhmm(m)) for m in range(a, b, life.TICK)]
            if act in play and e["location"] != lead.home and b - a >= 30 and all(x["activity"] in play for x in during):
                e["activity"] = f"{act} with {k.name}"
                dine = next((x["time"] for x in k.schedule if "Having dinner" in x["activity"]), "24:00")
                if life._hm(dine) - b <= 2 * life.TICK:                      # until it is time to go home
                    k.schedule = sorted([x for x in k.schedule if not life._hhmm(a) <= x["time"] < dine]
                                        + [_entry(a, e["location"], f"{act} with {lead.name}")], key=lambda x: x["time"])
                else:
                    _put(k, a, b, [_entry(a, e["location"], f"{act} with {lead.name}")])


def today(npcs, day: int, locations: dict, low=()) -> dict:
    """{npc id: the person with today's list}. `low`: who is in low spirits today."""
    npcs = list(npcs)
    off = {n.id for n in npcs if day_off(n, day, locations) and not any(e.get("fixed") for e in n.schedule)}
    staff: dict[str, set] = {}
    for n in npcs:
        staff.setdefault(life.workplace(n) or "", set()).add(n.id)
    # the tavern stays open all week: with two or more behind the bar, each has an evening off in turn
    for place, who in staff.items():
        if day > 1 and len(who) > 1 and getattr(locations.get(place), "type", "") in NEVER_OFF:
            for k, i in enumerate(sorted(who)):
                n = next(x for x in npcs if x.id == i)
                if k < 4 and weekday(day) == (int(_draw("off", place) * 4) + k) % 4 and not any(e.get("fixed") for e in n.schedule):
                    off.add(i)
    # nobody there to serve, play or show anything: not a place to go to today (a park needs nobody)
    shut = {p for p, who in staff.items() if p in locations and who <= off
            and locations[p].type not in life.OPEN_AIR_TYPES} | unmanned(npcs, locations)
    out = {}
    for n in npcs:
        c = out[n.id] = copy(n)
        c.schedule = _todays(n, day, locations, n.id in off, shut, n.id in low)
    for c in out.values():
        c.sleep = _hours(c, day)
    _school_run(out, day, locations)
    _family_evening(out, day)
    _playmates(out, day)
    _contest(out, {n.id: n for n in npcs}, day, locations, shut, low)
    # "Reading with Carol", but Carol is somewhere else today
    names = {n.name: n.id for n in npcs}
    who = re.compile(r" with (%s)\b" % "|".join(map(re.escape, sorted(names, key=len, reverse=True)))) if names else None
    for c in out.values():
        fixed = []
        for e in c.schedule:
            m = who.search(e.get("activity", "")) if who and day > 1 else None
            if m:
                there = life._schedule_entry(out[names[m[1]]], life._hhmm(min(1430, life._hm(e["time"]) + 30)))
                if there.get("location") != e["location"]:
                    e = dict(e, activity=e["activity"].replace(m[0], ""))
            fixed.append(e)
        c.schedule = fixed
    return out
