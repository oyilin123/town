"""Birthdays, falling in love, getting married. Rules only: the model writes the words.

Birthdays: the town's year has YEAR days; everyone's birthday is a day of it (a hash of who they
are). Nobody gets older: a birthday is a day of cake and presents.

Love: {npc id: {"stage", "romance", "since"}} is kept with the player's save. `romance` (0-100)
grows by flirting, a little a day, and only with someone who likes you enough. stage:
    ""        something is in the air
    "dating"  they said yes when you asked them out (one partner at a time)
    "engaged" they said yes to the ring; the wedding is the next free day at the chapel
    "married" you were at your wedding: they move in with you
Only adults: anyone described as a child or a teenager never takes part in any of it.
No Flask in this file.
"""
from __future__ import annotations

import hashlib
import re

from . import family

YEAR = 28                         # game days
FLIRT_FROM = 15                   # they must like you this much before flirting is welcome
# Slow on purpose: seeing someone every day, it takes about two weeks to become a couple and well
# over a month from the first hello to the wedding.
DATE_FROM = (50, 40)              # (affinity, romance) to say yes to a date
MARRY_FROM = (75, 90, 14)         # (affinity, romance, days together) to say yes to the ring
FLIRTS_A_DAY = 2                  # more than this in a day brings nothing new
FLIRT_GAIN = 2                    # romance per flirt
ROMANCE_A_DAY = 4                 # flirts and presents together: no more than this in a day
ENGAGED_DAYS = 5                  # from the ring to the wedding, at least
WEDDING = ("14:00", "17:00")
WEDDING_AT = 14 * 60 + 30         # the vows: be there by the end
HOUSEHOLD = 12                    # coins a day your husband or wife brings home
TITLES = {"dating": "Your partner", "engaged": "Your fiancé(e)", "married": "Your spouse"}


def birthday(who: str) -> int:
    """Day of the year (1-28)."""
    return 1 + int(hashlib.sha1(f"birthday:{who}".encode()).hexdigest(), 16) % YEAR


def day_of_year(day: int) -> int:
    return (day - 1) % YEAR + 1


def is_birthday(who: str, day: int) -> bool:
    return birthday(who) == day_of_year(day)


def days_to(who: str, day: int) -> int:
    return (birthday(who) - day_of_year(day)) % YEAR


_CHILD = re.compile(r"\b(child|kid|toddler|baby|teen|teenager|teenage|teenaged|underage|minor|schoolgirl|schoolboy|"
                    r"little (girl|boy)|pupil|high.?school(er)?|middle.?school(er)?)\b"
                    r"|小孩|孩童|儿童|未成年|小学生|中学生|高中生|初中生|少年|少女|小女孩|小男孩|幼儿|婴儿", re.I)
_AGE = re.compile(r"\b(\d{1,3})[- ]?(?:years?[- ]?old|yo\b|year[- ]old)|\baged? (\d{1,3})\b|(\d{1,3})\s*岁", re.I)


_ONCE = re.compile(r"\b(as a|when (she|he|they) (was|were) a|since (she|he|they) (was|were) a|was a|were a) (little |small |young )?"
                   r"(child|kid|baby|teen(ager)?|little girl|little boy|schoolgirl|schoolboy)\b", re.I)


def adult(npc, note: str = "") -> bool:
    """Everything known about them says they are grown up (job, character, looks, and what the player wrote)."""
    if family.child(npc):
        return False
    about = " . ".join([npc.occupation, npc.personality, npc.appearance, note or ""])
    about = _ONCE.sub(" ", about)                 # "as a child she..." is about long ago
    if any(int(next(x for x in m.groups() if x)) < 18 for m in _AGE.finditer(npc.appearance + " . " + npc.personality + " . "
                                                                              + npc.occupation + " . " + (note or ""))):
        return False
    return not _CHILD.search(about)


def partner(love: dict, npcs=None) -> str | None:
    """Who the player is with (dating, engaged or married), if they are still alive."""
    return next((k for k, v in love.items() if v.get("stage") and (npcs is None or k in npcs)), None)


def stage(love: dict, npc_id: str) -> str:
    return love.get(npc_id, {}).get("stage", "")


def romance(love: dict, npc_id: str) -> int:
    return int(love.get(npc_id, {}).get("romance", 0))


def tie(love: dict, npc_id: str, affinity: int) -> str:
    """What you are to each other, in a word or two."""
    s = stage(love, npc_id)
    if s:
        return {"dating": "Dating", "engaged": "Engaged", "married": "Married"}[s]
    if romance(love, npc_id) >= 20 and affinity >= 15:
        return "Sweethearts"
    return next(w for v, w in ((60, "Close friend"), (30, "Friend"), (8, "Acquaintance"), (-10, "Barely know each other"),
                               (-40, "Doesn't like you"), (-101, "Can't stand you")) if affinity >= v)


def welcome(world, npc_id: str) -> tuple[bool, str]:
    """Would a flirt be welcome right now?"""
    npc = world.npcs[npc_id]
    if not adult(npc, world.notes.get(npc_id, "")):
        return False, "never"
    if family.spouse(npc, world.npcs):
        return False, f"married to {world.npcs[family.spouse(npc, world.npcs)].name}"
    with_you = stage(world.love, npc_id)
    if with_you:
        return (True, "") if npc.mood >= -20 else (False, "in a bad mood")
    aff = world.affinity.get(npc_id, 0)
    need = FLIRT_FROM + {"shy": 5, "grumpy": 10, "cheerful": -5, "dramatic": -5}.get(world.temper(npc_id), 0)
    if aff < need:
        return False, "barely knows you"
    if npc.mood < 0:
        return False, "in a bad mood"
    if world.player_needs.get("hygiene", 100) < 20:
        return False, "you need a wash"
    return True, ""


def says_yes(world, npc_id: str, what: str) -> tuple[bool, str]:
    """Would they say yes to "date" or "marry"? (what decides it, for the log and the model)"""
    npc, aff, rom = world.npcs[npc_id], world.affinity.get(npc_id, 0), romance(world.love, npc_id)
    if not adult(npc, world.notes.get(npc_id, "")):
        return False, "never"
    if family.spouse(npc, world.npcs):
        return False, f"they are married to {world.npcs[family.spouse(npc, world.npcs)].name}"
    theirs = next((c[1] if c[0] == npc_id else c[0] for c in getattr(world, "couples", []) if npc_id in c[:2]), None)
    if theirs in world.npcs:
        return False, f"they are with {world.npcs[theirs].name}"
    other = partner(world.love, world.npcs)
    if other and other != npc_id:
        return False, f"you are with {world.npcs[other].name}"
    here = stage(world.love, npc_id)
    if what == "date":
        if here:
            return False, "you are already together"
        ok = aff >= DATE_FROM[0] and rom >= DATE_FROM[1] and npc.mood >= 0
        return ok, "" if ok else "it is too soon: you need to get to know each other better"
    if here in ("engaged", "married"):
        return False, f"you are already {here}"
    if here != "dating":
        return False, "you are not even dating"
    if world.bag is not None and not world.bag.get("ring"):
        return False, "you have no ring"
    days = world.day - world.love[npc_id].get("since", world.day)
    ok = aff >= MARRY_FROM[0] and rom >= MARRY_FROM[1] and days >= MARRY_FROM[2] and npc.mood >= 0
    return ok, "" if ok else f"it is too soon: you have been together for {days} day{'' if days == 1 else 's'}"


def moved_in(npc, home: str, workplace: str | None):
    """A copy of the spouse living at `home`: what they did at their old place off work, they do at yours."""
    import copy
    n, old = copy.copy(npc), npc.home
    n.home = home
    if n.current_location == old:
        n.current_location = home
    live_in = old == workplace                     # rooms over the shop: they still work there by day
    off = ("sleep", "rest", "relax", "home", "nap", "read", "quiet", "bed", "wak", "winding down", "dinner", "breakfast")
    n.schedule = [dict(e, location=home) if e["location"] == old and
                  (not live_in or any(w in e.get("activity", "").lower() for w in off)) else dict(e) for e in npc.schedule]
    bed = (n.sleep or {"from": "22:00"})["from"]   # and at bedtime they are at yours
    # the last thing on their list before bed decides where they sleep
    order = sorted(n.schedule, key=lambda e: e["time"])
    if order:
        before = [e for e in order if e["time"] <= bed] or order
        if before[-1]["location"] != home:
            h, m = map(int, bed.split(":"))
            t = (h * 60 + m - 30) % 1440
            order = sorted([e for e in order if e["time"] != f"{t // 60:02d}:{t % 60:02d}"]
                           + [{"time": f"{t // 60:02d}:{t % 60:02d}", "location": home, "activity": "Relaxing at home"}],
                           key=lambda e: e["time"])
            # nothing later that night takes them back
            order = [e for e in order if not (bed <= e["time"] and e["location"] == old)] if bed > "12:00" else order
    n.schedule = order
    return n
