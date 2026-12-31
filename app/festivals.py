"""Town festivals: every few days the town comes together.

Every 7 to 10 days (the first on game day 3, counting from 1; each gap drawn by a hash, so the
calendar is the same on every reload) one festival takes place, in turn from FESTIVALS. During its hours most townspeople leave what they are doing and go: the cheerful and
the dramatic nearly always, the grumpy and the shy only sometimes (who goes is decided by a hash,
so it is the same on every reload). Nobody who is asleep or sick goes. The people there count
as being at the venue (game.World.npc_location), and the venue is never "full" for the player.
The model hears about today's festival, or the next one, so people talk about it.
Taking part is up to the player: nothing happens if they stay home.
"""
from __future__ import annotations

import hashlib

GAP = (7, 10)            # days from one festival to the next: a draw in this range each time
FIRST = 3                # the first festival is on day 3

FESTIVALS = (
    {"id": "market", "name": "Market Day", "icon": "🧺", "venue": ("square",), "from": "10:00", "to": "16:00",
     "about": "stalls on the square, everyone buys and sells a little, haggling and snacks"},
    {"id": "lantern", "name": "Lantern Night", "icon": "🏮", "venue": ("square", "park"), "from": "18:00", "to": "22:00",
     "about": "paper lanterns are lit at dusk, people make wishes and walk together"},
    {"id": "harvest", "name": "Harvest Fair", "icon": "🎃", "venue": ("festival_ground", "square"), "from": "11:00", "to": "18:00",
     "about": "the farm's harvest, pie contest, games and a big shared meal"},
    {"id": "music", "name": "Music Night", "icon": "🎶", "venue": ("music_hall", "square"), "from": "19:00", "to": "22:00",
     "about": "a concert and dancing, everyone sings along"},
)
GOES = {"cheerful": 0.95, "dramatic": 0.9, "calm": 0.7, "lazy": 0.6, "shy": 0.45, "grumpy": 0.4}


def _hm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def _gap(k: int) -> int:
    """Days between festival k and festival k + 1."""
    h = int(hashlib.sha1(f"festival-gap:{k}".encode()).hexdigest(), 16)
    return GAP[0] + h % (GAP[1] - GAP[0] + 1)


def number(day: int) -> int | None:
    """Which festival (0, 1, 2, ...) falls on `day`, or None."""
    d, k = FIRST, 0
    while d < day:
        d, k = d + _gap(k), k + 1
    return k if d == day else None


def on_day(day: int, locations: dict) -> dict | None:
    """The festival on game day `day` (1 = the first day), with its venue, or None."""
    k = number(day)
    if k is None:
        return None
    f = dict(FESTIVALS[k % len(FESTIVALS)])
    venue = next((v for v in f["venue"] if v in locations and getattr(locations[v], "visible", True)
                  and not getattr(locations[v], "ruined", False)), None)
    if not venue:
        return None
    f["venue"], f["day"] = venue, day
    return f


BY_ID = {f["id"]: f for f in FESTIVALS}
HELD_FOR = 6 * 60            # a festival held now (god mode) goes on for this long


def held(fid: str, day: int, minute: int, locations: dict, venue: str | None = None) -> dict | None:
    """A festival the player holds right now in god mode ("现在办丰收节"): from this minute (to
    the ten), for HELD_FOR, at the venue they name or its usual one. Kept in their world as
    {"id", "day", "from", "venue"}; None if it has nowhere to be."""
    f = BY_ID.get(fid)
    if not f:
        return None
    ok = lambda v: v in locations and getattr(locations[v], "visible", True) and not getattr(locations[v], "ruined", False)
    place = venue if venue and ok(venue) else next((v for v in f["venue"] if ok(v)), None)
    if not place:
        return None
    start = minute // 10 * 10
    end = min(start + HELD_FOR, 23 * 60 + 50)
    return dict(f, venue=place, day=day, held=True,
                **{"from": f"{start // 60:02d}:{start % 60:02d}", "to": f"{end // 60:02d}:{end % 60:02d}"})


def next_one(day: int, locations: dict, horizon: int = GAP[1] + 1, minute: int = 0,
             now: dict | None = None) -> dict | None:
    """Today's festival (unless it is already over at `minute`), or the next one within
    `horizon` days, with "in_days". now: one held in god mode ({"id", "day", "from", "venue"}),
    which comes first on its day while it lasts."""
    if now and now.get("day") == day:
        f = held(now.get("id", ""), day, _hm(now.get("from", "00:00")), locations, now.get("venue"))
        if f and minute < _hm(f["to"]):
            return dict(f, in_days=0)
    for d in range(day, day + horizon + 1):
        f = on_day(d, locations)
        if f and not (d == day and minute >= _hm(f["to"])):
            return dict(f, in_days=d - day)
    return None


# ---------------------------------------------------------------- funerals
# When someone dies, the next day is theirs: the whole town (everyone awake and well) leaves what
# they are doing and goes to the cemetery (or the chapel, if there is none) to say goodbye: they
# stand together, bow their heads, and one by one say a few words about them (api.py /api/funeral).
FUNERAL_FROM, FUNERAL_TO = "09:00", "17:00"


def funeral(f: dict, day: int, locations: dict) -> dict | None:
    """The day of someone's funeral as a town event, like a festival. f: {"id", "name", "day0"}
    from the world (the game day, from 0, it is held on). day: today, from 1."""
    venue = next((i for i, l in locations.items() if l.type == "cemetery" and not getattr(l, "ruined", False)), None) \
        or next((v for v in ("chapel", "square") if v in locations), None)
    if not venue:
        return None
    return {"id": "funeral", "name": f"{f['name']}'s funeral", "icon": "🕯️", "venue": venue, "day": f["day0"] + 1,
            "from": FUNERAL_FROM, "to": FUNERAL_TO, "dead": f["id"], "dead_name": f["name"],
            "in_days": f["day0"] + 1 - day,
            "about": f"the whole town says goodbye to {f['name']}, who has died: people stand together, "
                     f"bow their heads, share memories of {f['name']} and mourn"}


def wedding(w: dict, day: int, locations: dict) -> dict | None:
    """The player's own wedding as a town event. w: {"npc", "name", "day" (from 1)}."""
    venue = next((i for i, l in locations.items() if l.type == "chapel"), None) or next((v for v in ("square",) if v in locations), None)
    if not venue:
        return None
    from .love import WEDDING
    return {"id": "wedding", "name": f"Your wedding with {w['name']}", "icon": "💒", "venue": venue, "day": w["day"],
            "from": WEDDING[0], "to": WEDDING[1], "partner": w["npc"], "in_days": w["day"] - day,
            "about": f"the player and {w['name']} get married; the whole town comes, throws flowers and wishes them well"}


def is_on(f: dict | None, minute: int) -> bool:
    return bool(f) and f.get("in_days", 0) == 0 and _hm(f["from"]) <= minute < _hm(f["to"])


def mourning(f: dict | None, hhmm: str) -> bool:
    """Is a funeral going on right now?"""
    return bool(f) and f["id"] == "funeral" and is_on(f, _hm(hhmm))


def goes(f: dict, npc_id: str, temper_kind: str, minute: int) -> bool:
    """Is this person at the festival at this minute? They come and go a little at their own
    times (up to an hour late, leaving up to 40 minutes early)."""
    h = hashlib.sha256(f"{f['id']}:{f['day']}:{npc_id}".encode()).digest()
    if f["id"] == "wedding":            # nobody misses a wedding, the bride or groom least of all
        return _hm(f["from"]) + (0 if npc_id == f.get("partner") else h[1] % 25) <= minute < _hm(f["to"])
    if f["id"] == "funeral":            # a funeral: everyone comes, and stays to the end
        return _hm(f["from"]) + h[1] % 30 <= minute < _hm(f["to"])
    if h[0] / 255 >= GOES.get(temper_kind, 0.6):
        return False
    start, end = _hm(f["from"]) + h[1] % 60, _hm(f["to"]) - h[2] % 40
    return start <= minute < end


def over_today(day: int, locations: dict, hhmm: str) -> dict | None:
    """Today's festival when it has already ended."""
    f = on_day(day, locations)
    return f if f and _hm(hhmm) >= _hm(f["to"]) else None


def line(f: dict | None, now: str | None = None) -> str:
    """One line for the model about the festival. now: "HH:MM", to say whether it is on."""
    if not f:
        return ""
    when = "TODAY" if f["in_days"] == 0 else "tomorrow" if f["in_days"] == 1 else f"in {f['in_days']} days"
    if f["in_days"] == 0 and now:
        when += ", put off until the rain stops" if f.get("rained_off") else \
            ", ON RIGHT NOW" if is_on(f, _hm(now)) else ", NOT STARTED YET"
    if f["id"] == "funeral":
        return (f"{f['dead_name']} has died. The funeral is {when}, {f['from']}-{f['to']} at {f['venue']}. "
                f"Everyone is sad, today and until it is over: they speak low, briefly and with respect. No jokes, no laughing, no cheerful "
                "hello, no exclamation marks, no small talk about fun, food or work. They say only what they really remember of "
                f"{f['dead_name']}; whoever hardly knew {f['dead_name']} says that, and makes nothing up.")
    if f["id"] == "wedding":
        return f"{f['name']} is {when}, {f['from']}-{f['to']} at {f['venue']}: {f['about']}. Everyone is happy for them."
    return (f"Festival: {f['name']} {when}, {f['from']}-{f['to']} at {f['venue']} ({f['about']}). "
            "Before it, people look forward to it; at the festival they are in a festive mood.")
