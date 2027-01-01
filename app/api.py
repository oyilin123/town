"""JSON API used by the village page. The contract is docs/api.md.

Who is the player?
    logged in  -> session["username"], state saved in the repository (Firestore)
    guest      -> session["guest_id"], state kept only in the signed session cookie;
                  a guest may send GUEST_MESSAGES messages, then must log in.
"""
from __future__ import annotations

import math
import re
import secrets
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import replace

from flask import Blueprint, current_app, g, jsonify, request, session

import random

from . import autopilot, bag as bags, brain, cards, family, festivals, game, god, godworld, life, love, memory, routine, social, stories, temper, together, townmap, voices, weather
from .models import NPC, Relationship

bp = Blueprint("api", __name__, url_prefix="/api")

MAX_TEXT = 500
MAX_NEARBY = 8                 # people the browser may say are next to you on the street
MAX_GUEST_LOGS = 12


def repo():
    return current_app.extensions["repo"]


def err(code: str, message: str, status: int):
    return jsonify(error={"code": code, "message": message}), status


# ---------------------------------------------------------------- player helpers
# ---- one request at a time per player, except while the AI is thinking
# A request reads the player's save, changes it and writes it back, so two of them must not overlap.
# But an answer from the AI takes seconds, and the player walks about meanwhile: `with thinking():`
# lets their other requests through, and afterwards the save is read again, as it is by then.
def _take_turn(fresh: bool = False) -> None:
    locks = current_app.extensions.setdefault("player_turns", {})
    lock = locks.setdefault(g.user.username, threading.Lock())
    waited = not lock.acquire(blocking=False)
    if waited and not lock.acquire(timeout=20):
        return                                       # never stuck for good
    g.turn = lock
    if waited or fresh:                              # someone else may have changed the save
        g.user = repo().get_user(g.user.username) or g.user


def _end_turn(resp=None):
    lock = g.pop("turn", None)
    if lock:
        lock.release()
    return resp


@bp.before_request
def one_at_a_time():
    if g.user:
        _take_turn()


bp.after_request(_end_turn)
bp.teardown_request(_end_turn)


@contextmanager
def thinking():
    """Around a call to the AI. What was read from the save before it is old news after it."""
    held = g.user is not None and "turn" in g
    if held:
        repo().save_user(g.user)
        _end_turn()
    try:
        yield
    finally:
        if held:
            _take_turn(fresh=True)
            for k in ("town", "clock", "settled"):
                g.pop(k, None)
            settle_busy()


def player_id() -> str:
    if g.user:
        return f"player:{g.user.username}"
    if "guest_id" not in session:
        session["guest_id"] = secrets.token_hex(4)
        session["guest_left"] = current_app.config["GUEST_MESSAGES"]
    return f"guest:{session['guest_id']}"


def player_location() -> str:
    if g.user:
        return g.user.current_location
    return session.get("guest_loc", "player_home")


def player_affinity() -> dict[str, int]:
    if g.user:
        me = player_id()
        return {r.from_id: r.affinity for r in repo().list_relationships() if r.to_id == me}
    return dict(session.get("guest_aff", {}))


# ---- getting close takes time: how much someone can warm to you in one game day
DAILY_BOND = 5          # affinity points a day per person, whatever you do (chat, gifts, hugs)


def slow_bond(npc_id: str, delta: int, now: int, cap: int = DAILY_BOND) -> int:
    """The part of a warm-up that counts today (falling out has no limit). Above 50 it comes at
    half the pace: a close friendship is weeks of play, not an afternoon of chatting."""
    if delta <= 0:
        return delta
    day = now // game.GAME_DAY_MINUTES
    raw = (g.user.world or {}).get("bond_today") if g.user else session.get("guest_bond")
    raw = raw if raw and raw.get("day") == day else {"day": day, "gain": {}}
    had = raw["gain"].get(npc_id, 0)
    total = min(max(cap, had), had + delta)
    # half of the day's total, not of each step: half of a single point would always be nothing
    got = (total + 1) // 2 - (had + 1) // 2 if player_affinity().get(npc_id, 0) >= 50 else total - had
    raw = {"day": day, "gain": dict(raw["gain"], **{npc_id: total})}
    if g.user:
        g.user.world = dict(g.user.world or {}, bond_today=raw)   # saved with the user below
    else:
        session["guest_bond"] = raw
    return got


# ---- this player's own town: the starting town plus what they changed in it (god mode, show / hide)
def my_world() -> dict:
    return godworld.norm(g.user.world if g.user else None)


def town() -> godworld.View:
    if "town" not in g:
        r = repo()
        g.town = godworld.view(my_world(), r.list_locations(), r.list_npcs(), r.get_map_settings(),
                               friends=lambda: _friends(r))
    return g.town


def _friends(r) -> dict[str, list[str]]:
    """Who each townsperson likes best, best first (only asked when someone has lost their home):
    the town's own ties, with this player's town's bonds on top."""
    score: dict[str, dict[str, float]] = {}
    for rel in r.list_relationships():
        if not rel.to_id.startswith("player:"):
            score.setdefault(rel.from_id, {})[rel.to_id] = rel.affinity
    for k, v in (social_state().get("bonds") or {}).items():
        a, _, b = k.partition("|")
        for x, y in ((a, b), (b, a)):
            score.setdefault(x, {})[y] = score.get(x, {}).get(y, 0) + v
    return {a: [b for b, s in sorted(m.items(), key=lambda kv: -kv[1]) if s > 0] for a, m in score.items()}


def map_version() -> int:
    """Changes to the starting town and to this player's own town both make the page reload the map."""
    return repo().get_versions()["map_version"] + 100000 * my_world()["rev"]


def _stored_clock() -> dict | None:
    return g.user.clock if g.user else session.get("guest_clock")


def _store_clock(c: dict, write: bool) -> None:
    if g.user:
        g.user.clock = c
        if write:
            repo().save_user(g.user)
    else:
        session["guest_clock"] = c


def player_clock() -> dict:
    """This player's own clock, touched once per request (see game.touch_clock).
    A logged-in player's save is written when the clock re-anchors, and at most every 30 s
    otherwise, so polling the page does not write to the cloud every few seconds."""
    if "clock" not in g:
        now = time.time()
        old = _stored_clock()
        c = game.touch_clock(old, now) if old else game.new_clock(now, current_app.config["GAME_SPEED"])
        stale = not old or c["real"] != old["real"] or now - old.get("seen", 0) > 30
        _store_clock(c, write=stale)
        g.clock = c
    return g.clock


def game_clock() -> int:
    """Absolute game minute in this player's world (day = // 1440).
    FIXED_GAME_TIME freezes it for tests."""
    fixed = current_app.config.get("FIXED_GAME_TIME")
    if fixed:
        h, m = map(int, fixed.split(":"))
        return h * 60 + m
    return int(game.clock_now(player_clock(), time.time()))


def game_speed() -> float:
    return 0 if current_app.config.get("FIXED_GAME_TIME") else player_clock()["speed"]


def clock_view() -> dict:
    clock = game_clock()
    return dict(game_time=game.fmt_hhmm(clock % game.GAME_DAY_MINUTES),
                game_day=clock // game.GAME_DAY_MINUTES, game_speed=game_speed(),
                speeds=list(game.SPEEDS))


def player_moods() -> dict[str, int]:
    """NPC moods in this player's world (other players' talks never reach it)."""
    return dict(g.user.moods) if g.user else dict(session.get("guest_moods", {}))


def game_time() -> str:
    return game.fmt_hhmm(game_clock() % game.GAME_DAY_MINUTES)


def player_notes() -> dict[str, str]:
    """Backgrounds this player wrote for characters (their own save, nobody else sees them)."""
    return dict(g.user.notes) if g.user else dict(session.get("guest_notes", {}))


def add_player_note(npc_id: str, text: str) -> str:
    notes = player_notes()
    notes[npc_id] = (notes.get(npc_id, "") + " " + text).strip()[-1000:]
    if g.user:
        g.user.notes = notes
    else:
        session["guest_notes"] = notes
    return notes[npc_id]


def stored_needs() -> tuple[dict, int]:
    """The player's last saved needs and the game minute they were saved.
    A new save has none yet: fresh needs at the start of day 1, so they drift from the first minute
    (before, they stayed fresh until the player first did something)."""
    if g.user:
        stored, since = g.user.needs, g.user.needs_t
    else:
        stored, since = session.get("guest_needs"), session.get("guest_needs_t", 0)
    if not stored:
        return life.fresh_needs(), game.START_MINUTE
    return stored, since


def player_needs() -> dict:
    """The player's needs right now: last saved value, decayed by the game time since."""
    return needs_at(game_clock())


def needs_at(minute: int) -> dict:
    """The player's needs at a game minute since they were last saved. While they are busy, what they
    are doing works bit by bit: the energy bar fills as you sleep."""
    stored, since = stored_needs()
    b = player_busy()
    if not b:
        return life.decay_player(stored, minute - since)
    # (a decision of their own can lie a few minutes back: see settle_auto)
    frac = max(0.0, min(1.0, (minute - b["start"]) / max(1, b["until"] - b["start"])))
    return life.busy_needs(stored, minute - since, game.busy_fn(b), frac if frac < 1 else 0.9999)


def save_player_needs(needs: dict) -> None:
    """Remember needs with the current game time (caller saves the user)."""
    now = game_clock()
    if g.user:
        g.user.needs, g.user.needs_t = dict(needs), now
    else:
        session["guest_needs"], session["guest_needs_t"] = dict(needs), now


def needs_view(needs: dict) -> dict:
    return dict(life.rounded(needs), icons=life.status_icons(needs))


# ---- doing things takes time: while busy you cannot start anything else
def player_busy() -> dict:
    return dict((g.user.busy if g.user else session.get("guest_busy")) or {})


def _set_busy(b: dict) -> None:
    if g.user:
        g.user.busy = b
    else:
        session["guest_busy"] = b


def start_busy(b: dict) -> None:
    """Begin a building function now; the needs as they are now are the starting point."""
    now = game_clock()
    save_player_needs(player_needs())
    _set_busy({**({"with": b["with"]} if b.get("with") else {}), "fn": b["fn"], "loc": b["loc"], "start": now, "until": now + b["minutes"],
               **{k: b[k] for k in ("effects", "item") if b.get(k)}})


def settle_busy() -> None:
    """If what the player was doing is over, its effects land now (once per request)."""
    if g.get("settled"):
        return
    g.settled = True
    while True:
        b = player_busy()
        if b and game_clock() >= b["until"]:
            _finish_busy(b)
        elif b or not _pass_out():
            return


def _pass_out() -> bool:
    """Out of energy: the player drops where they stand and sleeps there for a few hours (badly).
    True if that happened by now."""
    stored, since = stored_needs()
    at = since + math.ceil(stored["energy"] / -life.RATE["energy"])
    if game_clock() < at:
        return False
    needs = life.decay_player(stored, at - since)
    if needs["health"] <= 0:
        return False
    fn = life.FUNCTIONS["pass_out"]
    _set_busy({"fn": "pass_out", "loc": player_location(), "start": at, "until": at + fn["minutes"]})
    entry = {"id": game.new_id("l"), "ts": game.now_iso(), "game_time": game.fmt_hhmm(at % game.GAME_DAY_MINUTES),
             "message_id": None, "type": "action", "actor_id": player_id(),
             "text": "You are completely exhausted: you pass out on the spot."}
    if g.user:
        g.user.needs, g.user.needs_t = needs, at
        repo().save_user(g.user)
        repo().add_logs(g.user.username, [entry])
    else:
        session["guest_needs"], session["guest_needs_t"] = needs, at
        session["guest_logs"] = (session.get("guest_logs", []) + [entry])[-MAX_GUEST_LOGS:]
    return True


# ---- the character looks after themselves while the player does nothing (app/autopilot.py)
def auto_on() -> bool:
    return bool(kept("auto", True))


def settle_auto(idle: int) -> None:
    """The page says how many game minutes ago the player last touched anything. From IDLE_AFTER on,
    the character does what presses most, one thing after another, up to now. Worked out when the
    page asks, from the needs and the hour alone, so nothing runs in the background."""
    if not auto_on():
        return settle_busy()
    now = game_clock()
    first = now - max(0, min(idle, 3 * game.GAME_DAY_MINUTES)) + autopilot.IDLE_AFTER
    locations = town().locations
    for _ in range(40):
        b = player_busy()
        if b:
            if now < b["until"]:
                break
            _finish_busy(b)
            continue
        stored, since = stored_needs()
        t, todo = max(first, since), None
        while t <= now:
            needs = life.decay_player(stored, t - since)
            if needs["health"] <= 0 or needs["energy"] <= 0:
                break
            out = kept("outings", {})                    # {"day", "n", "at"}: how often they went out by themselves
            rest = t - out.get("at", -10 ** 9) < autopilot.OUTING_GAP or (
                out.get("day") == t // game.GAME_DAY_MINUTES and out["n"] >= autopilot.OUTINGS_A_DAY)
            closed = routine.resting(town().npcs.values(), t // game.GAME_DAY_MINUTES, locations)
            todo = autopilot.choose(needs, game.fmt_hhmm(t % game.GAME_DAY_MINUTES), my_bag(), my_money(),
                                    {k: l for k, l in locations.items() if k not in closed or k == player_location()},
                                    player_location(), "player_home",
                                    wet=not weather.weather_at(t // game.GAME_DAY_MINUTES, t % game.GAME_DAY_MINUTES)["outdoor_ok"], rest=rest)
            if todo:
                break
            t += life.TICK
        if not todo:
            break
        _begin_auto(todo, needs, t, locations)
    settle_busy()


def _begin_auto(todo: dict, needs: dict, at: int, locations: dict) -> None:
    fn = dict(life.FUNCTIONS[todo["fn"]], id=todo["fn"])
    b = {"fn": todo["fn"], "loc": todo["loc"], "start": at, "until": at + fn["minutes"], "auto": True, "why": todo["why"]}
    if fn["kind"] == "sleep":
        minutes, b["effects"] = life.sleep_plan(needs["energy"])
        b["until"] = at + minutes
    if todo.get("item"):
        b["item"] = todo["item"]
        keep("bag", bags.change(my_bag(), {todo["item"]: -1})[0])
    elif life.price(fn):
        keep("money", my_money() - min(my_money(), life.price(fn)))
    if g.user:
        g.user.needs, g.user.needs_t, g.user.busy, g.user.current_location = needs, at, b, todo["loc"]
        repo().save_user(g.user)
    else:
        session["guest_needs"], session["guest_needs_t"], session["guest_busy"] = needs, at, b
        session["guest_loc"] = todo["loc"]
    if todo.get("outing"):
        day, out = at // game.GAME_DAY_MINUTES, kept("outings", {})
        keep("outings", {"day": day, "n": (out["n"] if out.get("day") == day else 0) + 1, "at": b["until"]})


def take_over() -> None:
    """The player does something themselves: whatever the character was doing on their own stops."""
    b = player_busy()
    if b and b.get("auto"):
        _stop_busy(b)


def _stop_busy(b: dict) -> dict:
    """Stop before it is done: you keep the part you did (and are paid for it)."""
    if b.get("with"):                    # they stay behind, no hard feelings
        save_company({"npc_id": b["with"], "kind": "stop"})
    needs, fn = player_needs(), game.busy_fn(b)
    done = max(0.0, min(1.0, (game_clock() - b["start"]) / max(1, b["until"] - b["start"])))
    _set_busy({})
    save_player_needs(needs)
    pay = int(life.wage(fn) * done)
    if pay:
        keep("money", my_money() + pay)
    text = "You got up early." if fn["kind"] == "sleep" else f"You stopped early: {fn['label'].lower()}."
    entry = {"id": game.new_id("l"), "ts": game.now_iso(), "game_time": game_time(), "message_id": None,
             "type": "action", "actor_id": player_id(), "text": text + (f" You earned {pay} coins." if pay else "")}
    if g.user:
        repo().save_user(g.user)
        repo().add_logs(g.user.username, [entry])
    else:
        session["guest_logs"] = (session.get("guest_logs", []) + [entry])[-MAX_GUEST_LOGS:]
    return entry


def tell(text: str, at: int | None = None, toast: bool = True, kind: str = "action") -> None:
    """Something happened by itself: into the log, and into the next /api/people for the page to show."""
    at = game_clock() if at is None else at
    entry = {"id": game.new_id("l"), "ts": game.now_iso(), "game_time": game.fmt_hhmm(at % game.GAME_DAY_MINUTES),
             "message_id": None, "type": kind, "actor_id": player_id(), "text": text}
    if g.user:
        repo().add_logs(g.user.username, [entry])
    else:
        session["guest_logs"] = (session.get("guest_logs", []) + [entry])[-MAX_GUEST_LOGS:]
    keep("news", (kept("news", []) + [dict(entry, toast=toast)])[-8:])


# ---- the purse and the backpack (app/bag.py)
def my_money() -> int:
    return int(kept("money", bags.START_MONEY))


def my_bag() -> dict:
    return dict(kept("bag", bags.START_BAG))


def _finish_busy(b: dict) -> None:
    stored, since = stored_needs()
    fn = game.busy_fn(b)
    if life.wage(fn):
        keep("money", my_money() + life.wage(fn))
    if fn.get("gives"):
        keep("bag", bags.change(my_bag(), {fn["gives"]: 1})[0])
    after, line = game.finish_use(stored, since, b, {l.id: l for l in town().map_locations})
    mate = town().npcs.get(b.get("with") or "")
    if mate:
        line = line.replace(" (", f" with {mate.name} (", 1)
    if b.get("auto"):                    # one line in the log for each thing, when it is done
        line = "On your own: y" + line[1:] if line.startswith("You ") else line
    entry = {"id": game.new_id("l"), "ts": game.now_iso(), "game_time": game.fmt_hhmm(b["until"] % game.GAME_DAY_MINUTES),
             "message_id": None, "type": "action", "actor_id": player_id(), "text": line}
    if g.user:
        g.user.needs, g.user.needs_t, g.user.busy = after, b["until"], {}
        repo().save_user(g.user)
        repo().add_logs(g.user.username, [entry])
    else:
        session["guest_needs"], session["guest_needs_t"], session["guest_busy"] = after, b["until"], {}
        session["guest_logs"] = (session.get("guest_logs", []) + [entry])[-MAX_GUEST_LOGS:]
    if mate:
        done_together(mate, b)
    if b.get("auto"):                    # one thing may follow another before the page asks again
        keep("news", (kept("news", []) + [dict(entry, toast=False)])[-8:])


def busy_view() -> dict | None:
    settle_busy()
    b = player_busy()
    if not b:
        return None
    fn = game.busy_fn(b)
    return dict(function=b["fn"], icon=fn["icon"], label=fn["label"], location_id=b["loc"],
                **{"with": b.get("with")}, auto=bool(b.get("auto")), why=b.get("why", ""), item=b.get("item"),
                until=game.fmt_hhmm(b["until"] % game.GAME_DAY_MINUTES),
                minutes_left=max(0, b["until"] - game_clock()), minutes=b["until"] - b["start"])


# ---- death: health 0 = game over; only "start over" is left
def game_over() -> dict | None:
    settle_busy()
    cause = life.death_cause(player_needs())
    if cause is None:
        return None
    clock = death_clock()
    grave = (g.user.world or {}).get("my_grave") if g.user else None
    if grave:                                          # what the headstone says is what counts from then on
        h, m = map(int, grave["time"].split(":"))
        cause, clock = grave["cause"], grave["day"] * game.GAME_DAY_MINUTES + h * 60 + m
    return dict(cause=cause, day=clock // game.GAME_DAY_MINUTES,
                time=game.fmt_hhmm(clock % game.GAME_DAY_MINUTES),
                days_lived=max(1, (clock - game.START_MINUTE) // game.GAME_DAY_MINUTES + 1))


def death_clock() -> int:
    """The game minute health reached 0: the clock runs on after death, the date of death does not.
    Health only falls while nothing is saved, so the first dead minute is found by halving."""
    stored, since = stored_needs()
    now = game_clock()
    lo, hi = 0, max(0, now - since)
    while lo < hi:
        mid = (lo + hi) // 2
        if needs_at(since + mid)["health"] > 0:
            lo = mid + 1
        else:
            hi = mid
    return since + lo


def dead_error():
    d = game_over()
    return err("game_over", f"You died of {d['cause']}. Game over: start a new game.", 409)


def busy_error():
    b = busy_view()
    return err("busy", f"You are busy ({b['label'].lower()}) until {b['until']}. "
                       "Speed up time or wait until you are done.", 409)


# ---- who is with the player right now (following them, or came over): kept with their save
def _company_raw() -> dict:
    return dict((g.user.world or {}).get("company", {})) if g.user else dict(session.get("guest_company", {}))


def player_company() -> dict:
    """{npc id: {"kind", "place", "until"}} for the ones still with the player."""
    now = game_clock()
    return {k: v for k, v in _company_raw().items() if v.get("until", 0) > now}


def save_company(change: dict) -> None:
    c = player_company()
    if change["kind"] == "stop":
        c.pop(change["npc_id"], None)
    else:
        c[change["npc_id"]] = {"kind": change["kind"], "place": change.get("place"),
                               "until": game_clock() + change.get("minutes", 60),
                               **({"activity": change["activity"]} if change.get("activity") else {})}
    if g.user:
        w = dict(g.user.world or {})
        w["company"] = c                  # not a change to the town itself: the map version stays
        g.user.world = w
        repo().save_user(g.user)
    else:
        session["guest_company"] = c


# ---- small things kept with the save that do not change the town itself (the map version stays)
def kept(key: str, default=None):
    v = (g.user.world or {}).get(key) if g.user else session.get("guest_" + key)
    return v if v is not None else default


def keep(key: str, value) -> None:
    if g.user:
        g.user.world = dict(g.user.world or {}, **{key: value})
        repo().save_user(g.user)
    else:
        session["guest_" + key] = value


def today_with() -> dict:
    """What the player already did with whom today: {"day", "talks": {npc id: times}, "gifts": [npc ids]}."""
    day = game_clock() // game.GAME_DAY_MINUTES
    t = kept("today_with", {})
    return t if t.get("day") == day else {"day": day, "talks": {}, "gifts": []}


def count_today(action: dict) -> None:
    who, kind = action.get("target_id"), action["type"]
    if kind not in ("talk", "gift"):
        return
    t = today_with()
    if kind == "talk":
        t = dict(t, talks=dict(t["talks"], **{who: t["talks"].get(who, 0) + 1}))
    elif who not in t["gifts"]:
        t = dict(t, gifts=t["gifts"] + [who])
    keep("today_with", t)


# ---- what an action changes besides moods and places: coins, things, love
def settle_extras(outcome: game.Outcome, npcs: dict) -> None:
    if outcome.money:
        keep("money", max(0, my_money() + outcome.money))
    if outcome.items:
        new, left = bags.change(my_bag(), outcome.items)
        keep("bag", new)
        if left:
            outcome.narration += f" Your backpack is full: you have to leave the {bags.text(left)} behind."
    for key, who in (("gave", outcome.from_npc), ("wished", outcome.wish)):
        if who:
            t = today_with()
            keep("today_with", dict(t, **{key: sorted({*t.get(key, []), who})}))
    if outcome.love:
        change_love(outcome.love, npcs)


def my_love() -> dict:
    return dict(kept("love", {}))


def change_love(ch: dict, npcs: dict) -> None:
    """Between the player and one person: romance grows or cools, they become a couple, get engaged,
    part. A partner who is not the one you flirt with hears of it."""
    who, day = ch["npc_id"], game_clock() // game.GAME_DAY_MINUTES + 1
    all_, was = my_love(), my_love().get(who, {})
    e = dict({"stage": "", "romance": 0}, **was)
    up = ch.get("romance", 0)
    if up > 0 and "stage" not in ch:                   # falling in love takes its time: so much a day
        warm = e.get("warm", {})
        had = warm.get("n", 0) if warm.get("day") == day else 0
        up = min(up, max(0, love.ROMANCE_A_DAY - had))
        e["warm"] = {"day": day, "n": had + up}
    e["romance"] = max(0, min(100, e["romance"] + up))
    e["seen"] = day
    if ch.get("flirt"):
        f = e.get("flirts", {})
        e["flirts"] = {"day": day, "n": (f.get("n", 0) if f.get("day") == day else 0) + 1}
    if "stage" in ch:
        if ch["stage"]:                                # a new couple: whoever died is let go
            all_ = {k: dict(v, stage="") if v.get("stage") and k not in npcs else v for k, v in all_.items()}
        if not ch["stage"]:
            keep("wedding", {})
            if e["stage"] == "married" and g.user:
                _set_spouse(None)
        e["stage"], e["since"] = ch["stage"], day
    all_[who] = e
    keep("love", all_)
    if ch.get("stage") == "engaged" and who in npcs:
        d = day + love.ENGAGED_DAYS
        funerals = {f["day0"] + 1 for f in (g.user.world or {}).get("funerals", [])} if g.user else set()
        while festivals.number(d) is not None or d in funerals:
            d += 1
        keep("wedding", {"npc": who, "name": npcs[who].name, "day": d})
        venue = (festivals.wedding(kept("wedding"), day, town().locations) or {}).get("venue")
        place = game.place_name(town().locations[venue]) if venue else "the square"
        tell(f"💒 The wedding is on Day {d - 1}, {love.WEDDING[0]}-{love.WEDDING[1]}, at {place}. Be there!")
    mine = love.partner(all_, npcs)
    if ch.get("flirt") and ch.get("romance", 0) > 0 and mine and mine != who:
        hurt = dict(all_[mine], romance=max(0, all_[mine]["romance"] - 10))
        keep("love", dict(all_, **{mine: hurt}))
        change_affinity(mine, -8)
        remember(mine, {"kind": "heartbreak", "importance": 7, "npc": mine, "mood_delta": -4,
                        "text": f"I heard they were flirting with {npcs[who].name}. That hurts."})
        tell(f"💔 {npcs[mine].name} hears about you and {npcs[who].name}, and is hurt.")


def _set_spouse(npc_id: str | None) -> None:
    """They move in with you, or back out: that changes the town, so the map is loaded again."""
    w = my_world()
    if npc_id:
        w["spouse"] = npc_id
    else:
        w.pop("spouse", None)
    _save_world(w)


def wedding_day(world: game.World, day: int, minute: int) -> dict | None:
    """The player's wedding as today's (or the next) town event. Settles it too: at the vows whoever
    is there gets married; whoever never came has left somebody at the altar."""
    wd = kept("wedding", {})
    if not wd:
        return None
    if wd["npc"] not in world.npcs:                       # they did not live to see it
        keep("wedding", {})
        return None
    ev = festivals.wedding(wd, day, world.locations)
    over = day > wd["day"] or (day == wd["day"] and minute >= life._hm(love.WEDDING[1]))
    if over:
        keep("wedding", {})
        if not wd.get("done"):
            e = dict(my_love().get(wd["npc"], {}), stage="dating", since=day)
            e["romance"] = max(0, e.get("romance", 0) - 40)
            keep("love", dict(my_love(), **{wd["npc"]: e}))
            change_affinity(wd["npc"], -25)
            remember(wd["npc"], {"kind": "heartbreak", "importance": 10, "npc": wd["npc"], "mood_delta": -5,
                                 "text": "They left me standing at the altar on our wedding day."})
            tell(f"💔 {wd['name']} waited for you at the altar, and you never came. The wedding is off.")
        return None
    if ev and day == wd["day"] and not wd.get("done") and minute >= love.WEDDING_AT and world.player_location == ev["venue"]:
        keep("wedding", dict(wd, done=True))
        e = dict(my_love().get(wd["npc"], {}), stage="married", since=day, romance=100)
        keep("love", dict(my_love(), **{wd["npc"]: e}))
        world.love = my_love()
        save_player_needs(life.apply_effects(player_needs(), {"effects": {"fun": 60, "social": 60}})) if not player_busy() else None
        remember(wd["npc"], {"kind": "love_yes", "importance": 10, "npc": wd["npc"], "mood_delta": 5,
                             "text": "We got married today. It was the most beautiful day of my life."})
        _set_spouse(wd["npc"])
        tell(f"💒 You and {wd['name']} are married! {wd['name']} moves in with you. ❤️")
    return ev


def love_nights(npcs: dict, nights: int, today: int) -> None:
    """Every night: love cools a little without a word from you, someone who has had enough of you
    leaves, and your husband or wife brings home their share."""
    all_ = my_love()
    for who, e in list(all_.items()):
        if who not in npcs:
            continue
        e = all_[who] = dict(e)
        if e.get("seen", 0) < today - 1:
            e["romance"] = max(0, e.get("romance", 0) - 2 * nights)
        aff = player_affinity().get(who, 0)
        if e.get("stage") and aff < (0 if e["stage"] == "married" else 10):
            gone = "and moves back out" if e["stage"] == "married" else "with you"
            if e["stage"] == "married" and g.user:
                _set_spouse(None)
            keep("wedding", {})
            e.update(stage="", romance=0, since=today)
            tell(f"💔 {npcs[who].name} has had enough and breaks up {gone}.")
        elif e.get("stage") == "married":
            keep("money", my_money() + love.HOUSEHOLD * nights)
            tell(f"{npcs[who].name} puts {love.HOUSEHOLD * nights} coins in the household purse.", toast=False)
    if all_:
        keep("love", all_)


# ---- parties: who said they would come, where and when. They do come (snapshot puts them there);
# if you never show up they are hurt
def add_party(p: dict) -> None:
    day = game_clock() // game.GAME_DAY_MINUTES + p["in_days"]
    row = {"npc": p["npc_id"], "place": p["place"], "from": day * game.GAME_DAY_MINUTES + life._hm(p["from"]),
           "until": day * game.GAME_DAY_MINUTES + life._hm(p["to"])}
    keep("parties", [x for x in kept("parties", []) if x["npc"] != p["npc_id"]] + [row])


def party_guests(npcs: dict, locations: dict) -> dict:
    """{npc id: company entry} for the parties going on now; settles the ones that are over."""
    rows, now, here = kept("parties", []), game_clock(), player_location()
    if not rows:
        return {}
    left, guests, stood_up = [], {}, []
    for x in rows:
        if x["npc"] not in npcs or x["place"] not in locations:
            continue
        if now >= x["until"]:
            if not x.get("met"):
                stood_up.append(x)
            continue
        if now >= x["from"]:
            if here == x["place"] and not x.get("met"):
                x = dict(x, met=True)
            guests[x["npc"]] = {"kind": "party", "place": x["place"], "until": x["until"]}
        left.append(x)
    if left != rows:
        keep("parties", left)
    for x in stood_up:                               # they waited, and you never came
        change_affinity(x["npc"], -5)
        remember(x["npc"], {"kind": "refused", "importance": 6, "npc": x["npc"], "mood_delta": -4,
                            "text": f"They invited me to a party at {locations[x['place']].name} and never came."})
    return guests


# ---- who gave the player food lately (game.FED_WAIT): {npc id: game minute}
def player_fed() -> frozenset:
    now, raw = game_clock(), (dict((g.user.world or {}).get("fed", {})) if g.user else dict(session.get("guest_fed", {})))
    return frozenset(k for k, t in raw.items() if 0 <= now - t < game.FED_WAIT)


def save_fed(npc_id: str) -> None:
    now = game_clock()
    raw = (dict((g.user.world or {}).get("fed", {})) if g.user else dict(session.get("guest_fed", {})))
    raw = {k: t for k, t in raw.items() if 0 <= now - t < game.FED_WAIT}
    raw[npc_id] = now
    if g.user:
        g.user.world = dict(g.user.world or {}, fed=raw)   # like company: the map version stays
        repo().save_user(g.user)
    else:
        session["guest_fed"] = raw


# ---- what each townsperson remembers about this player (app/memory.py): kept with their save
GUEST_MEMORY_PEOPLE = 4          # a guest's memories ride in the session cookie


def player_memories() -> dict:
    return dict((g.user.world or {}).get("memories", {})) if g.user else dict(session.get("guest_mem", {}))


def save_memories(store: dict) -> None:
    if g.user:
        w = dict(g.user.world or {})
        w["memories"] = store                 # like company: not a change to the town's map
        g.user.world = w
        repo().save_user(g.user)
    else:                                     # the cookie is small: the last few people only
        session["guest_mem"] = dict(sorted(store.items(), key=lambda kv: max(
            (memory._at(r) for r in kv[1]), default=0))[-GUEST_MEMORY_PEOPLE:])


def remember(npc_id: str, note: dict) -> None:
    clock = game_clock()
    day, hhmm = clock // game.GAME_DAY_MINUTES + 1, game.fmt_hhmm(clock % game.GAME_DAY_MINUTES)
    store = memory.add(player_memories(), npc_id, day, hhmm, note, guest=not g.user, clock=clock)
    if g.user:
        save_memories(store)
    else:
        mine = store.pop(npc_id)              # the people met most recently, this one last
        session["guest_mem"] = dict(list(store.items())[-(GUEST_MEMORY_PEOPLE - 1):] + [(npc_id, mine)])


def _greeted() -> dict:
    return dict((g.user.world or {}).get("greeted", {})) if g.user else dict(session.get("guest_greeted", {}))


def save_greeted(npc_id: str, again_in: int = memory.GREET_GAP) -> None:
    gr = _greeted()
    gr[npc_id] = game_clock() - memory.GREET_GAP + again_in
    if g.user:
        w = dict(g.user.world or {})
        w["greeted"] = gr
        g.user.world = w
        repo().save_user(g.user)
    else:
        session["guest_greeted"] = gr


# ---- how the townspeople get on with each other (app/social.py): kept with the save
def social_state() -> dict:
    """{"bonds": {pair: change}, "chatted": {pair: clock}, "stormed": {npc: {...}}, "day": n}"""
    if g.user:
        return dict((g.user.world or {}).get("social", {}))
    return dict(session.get("guest_social", {}))


def save_social(st: dict) -> None:
    st = dict(st)
    clock = game_clock()
    st["chatted"] = {k: v for k, v in st.get("chatted", {}).items() if clock - v < social.PAIR_GAP}
    st["stormed"] = {k: v for k, v in st.get("stormed", {}).items() if v.get("until", 0) > clock}
    if g.user:
        w = dict(g.user.world or {})
        w["social"] = st
        g.user.world = w
        repo().save_user(g.user)
    else:
        st["bonds"] = {k: v for k, v in st.get("bonds", {}).items() if v}
        session["guest_social"] = st


def change_affinity(npc_id: str, delta: int) -> None:
    """How the player is liked changes without a message (gossip about them)."""
    if not delta:
        return
    if g.user:
        aff = player_affinity()
        repo().save_relationship(Relationship(npc_id, player_id(), game.clamp(aff.get(npc_id, 0) + delta)))
    else:
        a = dict(session.get("guest_aff", {}))
        a[npc_id] = game.clamp(a.get(npc_id, 0) + delta)
        session["guest_aff"] = a


def low_spirits(clock: int, npcs: dict) -> list[str]:
    """Who needs cheering up today (app/routine.py): they spend the evening unwinding somewhere. Written down per
    day, so that an evening already begun does not change when a mood does: after 17:00 it is tomorrow's."""
    day, minute = divmod(clock, game.GAME_DAY_MINUTES)
    low = kept("low_days", {})
    due = str(day if minute < routine.EVENING else day + 1)
    new = [i for i, n in npcs.items() if n.mood < routine.LOW_MOOD and i not in low.get(due, [])]
    if new:
        low = {d: v for d, v in low.items() if int(d) > day - 3}
        low[due] = low.get(due, []) + new
        keep("low_days", low)
    return low.get(str(day), [])


def snapshot() -> game.World:
    settle_busy()
    clock = game_clock()
    start = carried_vitals(clock)                # may lay to rest whoever died since you last looked
    t = town()
    locations = dict(t.locations)
    moods = player_moods()
    npcs = {n.id: replace(n, mood=moods.get(n.id, n.mood)) for n in t.npcs.values()}
    days = life.simulate_day(npcs, locations, clock // game.GAME_DAY_MINUTES, clock % game.GAME_DAY_MINUTES,
                             reserved={player_location(): 1}, vitals=start,
                             low=low_spirits(clock, npcs))   # you take up room too
    gone = [(i, d.died) for i, d in days.items() if d.died is not None]
    if gone and g.user:                          # someone's health ran out today: they die
        w = my_world()
        for i, minute in gone:
            _lay_to_rest(w, i, clock // game.GAME_DAY_MINUTES, game.fmt_hhmm(minute), natural=True)
        _save_world(w)
        return snapshot()
    company = {**party_guests(npcs, locations), **{k: v for k, v in player_company().items() if k in npcs}}
    # a child does not come into the tavern with you: they go home
    company = {k: v for k, v in company.items() if family.allowed(npcs[k], locations.get(player_location() if v["kind"] == "follow" else v.get("place")))}
    # bedtime: whoever was walking around with you goes home to sleep
    company = {k: v for k, v in company.items() if v["kind"] != "follow" or days[k].anim != "sleep"}
    for d in days.values():                          # nobody has a drink with someone who has died
        for grave in t.graves:
            d.activity = re.sub(rf" (with|from|to|for) {re.escape(grave['name'])}\b", "", d.activity)
    today = today_with()
    world = game.World(locations=locations, npcs=npcs,
                      game_time=game.fmt_hhmm(clock % game.GAME_DAY_MINUTES),
                      player_location=player_location(),
                      affinity=player_affinity(),
                      days=days,
                      player_needs=player_needs(),
                      tempers=temper.tempers_for(player_id(), npcs),
                      company=company, fed=player_fed(),
                      talks=today["talks"], gifted=frozenset(today["gifts"]),
                      money=my_money(), bag=my_bag(), love=my_love(), notes=player_notes(),
                      gave=frozenset(today.get("gave", [])), wished=frozenset(today.get("wished", [])),
                      day=clock // game.GAME_DAY_MINUTES + 1, can_marry=bool(g.user),
                      birthdays=frozenset(i for i in npcs if love.is_birthday(i, clock // game.GAME_DAY_MINUTES + 1)),
                      my_birthday=love.is_birthday(player_id(), clock // game.GAME_DAY_MINUTES + 1))
    return add_town_life(world, clock)


# ---------------------------------------------------------------- life and death
# Townspeople's health is carried from one day to the next (each player's own town: world
# "vitals" = their health and sickness at the start of day "day0"). Days not yet played through are
# played once, in full; whoever's health runs out dies there and then. At most this many days are
# caught up (a player away much longer comes back to a town that simply carries on).
VITALS_CATCH_UP = 14


def carried_vitals(clock: int) -> dict | None:
    """{npc_id: {"health", "sick"}} at the start of today, or None (a guest: a fresh start every day)."""
    if not g.user:
        return None
    day0 = clock // game.GAME_DAY_MINUTES
    if g.get("vitals_day") == day0:
        return g.vitals
    vt = (g.user.world or {}).get("vitals") or {}
    if vt.get("day0") == day0:
        g.vitals_day, g.vitals = day0, vt.get("npcs", {})
        return g.vitals
    w, t = my_world(), town()
    cur, died = {}, []
    since = vt.get("day0")
    if since is not None and 0 < day0 - since <= VITALS_CATCH_UP:
        moods = player_moods()
        npcs = {n.id: replace(n, mood=moods.get(n.id, n.mood)) for n in t.npcs.values()}
        cur = vt.get("npcs", {})
        for d in range(since, day0):
            out = life.simulate_day(npcs, dict(t.locations), d, game.GAME_DAY_MINUTES - 1, vitals=cur,
                                    low=kept("low_days", {}).get(str(d), []))
            cur = {}
            for i, nd in out.items():
                if nd.died is not None:
                    died.append((i, d, nd.died))
                    npcs.pop(i, None)
                else:
                    cur[i] = {"health": round(nd.needs["health"], 1), "sick": bool(nd.needs["sick"])}
    w["vitals"] = {"day0": day0, "npcs": cur}
    for i, d, minute in died:
        _lay_to_rest(w, i, d, game.fmt_hhmm(minute), natural=True)
    _save_world(w)
    g.vitals_day, g.vitals = day0, cur
    return cur


FUNERAL_SPEAKERS = 4


def _crossed(a: NPC, b: NPC, places: dict) -> tuple[str, str] | None:
    """Where two people's days crossed: (place, time), the longest stretch both spend awake at the
    same place, not a home. Their plans are what they really do every day."""
    stay: dict[str, list[int]] = {}
    for m in range(6 * 60, 22 * 60, 30):
        at = game.fmt_hhmm(m)
        x = a.location_at(at)
        if x == b.location_at(at) and x in places and places[x].type != "house":
            stay.setdefault(x, []).append(m)
    if not stay:
        return None
    x = max(stay, key=lambda k: len(stay[k]))
    return places[x].name, game.fmt_hhmm(stay[x][0])


def _who_speaks(world: game.World, rec: dict, w: dict) -> tuple[dict, list[dict]]:
    """Who died, and who steps forward with what they really have of them: the notes in their
    memory first (app/memory.py), then a close friendship, then where their days crossed."""
    r, mems, clock = repo(), player_memories(), game_clock()
    me = rec["id"] == PLAYER_GRAVE
    everyone = {n.id: n for n in r.list_npcs()}
    everyone.update({d["id"]: NPC(**{k: x for k, x in d.items() if k != "cast"}) for d in w["npcs"]})
    gone, friends = everyone.get(rec["id"]), {} if me else _friends(r)
    dead = {"name": rec["name"], "occupation": getattr(gone, "occupation", ""), "cause": rec.get("cause", ""),
            "player": me, "newcomer": player_name()}
    out = []
    for i, n in world.npcs.items():
        notes = memory.of_player(mems, i, clock) if me else memory.of_someone(mems, i, rec["id"], rec["name"], clock)
        close = i in friends.get(rec["id"], []) or rec["id"] in friends.get(i, [])
        met = _crossed(n, gone, world.locations) if gone else None
        notes = [dict(x, when=memory.when(x, clock)) for x in notes]
        facts = [f"{x['when'].capitalize()}: {x['x']}" for x in notes]
        if met:
            facts.append(f"On an ordinary day both were at {met[0]} around {met[1]}.")
        if gone and life.workplace(n) and life.workplace(n) == life.workplace(gone):
            facts.append(f"They worked at the same place: {world.locations[life.workplace(n)].name if life.workplace(n) in world.locations else ''}.")
        tie = "a close friend" if close else "a neighbour"
        if me:
            v = world.affinity.get(i, 0)
            tie = "a close friend" if v >= 60 else "a friend" if v >= 25 else "someone who did not like them" if v < -10 else "a neighbour"
        score = 3 * len(notes) + max([memory._imp(x) for x in notes], default=0) + 6 * close + 2 * bool(met) + (world.affinity.get(i, 0) / 10 if me else 0)
        out.append((-score, i, {"id": i, "name": n.name, "occupation": n.occupation, "temper": world.temper(i),
                                "tie": tie, "facts": facts, "notes": notes, "met": met}))
    return dead, [s for _, _, s in sorted(out, key=lambda x: x[:2])[:FUNERAL_SPEAKERS]]


# ---- your own death: a grave with your name, and the town at your graveside (after "Game over")
PLAYER_GRAVE = "__player"


@bp.post("/farewell")
def farewell():
    """You have died: the town lays you to rest in the cemetery (it lays one out if it has none)
    and gathers there; GET /api/funeral then has their words. Only a saved game."""
    d = game_over()
    if not d:
        return err("not_found", "You are alive and well.", 404)
    if not g.user:
        return err("login_required", "Log in to have a town that remembers you.", 401)
    w = my_world()
    if not w.get("my_grave"):
        _lay_out_cemetery(w)
        w["my_grave"] = {"id": PLAYER_GRAVE, "name": player_name(), "day": d["day"], "time": d["time"], "cause": d["cause"]}
        w["funerals"] = w.get("funerals", []) + [{"id": PLAYER_GRAVE, "name": player_name(), "day0": game_clock() // game.GAME_DAY_MINUTES,
                                                  "cause": d["cause"]}]
        _save_world(w)
    _gather_by_day()
    venue = next((l.id for l in town().locations.values() if l.type == "cemetery"), None)
    return jsonify(grave=w["my_grave"], venue=venue, clock=clock_view())


def _gather_by_day() -> None:
    """Your funeral is by day, with time running: at night the town is asleep and nobody would come,
    and with time stopped nobody would take a step. So it is the next morning if it is late."""
    now, clock = time.time(), game_clock()
    day, minute = divmod(clock, game.GAME_DAY_MINUTES)
    c = game.set_speed(player_clock(), 1, now)
    if not 9 * 60 <= minute < 15 * 60:
        c["game"] = (day + (minute >= 15 * 60)) * game.GAME_DAY_MINUTES + 10 * 60
    _store_clock(c, write=True)
    g.pop("clock", None)


def _lay_out_cemetery(w: dict) -> str:
    """The town's first death: it lays out a cemetery. Returns what to say about it."""
    r = repo()
    v = godworld.view(w, r.list_locations(), r.list_npcs(), r.get_map_settings())
    if any(l.type == "cemetery" for l in v.locations.values()):
        return ""
    try:
        godworld.build(w, v, r.list_locations(), "cemetery", 1, None, None, "Town Cemetery")
        return " The town lays out a cemetery for them."
    except godworld.GodError:
        return ""                                 # no room for one: the graves stay by the chapel


@bp.get("/funeral")
def funeral_words():
    """Today's funeral, while it is on: who steps forward and what they say about the one who
    died, in order (the page has them speak one by one at the graveside). Written once per
    funeral, by the AI when there is one (one call), else from templates, and kept in the save."""
    world = snapshot()
    f = world.festival
    if not g.user or not f or f.get("id") != "funeral" or f["in_days"] != 0:
        return err("not_found", "No funeral today.", 404)
    w = my_world()
    rec = next((x for x in w.get("funerals", []) if x["id"] == f["dead"]), None)
    if rec is None:
        return err("not_found", "No funeral today.", 404)
    if not rec.get("words"):
        dead, speakers = _who_speaks(world, rec, w)
        words = []
        if speakers:
            talker = ai_brain(guests=False)
            with thinking():
                words = talker.eulogies(dead, speakers)
        w = my_world()
        rec = next((x for x in w.get("funerals", []) if x["id"] == rec["id"]), rec)
        rec["words"] = words
        g.user.world = w                          # (no new map version: nothing on the map changed)
        repo().save_user(g.user)
    return jsonify(dead=rec["id"], name=rec["name"], venue=f["venue"], words=rec["words"])


def _lay_to_rest(w: dict, npc_id: str, day0: int, hhmm: str, natural: bool = False) -> str:
    """Someone dies (their health ran out, or god mode): a grave in the cemetery (the town lays
    one out if it has none yet), and the next day is their funeral (festivals.funeral)."""
    r = repo()
    v = godworld.view(w, r.list_locations(), r.list_npcs(), r.get_map_settings())
    if npc_id not in v.npcs:
        return godworld.kill(w, v, npc_id, day0, hhmm)          # (says why not)
    name, laid_out = v.npcs[npc_id].name, _lay_out_cemetery(w)
    v = godworld.view(w, r.list_locations(), r.list_npcs(), r.get_map_settings())
    line = godworld.kill(w, v, npc_id, day0, hhmm) + laid_out
    if natural:
        line = f"{name}'s health gave out and {name} has died." + line.split("has died.", 1)[1]
    w["funerals"] = [f for f in w.get("funerals", []) if f["id"] != npc_id] + \
        [{"id": npc_id, "name": name, "day0": day0 + 1}]
    line += f" Tomorrow, from {festivals.FUNERAL_FROM}, the whole town comes to say goodbye."
    if natural and g.user:
        r.add_logs(g.user.username, [{"id": game.new_id("l"), "ts": game.now_iso(), "game_time": hhmm, "message_id": None,
                                      "type": "god", "actor_id": "town", "text": line}])
    return line


def add_town_life(world: game.World, clock: int) -> game.World:
    """Festivals and who keeps out of whose way: they move people, so they go into the world."""
    st = social_state()
    world.bonds = dict(st.get("bonds", {}))
    day, minute = clock // game.GAME_DAY_MINUTES + 1, clock % game.GAME_DAY_MINUTES
    held = (g.user.world or {}).get("festival_now") if g.user else None     # one held in god mode
    world.festival = festivals.next_one(day, world.locations, minute=minute, now=held)
    # someone's funeral, today (until it is over) or tomorrow, comes before any festival
    for f in (g.user.world or {}).get("funerals", []) if g.user else []:
        ev = festivals.funeral(f, day, world.locations)
        if ev and (ev["in_days"] == 1 or (ev["in_days"] == 0 and minute < festivals._hm(ev["to"]))) and \
                (not world.festival or world.festival.get("id") != "funeral" or ev["in_days"] < world.festival["in_days"]):
            world.festival = ev
    mine = next((f for f in (g.user.world or {}).get("funerals", []) if f["id"] == PLAYER_GRAVE), None) if g.user else None
    if mine:                                      # your own: they stand at your grave until you start over
        ev = festivals.funeral(dict(mine, day0=day - 1), day, world.locations)
        world.festival = dict(ev, **{"from": "00:00", "to": "24:00"}) if ev else world.festival
    ev = wedding_day(world, day, minute)
    if ev and ev["in_days"] <= 1 and (world.festival or {}).get("id") != "funeral":
        world.festival = ev
    # pouring rain on its day: an open-air festival waits until it is over (a funeral does not, nor one just called)
    f = world.festival
    if f and f["in_days"] == 0 and f["id"] not in ("funeral", "wedding") and not f.get("held") and f["venue"] in world.locations \
            and world.locations[f["venue"]].type in life.OPEN_AIR_TYPES \
            and not weather.weather_at(clock // game.GAME_DAY_MINUTES, minute)["outdoor_ok"]:
        world.festival = f = dict(f, rained_off=True)
    if festivals.is_on(f, minute) and not f.get("rained_off"):
        world.at_festival = frozenset(
            n for n in world.npcs if n not in world.company
            and world.npc_anim(n) != "sleep" and not world.npc_needs(n).get("sick")
            and festivals.goes(world.festival, n, world.temper(n), minute))
    world.stories, world.couples = st.get("stories", []), st.get("couples", [])
    world.meets = stories.meets(world, st, day)
    world.avoid = social.avoiding(world, world.bonds, st.get("stormed", {}), clock)
    return world


def me_dict() -> dict:
    settle_busy()                       # finish what is done before reading the needs
    pid = player_id()
    if g.user:
        u = g.user
        return dict(id=pid, username=u.username, display_name=u.display_name, guest=False,
                    points=u.points, current_location=u.current_location,
                    guest_messages_left=None, admin=is_admin(), needs=needs_view(player_needs()),
                    saved_at=u.saved_at, **belongings(), busy=busy_view(), game_over=game_over(), ai=ai_source(),
                    **clock_view())
    return dict(id=pid, username=None, display_name="Guest", guest=True, points=0,
                current_location=player_location(),
                guest_messages_left=session.get("guest_left", 0), admin=False,
                needs=needs_view(player_needs()), saved_at=None, **belongings(), busy=busy_view(), game_over=game_over(), ai=ai_source(),
                **clock_view())


def belongings() -> dict:
    """What you have and who you are with: for the page."""
    day, npcs, mine = game_clock() // game.GAME_DAY_MINUTES + 1, town().npcs, my_love()
    who = love.partner(mine, npcs)
    wd = kept("wedding", {})
    return dict(money=my_money(), bag=bags.bag_view(my_bag()), bag_size=bags.BAG_SIZE, auto=auto_on(),
                birthday=dict(day=love.birthday(player_id()), in_days=love.days_to(player_id(), day), year=love.YEAR),
                partner=dict(id=who, name=npcs[who].name, stage=mine[who]["stage"], since=mine[who].get("since"),
                             wedding=wd.get("day") if wd and not wd.get("done") else None) if who else None)


def is_admin() -> bool:
    return bool(g.user) and g.user.username in current_app.config["ADMIN_USERS"]


def ai_brain(guests: bool = True):
    """Whose AI answers this request. The player's own key first (X-AI-Key, sent by their page,
    never stored); else the server's own AI only for those SHARED_AI allows (the owner pays for
    it); else the free keyword rules."""
    own = brain.player_brain(request.headers.get("X-AI-Provider", "gemini"), request.headers.get("X-AI-Key", ""))
    if own is not None:
        return own
    shared = current_app.config.get("SHARED_AI", "admins")
    if (shared == "all" and (g.user or guests)) or (shared == "admins" and is_admin()):
        return current_app.extensions["brain"]
    return brain.RuleBrain()


def ai_source() -> str:
    """For the page: "own" (your key), "shared" (the server's AI) or "rules"."""
    b = ai_brain()
    if isinstance(b, brain.RuleBrain):
        return "rules"
    return "shared" if b is current_app.extensions["brain"] else "own"


@bp.post("/ai/check")
def check_ai_key():
    """Try the player's own key once (a tiny call on their account). The key is not kept."""
    err = brain.check_player_key(request.headers.get("X-AI-Provider", "gemini"), request.headers.get("X-AI-Key", ""))
    return jsonify(ok=err is None, error=err)


def player_xy(world: game.World, loc_id: str) -> tuple[int, int]:
    loc = world.locations.get(loc_id)
    return game.anchor(loc) if loc else (0, 0)


# ---------------------------------------------------------------- 1. me
@bp.get("/me")
def me():
    return jsonify(me_dict())


# ---------------------------------------------------------------- 2. map
@bp.get("/map")
def get_map():
    version = map_version()
    if request.args.get("version", type=int) == version:
        return "", 304
    t = town()
    s, locs = t.settings, t.map_locations
    curves = {c["id"]: c for c in townmap.road_curves(s)}
    home = next((l for l in locs if l.id == "player_home"), None)
    spawn_xy = game.anchor(home) if home else (0, 0)
    all_names = {n.id: n.name for n in t.npcs.values()}
    spoken = {f["id"]: f.get("words") for f in my_world().get("funerals", [])}
    return jsonify(
        version=version,
        town={"name": s.get("town_name", "Sim Village"), "background": s.get("town_background", "")},
        width=s.get("width", 2000), height=s.get("height", 1300),
        background_url=s.get("background_url"),
        # the town is the middle of a 3 x 3 grid: the eight squares around it are open land (one
        # picture). Beyond them the land goes on for good: a square that repeats
        outskirts_url=s.get("outskirts_url"), wilds_url=s.get("wilds_url"),
        player_avatar_url=s.get("player_avatar_url"),
        # path: the smoothed road as [x, y] pairs. You can only walk on roads (and in open-air places)
        # added: a road grown in god mode (the page draws it; the others are in the pictures)
        roads=[dict(r, path=[[round(x), round(y)] for x, y in curves[r["id"]]["points"]] if r["id"] in curves else [])
               for r in s.get("roads", [])],
        junctions=s.get("junctions", {}),
        plaza=s.get("plaza"),
        water=[dict(w, path=[[round(x), round(y)] for x, y in c["points"]])
               for w, c in zip(s.get("water", []), townmap.water_curves(s))],
        # districts planned for later stay on the server: the map only shows the woods there
        districts=[d for d in s.get("districts", []) if d.get("open", True)],
        lots=s.get("lots", []),
        woods=[{k: d[k] for k in ("x", "y", "width", "height")} for d in s.get("districts", []) if not d.get("open", True)],
        # ruined: collapsed in god mode (nobody goes in); added: built in god mode
        locations=[dict(l.to_dict(), functions=[] if l.id in t.ruins else life.public_functions(l),
                        stock=[] if l.id in t.ruins else [bags.view(i) for i in bags.stock(l)],
                        capacity=life.capacity(l), hours=life.HOURS.get(l.type), indoor=l.type not in life.OPEN_AIR_TYPES,
                        ruined=l.id in t.ruins, added=l.id in t.added_locations) for l in locs],
        # words: what was said at the graveside (once the funeral has been held)
        graves=[dict(gr, words=[{"name": all_names.get(q["speaker"], q["speaker"]), "text": q["text"]} for q in spoken.get(gr["id"]) or []])
                for gr in t.graves],
        decorations=s.get("decorations", []),
        nav=townmap.build_nav(s, locs),
        spawn={"location_id": "player_home", "x": spawn_xy[0], "y": spawn_xy[1]},
    )


# ---------------------------------------------------------------- 3. people
@bp.get("/people")
def people():
    """idle = game minutes since the player last touched anything (the page counts them)."""
    idle = request.args.get("idle", type=int)
    if idle is not None and not game_over():
        settle_auto(idle)
    world = snapshot()
    s = repo().get_map_settings()
    npcs = []
    for n in world.npcs.values():
        where = world.npc_location(n.id)
        x, y = player_xy(world, where)
        npcs.append(dict(id=n.id, name=n.name, occupation=n.occupation, avatar_url=n.avatar_url,
                         walk_url=n.walk_url, location_id=where, x=x, y=y, activity=world.npc_activity(n.id),
                         workplace=life.workplace(n),
                         anim=world.npc_anim(n.id), needs=needs_view(world.npc_needs(n.id)),
                         mood=n.mood, temper=world.temper(n.id), gait=temper.gait(world.temper(n.id)),
                         gestures=temper.TEMPERS[world.temper(n.id)]["gestures"],
                         voice=voices.voice_for(n.id, n.appearance),
                         birthday=n.id in world.birthdays, love=love.stage(world.love, n.id), child=n.child,
                         with_you=world.company.get(n.id, {}).get("kind")))
    me_ = me_dict()
    px, py = player_xy(world, world.player_location)
    clock = game_clock()
    f = world.festival
    fest = dict(id=f["id"], name=f["name"], icon=f["icon"], venue=f["venue"], start=f["from"], end=f["to"],
                in_days=f["in_days"], partner=f.get("partner"), dead=f.get("dead"), dead_name=f.get("dead_name"),
                rained_off=bool(f.get("rained_off")),
                on=not f.get("rained_off") and (bool(world.at_festival) or festivals.is_on(f, game_clock() % game.GAME_DAY_MINUTES))) if f else None
    news = kept("news", [])
    if news:
        keep("news", [])
    # locked or closed: asked as if you stood outside, so you can't stay on either (the page shows you out)
    outside = replace(world, player_location="")
    shut = {i: why for i in world.locations for why in [game.door_shut(outside, i)] if why}
    return jsonify(world_version=repo().get_versions()["world_version"], **clock_view(), npcs=npcs, festival=fest,
                   map_version=map_version(), news=news, shut=shut, invite=invite_view(),
                   weather=weather.weather_at(clock // game.GAME_DAY_MINUTES, clock % game.GAME_DAY_MINUTES),
                   player=dict(id=me_["id"], display_name=me_["display_name"],
                               avatar_url=s.get("player_avatar_url"), walk_url=s.get("player_walk_url"),
                               location_id=world.player_location, x=px, y=py,
                               needs=needs_view(world.player_needs), busy=busy_view(), **belongings(),
                               game_over=game_over()))


@bp.get("/people/<npc_id>")
def person(npc_id: str):
    world = snapshot()
    n = world.npcs.get(npc_id)
    if n is None:
        return err("not_found", "No such person", 404)
    # personality, likes, schedule and the like stay on the server (they feed the AI, not the card)
    return jsonify(id=n.id, name=n.name, occupation=n.occupation, avatar_url=n.avatar_url,
                   home=n.home, mood=n.mood, location_id=world.npc_location(n.id),
                   activity=world.npc_activity(n.id), needs=needs_view(world.npc_needs(n.id)),
                   background=player_notes().get(n.id, ""),
                   tie=love.tie(world.love, n.id, world.affinity.get(n.id, 0)), love=love.stage(world.love, n.id),
                   hearts=round(love.romance(world.love, n.id) / 20),
                   birthday=dict(day=love.birthday(n.id), in_days=love.days_to(n.id, world.day)),
                   temper=world.temper(n.id), temper_label=temper.TEMPERS[world.temper(n.id)]["label"],
                   child=n.child, family=family.view(n, world.npcs),
                   ties={k: [{"id": o, "name": world.npcs[o].name, "bond": v, "label": social.label(v)} for o, v in lst]
                         for k, lst in social.ties(world, n.id, world.bonds).items()},
                   with_you=world.company.get(n.id, {}).get("kind"))


# ---------------------------------------------------------------- 4. messages
def recent_events(limit: int = 10) -> list[str]:
    """The last few log lines of this player's game, oldest first: the brain's short-term memory."""
    if g.user:
        rows = repo().list_logs(g.user.username, limit)
    else:
        rows = sorted(session.get("guest_logs", []), key=lambda e: e["id"], reverse=True)[:limit]
    return [f"{e.get('game_time', '')} {e['type']}: {e['text']}" for e in reversed(rows)]


# what you can say and do to the friend you are busy with, without getting up
WITH_MATE = ("talk", "gift", "gesture", "flirt", "ask_out", "propose", "break_up")


def fallback_action(text: str, world: game.World, target_id: str | None) -> dict:
    """When the brain's action is not allowed: the keyword rules, then talking to whoever is meant."""
    try:
        return game.validate_action(game.rule_brain(text, world, target_id), world)
    except game.InvalidAction:
        who = target_id if target_id in world.npcs else None
        return {"type": "talk", "target_id": who, "params": {}} if who else \
            {"type": "ignore", "target_id": None, "params": {}}


def _cap(world: game.World, npc_id: str) -> int:
    """How much closer you can get today: more on their birthday."""
    return DAILY_BOND + (10 if npc_id in world.birthdays else 0)


def _msg_cache() -> OrderedDict:
    return current_app.extensions.setdefault("msg_cache", OrderedDict())


@bp.post("/messages")
def post_message():
    body = request.get_json(silent=True) or {}
    text = str(body.get("text") or "").strip()
    target_id = body.get("target_id") or None
    client_msg_id = str(body.get("client_msg_id") or "").strip()
    pid = player_id()

    if not text or len(text) > MAX_TEXT:
        return err("bad_request", f"Messages must be 1-{MAX_TEXT} characters", 400)
    if not client_msg_id or len(client_msg_id) > 64:
        return err("bad_request", "Missing client_msg_id", 400)

    cache = _msg_cache()
    if (pid, client_msg_id) in cache:              # network retry: same answer, no second run
        return jsonify(cache[(pid, client_msg_id)]), 201

    if not g.user and session.get("guest_left", 0) <= 0:
        return err("login_required", "You have used all your guest messages. Log in or sign up to keep playing.", 401)

    now = time.time()
    if now - session.get("last_msg_at", 0) < current_app.config["MIN_MESSAGE_INTERVAL"]:
        return err("too_fast", "Slow down a little and try again in a second.", 429)

    settle_town()
    settle_busy()
    if not game_over():
        take_over()                                  # you speak: the character stops what they did on their own
    world = snapshot()
    if target_id is not None and target_id not in world.npcs:
        return err("bad_request", f"No such person: {target_id}", 400)
    nearby = body.get("nearby") or []          # who the browser shows right next to you on the street
    if isinstance(nearby, list):
        world = replace(world, met=frozenset(str(i) for i in nearby[:MAX_NEARBY] if str(i) in world.npcs))

    talking = body.get("talking") or []              # two people the page shows chatting with each other right now
    if isinstance(talking, list):
        world = replace(world, talking=frozenset(str(i) for i in talking[:4] if str(i) in world.npcs))
    beside, doing = body.get("beside") or [], body.get("doing") or {}
    if isinstance(beside, list):                     # in a place: who stands right by you, closest first
        world = replace(world, beside=tuple(i for i in map(str, beside[:4]) if i in world.npcs and i not in world.talking
                                            and world.npc_location(i) == world.player_location))
    if isinstance(doing, dict):                      # only things we have words for, never the page's own text
        world = replace(world, doing={i: k for i, k in list(doing.items())[:80] if i in world.npcs and isinstance(k, str) and k in game.DOING})
    if game_over():                                  # checked before the model: a dead player costs nothing
        return dead_error()
    # busy: only writing a background is allowed, and the free keyword rules can spot that;
    # doing something with a friend you can talk to them all the while (over dinner, in the pool)
    mate = player_busy().get("with")
    mate = mate if mate in world.npcs and target_id in (None, mate) else None
    target_id = target_id or mate
    thinker = brain.RuleBrain() if player_busy() and not mate else ai_brain()
    # what comes to mind for the people who are with you (memories fade; app/memory.py)
    mems, clock = player_memories(), game_clock()
    present = [k for k in mems if k in world.npcs and (k == target_id or k in world.met or
                                                       world.npc_location(k) == world.player_location)]
    recalled = {k: memory.recall(mems, k, clock, about=text, seed=client_msg_id) for k in present}
    remembers = {k: v[0] for k, v in recalled.items()}
    events, notes = recent_events(), player_notes()
    offer = pending_invite()                         # "yes, let's go" / "not today" to a friend who asked you along
    offer = offer if offer and not offer.get("yes") and target_id in (None, offer["npc"]) and (
        target_id or offer["npc"] in world.met or world.npc_location(offer["npc"]) == world.player_location) else None
    if offer and stories.NO.search(text):
        drop_invite()
    accepted = bool(offer and stories.YES.search(text) and not player_busy())
    if offer:
        world = replace(world, offer=f"{world.npcs[offer['npc']].name} has just asked the player to come along to "
                        f"{game.place_name(world.locations[offer['place']])} to {stories.ASK[offer['fn']]} together. " +
                        ("The player says YES: they are glad and set off now, in their own way. Action talk." if accepted else
                         "If the player says no, they take it well, in their own way."))
    with thinking():
        decision = thinker.decide(text, world, target_id, memory=events, notes=notes, remembers=remembers)
    if accepted and decision.action.get("type") != "talk":     # the walk there is the invitation's own
        decision = replace(decision, action={"type": "talk", "target_id": offer["npc"], "params": {}})
    mems = player_memories()
    if game_over():
        return dead_error()
    try:
        action = game.validate_action(decision.action, world)
    except game.InvalidAction as e:
        # the model picked something the town does not allow: the keyword rules try, then plain talk
        current_app.logger.info("brain gave an invalid action (%s): %s", e, decision.action)
        action = fallback_action(text, world, target_id)
        decision = replace(decision, reply=None, mood_delta=0, source="fallback")
    if decision.flag != "ok":
        current_app.logger.info("message flagged %s by %s: %r", decision.flag, decision.source, text[:200])

    if mate and action["type"] == "ignore":
        action = {"type": "talk", "target_id": mate, "params": {}}
    with_mate = mate and action["type"] in WITH_MATE and action.get("target_id") == mate
    if action["type"] != "describe" and player_busy() and not with_mate:
        return busy_error()
    if action["type"] != "describe" and action.get("target_id") in world.talking:
        return err("in_conversation", "They are talking to each other: don't interrupt.", 409)

    outcome = brain.voice(game.resolve(action, world), action, decision)
    if outcome.plan and not g.user:                  # a guest has no saved town to keep it in
        outcome.narration += " (Log in so your town remembers changes like this.)"
    if outcome.player_location == world.player_location:     # they may have walked on while waiting for the answer
        outcome.player_location = player_location()
    if outcome.player_needs is not None:                     # what this changes, on top of how they are by now
        now_needs, before = player_needs(), world.player_needs
        outcome.player_needs = {k: v if isinstance(v, bool) or not isinstance(v, (int, float)) or k not in now_needs or k not in before
                                else max(0, min(100, now_needs[k] + v - before[k])) for k, v in outcome.player_needs.items()}
    settle_extras(outcome, world.npcs)
    if action["type"] == "talk" and outcome.reply and not outcome.asleep and action["target_id"] in world.birthdays - world.wished \
            and any(w in text.lower() for w in game.BIRTHDAY_WORDS):
        who = action["target_id"]                    # you remembered their birthday
        outcome.npc_changes = [dict(c, mood_delta=c["mood_delta"] + 6, affinity_delta=c["affinity_delta"] + 3)
                               if c["id"] == who else c for c in outcome.npc_changes]
        outcome.narration += f" You wished {world.npcs[who].name} a happy birthday. 🎂"
        keep("today_with", dict(today_with(), wished=sorted({*today_with().get("wished", []), who})))
    if outcome.from_npc and action["type"] != "ask_food":
        got = " and ".join(f"{bags.ITEMS[i]['name']} {bags.ITEMS[i]['icon']}" for i in outcome.items)
        outcome.narration += f" {world.npcs[outcome.from_npc].name} gave you {got}: it is in your backpack."
    message_id = game.new_id("m")
    names = {n.id: n.name for n in world.npcs.values()}
    logs = game.log_entries(text, pid, action, outcome, world, message_id, names)
    session["last_msg_at"] = now

    npc_changes = []
    if outcome.player_needs is not None:
        save_player_needs(outcome.player_needs)
    if outcome.busy:
        start_busy(outcome.busy)
    if outcome.note:
        add_player_note(outcome.note["npc_id"], outcome.note["text"])
    if outcome.company:
        save_company(outcome.company)
    if outcome.fed_by:
        save_fed(outcome.fed_by)
    if outcome.party:
        add_party(outcome.party)
    if outcome.reply and not outcome.asleep:
        count_today(action)
    if recalled and g.user:                       # what they thought of grows clear again
        for k, (_, idx) in recalled.items():
            mems = memory.rehearse(mems, k, idx, clock)
        save_memories(mems)
    note = memory.note_for(action, outcome, text, world.locations[world.player_location].name
                           if world.player_location in world.locations else world.player_location)
    if note and note["npc"] in world.npcs:
        note["mood_delta"] = next((c["mood_delta"] for c in outcome.npc_changes if c["id"] == note["npc"]), 0)
        remember(note["npc"], note)              # they will remember this
    if outcome.plan and g.user:                      # they took up a new habit: in your own town only
        w = my_world()
        pl = outcome.plan
        godworld.set_plan(w, town(), pl["npc_id"], pl["time"], pl["location"], pl["activity"])
        _save_world(w)
    if g.user:
        user = g.user
        user.points = max(0, user.points + outcome.points_delta)
        user.current_location = outcome.player_location
        repo().save_user(user)
        moods, liked = player_moods(), player_affinity()
        for ch in outcome.npc_changes:
            npc = world.npcs[ch["id"]]
            npc.mood = moods[npc.id] = game.clamp(npc.mood + ch["mood_delta"])
            ch = dict(ch, affinity_delta=slow_bond(npc.id, ch["affinity_delta"], game_clock(), _cap(world, npc.id)))
            aff = game.clamp(liked.get(npc.id, 0) + ch["affinity_delta"])
            repo().save_relationship(Relationship(npc.id, pid, aff))
            npc_changes.append(dict(ch, mood=npc.mood, affinity=aff))
        user.moods = moods
        repo().save_user(user)
        world_version = repo().bump_version("world_version")
        repo().add_logs(user.username, logs)
        guest_left = None
    else:
        # guests can look around but do not change the shared world
        session["guest_loc"] = outcome.player_location
        aff, moods = dict(session.get("guest_aff", {})), player_moods()
        for ch in outcome.npc_changes:
            ch = dict(ch, affinity_delta=slow_bond(ch["id"], ch["affinity_delta"], game_clock(), _cap(world, ch["id"])))
            aff[ch["id"]] = game.clamp(aff.get(ch["id"], 0) + ch["affinity_delta"])
            moods[ch["id"]] = game.clamp(world.npcs[ch["id"]].mood + ch["mood_delta"])
            npc_changes.append(dict(ch, mood=moods[ch["id"]], affinity=aff[ch["id"]]))
        session["guest_aff"], session["guest_moods"] = aff, moods
        session["guest_left"] = guest_left = session.get("guest_left", 0) - 1
        session["guest_logs"] = (session.get("guest_logs", []) + logs)[-MAX_GUEST_LOGS:]
        world_version = repo().get_versions()["world_version"]

    px, py = player_xy(world, outcome.player_location)
    result = dict(
        message_id=message_id,
        reply=outcome.reply,
        gesture=outcome.gesture if outcome.reply else None,      # what the one who answers does
        player_gesture=outcome.player_gesture,                   # what you do (hug, wave...)
        company=outcome.company,
        action={"type": action["type"], "actor_id": pid,
                "target_id": action["target_id"], "params": action["params"]},
        changes={"player": {"location_id": outcome.player_location, "x": px, "y": py,
                            "points_delta": outcome.points_delta,
                            "points": g.user.points if g.user else 0,
                            "needs": needs_view(player_needs()), "busy": busy_view(), **belongings()},
                 "npcs": npc_changes},
        invite_accepted=accepted,                    # the page then sends the yes (POST /api/invite)
        got=[bags.view(i) for i, n in outcome.items.items() if n > 0],     # new in your backpack
        log=logs,
        world_version=world_version,
        guest_messages_left=guest_left,
    )
    cache[(pid, client_msg_id)] = result
    while len(cache) > 500:
        cache.popitem(last=False)
    return jsonify(result), 201


# ---------------------------------------------------------------- 4b. they say hello first
GREET_EVERY = 25         # real seconds between two greetings for one player, whoever says them


def on_their_way(body: dict) -> set[str]:
    """Who belongs here by the clock, but whom the page still shows walking over: they say nothing yet."""
    ids = body.get("coming") or []
    return {str(i) for i in ids[:200]} if isinstance(ids, list) else set()


@bp.post("/greet")
def greet():
    """The page calls this when people are with the player (same place, or next to them on the
    street). At most one of them says hello first: someone who likes the player or remembers them,
    awake and well, who has not greeted them in the last few game hours (memory.wants_to_greet).
    Costs no guest message. Guests get the rules' greeting; a saved game may use the model."""
    body = request.get_json(silent=True) or {}
    if game_over() or player_busy():
        return jsonify(greeting=None)
    now = time.time()
    if now - session.get("last_greet_at", 0) < GREET_EVERY:
        return jsonify(greeting=None)
    settle_town()
    world = snapshot()
    nearby = body.get("nearby") or []
    if isinstance(nearby, list):
        world = replace(world, met=frozenset(str(i) for i in nearby[:MAX_NEARBY] if str(i) in world.npcs))
    mems, greeted, clock = player_memories(), _greeted(), game_clock()
    coming = on_their_way(body)
    who = [n for n in world.npcs if n not in coming and memory.wants_to_greet(world, n, mems, greeted, clock)]
    if not who:
        return jsonify(greeting=None)
    npc_id = max(who, key=lambda n: (world.affinity.get(n, 0), len(mems.get(n, []))))
    session["last_greet_at"] = now
    moment, state = None, kept("initiative", {})
    if g.user:                                           # a friend may do more than say hello (app/stories.py)
        rng = random.Random(f"{player_id()}:{clock}:{now}")
        dry = weather.weather_at(clock // game.GAME_DAY_MINUTES, clock % game.GAME_DAY_MINUTES)["outdoor_ok"]
        for n in sorted(who, key=lambda n: -world.affinity.get(n, 0)):
            moment = stories.approach(world, n, mems, state, clock, dry, rng)
            if moment:
                npc_id = n
                moment["name"] = game.place_name(world.locations[moment["place"]]) if moment.get("place") else ""
                break
    save_greeted(npc_id)
    thinker = ai_brain(guests=False)                     # a guest's greeting is not worth the town's AI
    with thinking():
        line, gesture = thinker.greet(world, npc_id, mems, moment)
    if not line:                                         # the AI did not answer: nobody says hello, they try again soon
        save_greeted(npc_id, again_in=30)
        return jsonify(greeting=None)
    name = world.npcs[npc_id].name
    entry = {"id": game.new_id("l"), "ts": game.now_iso(), "game_time": world.game_time, "type": "npc_reply",
             "actor_id": npc_id, "text": f"{name}: {line}", "message_id": game.new_id("m")}
    if g.user:
        repo().add_logs(g.user.username, [entry])
    else:
        session["guest_logs"] = (session.get("guest_logs", []) + [entry])[-MAX_GUEST_LOGS:]
    extra = {}
    if moment and not player_busy() and not game_over():
        keep("initiative", dict(stories.spent(kept("initiative", {}), npc_id, moment, clock), invite=dict(
            npc=npc_id, place=moment["place"], fn=moment["fn"], until=clock + stories.INVITE_MINUTES)
            if moment["kind"] == "invite" else None))
        if moment["kind"] == "invite":
            extra["invite"] = invite_view()
        elif moment.get("item"):
            new, left = bags.change(my_bag(), {moment["item"]: 1})
            if not left:
                keep("bag", new)
                extra["got"] = [bags.view(moment["item"])]
                extra["belongings"] = belongings()
    return jsonify(greeting={"speaker_id": npc_id, "text": line, "gesture": gesture, "log": entry, **extra})


# ---- "come with me": a friend asks you along, leads the way, and does it with you (app/stories.py)
def pending_invite() -> dict | None:
    i = kept("initiative", {}).get("invite")
    if not i or i.get("until", 0) <= game_clock() or i["npc"] not in town().npcs or i["place"] not in town().locations:
        return None
    return None if i.get("yes") and player_location() != i["place"] else i          # you went somewhere else instead


def invite_view() -> dict | None:
    i = pending_invite()
    if not i:
        return None
    fn = life.FUNCTIONS[i["fn"]]
    return dict(npc_id=i["npc"], name=town().npcs[i["npc"]].name, location_id=i["place"],
                place=game.place_name(town().locations[i["place"]]), icon=fn["icon"], what=stories.ASK[i["fn"]],
                going=bool(i.get("yes")))


def drop_invite() -> None:
    keep("initiative", dict(kept("initiative", {}), invite=None))


def done_together(mate: NPC, b: dict) -> None:
    """You did something with a friend: you both remember it, and it brings you closer."""
    change_affinity(mate.id, slow_bond(mate.id, 4, game_clock()))
    where = town().locations.get(b["loc"])
    remember(mate.id, {"kind": "follow", "importance": 7, "text":
                       f"We spent time together at {where.name if where else 'a nice place'}: we {life.DID[b['fn']]}. I had asked them along."})
    save_company({"npc_id": mate.id, "kind": "stop"})


@bp.post("/invite")
def answer_invite():
    """{"answer": "yes" | "no" | "start"}. yes: they lead the way there (as with "take me to..."); start: you
    have arrived, it begins, their treat; no: nothing happens, nobody minds."""
    answer = (request.get_json(silent=True) or {}).get("answer")
    settle_busy()
    if game_over():
        return dead_error()
    i = pending_invite()
    if answer not in ("yes", "no", "start"):
        return err("bad_request", "answer must be yes, no or start", 400)
    if not i:
        return err("not_found", "Nobody is waiting for an answer.", 404)
    npc = town().npcs[i["npc"]]
    if answer == "no":
        drop_invite()
        return jsonify(invite=None)
    if answer == "yes":
        take_over()
    world = snapshot()
    if player_busy():
        return busy_error()
    loc, fn = world.locations[i["place"]], dict(life.FUNCTIONS[i["fn"]], id=i["fn"])
    shut = not world.is_open(loc) or not life.in_hours(life.FN_HOURS.get(i["fn"]), world.game_time)
    if shut or npc.id not in world.npcs or world.npc_needs(npc.id).get("sick"):
        drop_invite()
        return err("closed", f"{game.place_name(loc)} has closed. Another time." if shut else f"{npc.name} is not feeling well. Another time.", 409)
    if answer == "yes":
        keep("initiative", dict(kept("initiative", {}), invite=dict(i, yes=1, until=game_clock() + 120)))
        save_company({"npc_id": npc.id, "kind": "lead", "place": loc.id, "minutes": 120})
        text = f"You go to {game.place_name(loc)} with {npc.name}."
        _go_to(loc.id)
    else:
        if not i.get("yes") or player_location() != loc.id:
            return err("bad_request", "You are not there yet.", 400)
        drop_invite()
        start_busy({"fn": i["fn"], "loc": loc.id, "minutes": fn["minutes"], "with": npc.id})
        save_company({"npc_id": npc.id, "kind": "with", "place": loc.id, "minutes": fn["minutes"] + 5, "activity": stories.TOGETHER[i["fn"]]})
        text = f"{npc.name} and you: {fn['label'].lower()}." + (f" {npc.name} pays." if life.price(fn) else "")
    entry = {"id": game.new_id("l"), "ts": game.now_iso(), "game_time": game_time(), "message_id": None,
             "type": "action", "actor_id": player_id(), "text": text}
    if g.user:
        repo().save_user(g.user)
        repo().add_logs(g.user.username, [entry])
    world = snapshot()
    x, y = player_xy(world, world.player_location)
    return jsonify(invite=invite_view(), log=[entry], company={"npc_id": npc.id, "kind": "lead" if answer == "yes" else "with", "place": loc.id},
                   changes={"player": {"location_id": world.player_location, "x": x, "y": y, "needs": needs_view(player_needs()),
                                       "points_delta": 0, "points": g.user.points if g.user else 0,
                                       "busy": busy_view(), **belongings()}, "npcs": []})


# ---------------------------------------------------------------- 4b2. blackjack at the tavern (app/cards.py)
CARD_STAY = 40                                   # game minutes your table-mates stay for, from each hand on


def _card_night() -> dict:
    """This evening at the cards: {"day", "purse": {npc: coins left}, "out": {npc: why they got up}}.
    Who got up stays away until the next evening (an evening runs from noon to noon)."""
    day = (game_clock() - 720) // game.GAME_DAY_MINUTES
    n = kept("card_night") or {}
    return n if n.get("day") == day else {"day": day, "purse": {}, "out": {}}


def _card_mates(world: game.World, loc_id: str, t: dict | None) -> list[dict]:
    """Who is in the room and would play: awake, well, not at work here, not on bad terms with you, and
    not done for the evening. Those already at the table first, then whoever you are close to.
    It is as many as there are, up to four: nobody is fetched to fill the chairs."""
    t, night = t or {}, _card_night()
    at_table = [s["id"] for s in t.get("seats", [])]
    here = [n for n in world.npcs.values() if world.npc_location(n.id) == loc_id and life.workplace(n) != loc_id
            and (world.days[n.id].anim if n.id in world.days else "") not in ("sleep", "sick") and not world.npc_needs(n.id).get("sick")
            and world.affinity.get(n.id, 0) > -10 and n.id not in night["out"]]
    here.sort(key=lambda n: (n.id not in at_table, -world.affinity.get(n.id, 0), n.id))
    return [dict(id=n.id, name=n.name, wits=cards.wits(n.id, n.occupation), temper=world.temper(n.id),
                 mood=max(40, min(80, n.mood)), purse=night["purse"].get(n.id, cards.purse(n.id, night["day"])))
            for n in here[:cards.MATES]]


def _save_cards(t: dict | None, **more) -> None:
    """The table, your coins and who stays with you, saved in one go."""
    more["cards"] = t
    if t:
        night, sat = _card_night(), {s["id"] for s in t["seats"]}
        more["card_night"] = dict(night, purse={**night["purse"], **{s["id"]: s["purse"] for s in t["seats"] if s["id"] != "you"}})
        c = {k: v for k, v in player_company().items() if v.get("kind") != "cards" or k in sat}
        for s in t["seats"]:
            if s["id"] != "you" and c.get(s["id"], {}).get("kind") in (None, "cards"):
                c[s["id"]] = {"kind": "cards", "place": t["loc"], "until": game_clock() + CARD_STAY,
                              "activity": "Playing blackjack" + (f", {abs(s['net'])} coins {'up' if s['net'] > 0 else 'down'}" if s["net"] else "")}
        more["company"] = c
    if g.user:
        g.user.world = dict(g.user.world or {}, **more)
        repo().save_user(g.user)
    else:
        for k, v in more.items():
            session["guest_" + k] = v


def _got_up(t: dict, gone: list[tuple[dict, str]]) -> None:
    """The game is over for these people (seat, why): they remember it, and like you a little better for
    the company. Whoever got up themselves does not sit down again this evening."""
    where = town().locations.get(t["loc"])
    known, npcs, night = dict(kept("card_hands", {})), town().npcs, _card_night()
    for s, why in gone:
        if s["id"] == "you" or s["id"] not in npcs or not s["n"]:
            continue
        known[s["id"]] = known.get(s["id"], 0) + s["n"]
        if why:
            night = dict(night, out={**night["out"], s["id"]: why}, purse={**night["purse"], s["id"]: s["purse"]})
        if s["n"] >= 3:
            change_affinity(s["id"], slow_bond(s["id"], min(3, 1 + s["n"] // 5), game_clock()))
            remember(s["id"], {"kind": "follow", "importance": 5,
                               "text": cards.memory_text(t, s, where.name if where else "the tavern", why)})
    keep("card_hands", known)
    keep("card_night", night)


def _leave_cards(t: dict) -> None:
    """You get up, and with you the game is over for everyone."""
    _got_up(t, [(s, "") for s in t["seats"]])
    c = {k: v for k, v in player_company().items() if v.get("kind") != "cards"}
    _save_cards(None, company=c)
    if t.get("speed") and not game_speed():          # time stood still while you played
        _clock_speed(t["speed"])


def _clock_speed(speed: float) -> None:
    _store_clock(game.set_speed(player_clock(), speed, time.time()), write=True)
    g.pop("clock", None)


@bp.post("/cards")
def play_cards():
    """The card table: {"action": "sit" | "deal" | "hit" | "stand" | "double" | "split" | "ask" | "leave"}.
    deal: "bet" (0, 2, 4 or 10 coins); ask: "npc_id", what they would do with your cards."""
    body = request.get_json(silent=True) or {}
    act, t = body.get("action"), kept("cards") or None
    if act not in ("sit", "deal", "ask", "leave", *cards.MOVES):
        return err("bad_request", "Unknown move.", 400)
    if act == "leave":                               # always possible: a round left halfway is lost
        if t:
            _leave_cards(t)
        return jsonify(table=None, clock=clock_view(), **belongings())
    settle_busy()
    if game_over():
        return dead_error()
    take_over()
    if player_busy():
        return busy_error()
    here = town().locations.get(player_location())
    if here is None or here.type != "tavern":
        return err("bad_request", "The card table is in the tavern.", 400)
    if t and t["loc"] != here.id:                    # you got up from the last one without a word
        _leave_cards(t)
        t = None
    events = []
    if act in ("sit", "deal") and not (t and t["phase"] == "play"):
        world = snapshot()
        shut = not world.is_open(here)
        if shut:
            return err("closed", f"{here.name} is closing. No more cards tonight.", 409)
        mates = _card_mates(world, here.id, t)
        dealer = next((n.id for n in world.npcs.values() if life.workplace(n) == here.id
                       and world.npc_location(n.id) == here.id and world.npc_anim(n.id) != "sleep"), None)
        new = t is None
        if new:
            t = cards.new_table(here.id, dealer, mates, secrets.randbelow(10 ** 9))
            t["speed"] = game_speed()                # the clock stands still at the card table
            _clock_speed(0)
            came = [m["id"] for m in mates]
        else:
            t["dealer_id"] = dealer
            came, went = cards.set_mates(t, mates)
            events += [dict(t="went", who=i, name=world.npcs[i].name if i in world.npcs else "Someone") for i in went]
        events += [dict(t="came", who=i) for i in came]
        if came:
            s = next(s for s in t["seats"] if s["id"] == came[0])
            events.append(dict(t="say", who=s["id"], text=cards.say(s["temper"], "hello", s["id"], game_clock() // 1440)))
        _save_cards(t)
    if t is None:
        return err("bad_request", "Sit down at the table first.", 400)
    play, coins = cards.Play(t), my_money()
    if act == "deal":
        bet = body.get("bet")
        if t["phase"] != "bet":
            return err("bad_request", "This round is not over yet.", 409)
        if type(bet) is not int or bet not in cards.BETS:
            return err("bad_request", "bet must be 0, 2, 4 or 10", 400)
        if bet > coins:
            return err("bad_request", "You don't have that many coins. You can always play for matchsticks.", 409)
        coins -= bet
        play.deal(bet, secrets.randbelow(10 ** 9))
    elif act in cards.MOVES or act == "ask":
        if t["phase"] != "play" or t["turn"] is None:
            return err("bad_request", "It is not your turn.", 409)
        hand = t["hands"][t["turn"]]
        can = cards.view(t, coins, {})["can"]
        if act == "ask":
            s = next((s for s in t["seats"] if s["id"] == body.get("npc_id") and s["id"] != "you"), None)
            if s is None:
                return err("not_found", "They are not at the table.", 404)
            if s["temper"] == "grumpy" and player_affinity().get(s["id"], 0) < 8:
                text = cards.say(s["temper"], "no")  # not for a stranger
            else:
                seen, up = cards.seen_cards(t), cards.value(t["dealer"][0])
                rng = random.Random(f"{t['seed']}:{t['pos']}:{s['id']}")      # asked twice: the same answer
                what = cards.choose(s["wits"], s["temper"], s["id"], hand["cards"], up, can, seen, rng)
                text = cards.reason(s["wits"], s["id"], what, hand["cards"], up, seen)
            return jsonify(table=dict(cards.view(t, coins, kept("card_hands", {})), gone=sorted(_card_night()["out"])),
                           events=[dict(t="say", who=s["id"], text=text)], **belongings())
        if act not in can:
            return err("bad_request", "You can't do that with this hand.", 409)
        if act in ("double", "split"):
            coins -= hand["bet"]
        play.move(t["turn"], act)
        play.go_on()
    if act != "sit":
        if t["phase"] == "bet":                      # the round is over: it pays out, and it was fun
            coins += cards.back(t)
            needs = player_needs()
            mates = len(t["seats"]) - 1
            save_player_needs(dict(needs, fun=min(100, needs["fun"] + 2),
                                   social=min(100, needs["social"] + (2 if mates else 0))))
            gone = play.farewells()                  # some have had enough; others in the room take their chairs
            if gone:
                _got_up(t, gone)
                came, _ = cards.set_mates(t, _card_mates(snapshot(), here.id, t))
                for i in came:
                    s = next(s for s in t["seats"] if s["id"] == i)
                    play.events += [dict(t="came", who=i, name=s["name"]),
                                    dict(t="say", who=i, text=cards.say(s["temper"], "join", i, t["n"]))]
        _save_cards(t, money=coins)
    known = dict(kept("card_hands", {}))
    for s in t["seats"]:
        known[s["id"]] = known.get(s["id"], 0) + s["n"]
    return jsonify(table=dict(cards.view(t, coins, known), gone=sorted(_card_night()["out"])),
                   events=events + play.events, needs=needs_view(player_needs()),
                   clock=clock_view(), **belongings())


def _go_to(loc_id: str) -> None:
    if g.user:
        g.user.current_location = loc_id
        repo().save_user(g.user)
    else:
        session["guest_loc"] = loc_id


# ---------------------------------------------------------------- 4c. the town lives on: chats, gossip, thoughts
def player_name() -> str:
    return g.user.display_name if g.user else "the newcomer"


def settle_town() -> None:
    """Once per game day: play out yesterday's meetings nobody watched (people who met chat,
    friendships grow or sour, news about the player travels), and everyone who had something
    happen with the player thinks it over before sleeping (a "thought" memory). Rules only:
    no model calls, so it is quick and free. Catches up at most two days."""
    st = social_state()
    clock = game_clock()
    today = clock // game.GAME_DAY_MINUTES + 1
    done = st.get("day", 0)
    if done >= today - 1:
        return
    st["day"] = today - 1
    if done == 0 and today <= 2:                     # a new game: nothing to look back on yet
        save_social(st)
        return
    t = town()
    npcs = dict(t.npcs)
    if done:
        time_heals(npcs, today - 1 - done)
        love_nights(npcs, today - 1 - done, today)
    mems = player_memories()
    bonds = dict(st.get("bonds", {}))
    for d in range(max(done + 1, today - 2), today):
        world = snapshot()
        positions = []
        for minute in social.SAMPLE_TIMES:
            days = life.simulate_day(npcs, dict(t.locations), d - 1, minute, low=kept("low_days", {}).get(str(d - 1), []))
            positions.append({n: v.location for n, v in days.items() if v.anim != "sleep"})
        rng = random.Random(f"{player_id()}:{d}")
        for a, b in social.meetings(world, positions, rng):
            plan = social.plan_chat(world, a, b, bonds, mems, rng, player_name())
            k = social.key(a, b)
            bonds[k] = bonds.get(k, 0) + plan["bond"]
            world.bonds = bonds
            if plan["heard"]:
                h = plan["heard"]
                mems = memory.add(mems, b, d, "20:00", h, guest=not g.user, clock=(d - 1) * 1440 + 1200)
                change_affinity(b, social.gossip_affinity(world, b, a, h["tone"], bonds))
        if g.user:                                       # what goes on between them (app/stories.py)
            st["bonds"] = world.bonds = bonds
            world.love, world.notes = my_love(), player_notes()
            for n, about, text, imp in stories.live(world, st, d, rng):
                mems = memory.add(mems, n, d, "21:00", {"kind": "chat", "about": about, "text": text, "importance": imp},
                                  clock=(d - 1) * 1440 + 1260)
            bonds = world.bonds = st["bonds"]
        if g.user:                                       # what they did together that day (app/together.py)
            low = kept("low_days", {}).get(str(d - 1), [])
            for n, about, at, text, imp, warmer in together.memories(npcs, dict(t.locations), d, low, world.temper, bonds, world):
                mems = memory.add(mems, n, d, at, {"kind": "chat", "about": about, "text": text, "importance": imp},
                                  clock=(d - 1) * 1440 + life._hm(at))
                if warmer and n < about:
                    bonds[social.key(n, about)] = bonds.get(social.key(n, about), 0) + warmer
        for n in npcs:                                   # thinking it over before sleep
            thought = memory.reflect(mems, n, d, world.affinity.get(n, 0), world.temper(n), player_name())
            if thought:
                mems = memory.add(mems, n, d, "22:00", thought, guest=not g.user, clock=(d - 1) * 1440 + 1320)
    st["bonds"] = bonds
    save_social(st)
    save_memories(mems)


def time_heals(npcs: dict, nights: int) -> None:
    """A night's sleep: moods drift back to how someone usually is (a hurt or a joy fades by a third a
    day; before, an insulted person stayed miserable for good, until it killed them). Grudges soften
    by a point a day, and a friendship you do nothing for cools by one, down to 30.
    An evening out does whoever was low some good."""
    moods = player_moods()
    went = kept("low_days", {}).get(str(game_clock() // game.GAME_DAY_MINUTES - 1), [])
    for i, mood in list(moods.items()):
        if i in npcs:
            base = npcs[i].mood
            moods[i] = round(base + (mood - base) * 0.67 ** nights)
            if i in went and moods[i] < base:
                moods[i] = min(base, moods[i] + 8)
    if g.user:
        g.user.moods = moods
        repo().save_user(g.user)
    else:
        session["guest_moods"] = moods
    recent = kept("bond_today" if g.user else "bond", {})
    for i, a in player_affinity().items():
        if i not in npcs or i in recent.get("gain", {}):
            continue
        if a < 0:
            change_affinity(i, min(nights, -a))
        elif a > 30:
            change_affinity(i, -min(nights, a - 30))


CHAT_EVERY = 45          # real seconds between two chats the player overhears


@bp.post("/chatter")
def chatter():
    """Two townspeople who are with the player talk to each other (the page asks every few
    seconds). Friends chat, rivals snipe or quarrel (someone may storm off), and news about the
    player is passed on. A saved game with a model brain gets the lines written by the model; the
    rules decide what happens. Returns {"chat": {"a", "b", "kind", "lines", "storm"}} or null."""
    body = request.get_json(silent=True) or {}
    if game_over():
        return jsonify(chat=None)
    now = time.time()
    if now - session.get("last_chat_at", 0) < CHAT_EVERY:
        return jsonify(chat=None)
    settle_town()
    world = snapshot()
    placed = world                                       # where people are, before "beside you" moves them to you
    nearby = body.get("nearby") or []
    if isinstance(nearby, list):
        world = replace(world, met=frozenset(str(i) for i in nearby[:MAX_NEARBY] if str(i) in world.npcs))
    st, clock = social_state(), game_clock()
    # two people talk only when they are together: both in the room the player is in, or both
    # beside the player on the street (out of a door, the player still "belongs" to the place they
    # left, so its people are not with them: the page says "inside": false)
    coming = on_their_way(body)
    ok = lambda n: n not in coming and world.npc_anim(n) != "sleep" and not world.npc_needs(n).get("sick")
    inside = body.get("inside", True) is not False
    groups = [sorted(n for n in world.npcs if ok(n) and n not in world.met
                     and placed.npc_location(n) == world.player_location)
              if inside else [], sorted(n for n in world.met if ok(n))]
    chatted = st.get("chatted", {})
    pairs = list(dict.fromkeys((a, b) for here in groups for i, a in enumerate(here) for b in here[i + 1:]
                               if clock - chatted.get(social.key(a, b), -10 ** 9) >= social.PAIR_GAP))
    if not pairs:
        return jsonify(chat=None)
    session["last_chat_at"] = now
    rng = random.Random(f"{player_id()}:{clock}:{now}")
    close = [p for p in pairs if any({s["a"], s["b"]} == set(p) for s in stories.active(st))]
    a, b = rng.choice(close or pairs)                    # people with a story of their own first
    if rng.random() < 0.5:
        a, b = b, a
    bonds = dict(st.get("bonds", {}))
    mems = player_memories()
    plan = social.plan_chat(world, a, b, bonds, mems, rng, player_name())
    talker = ai_brain()
    if hasattr(talker, "chatter"):
        with thinking():
            plan["lines"] = talker.chatter(world, a, b, plan, mems, player_name())
        st, mems, clock = social_state(), player_memories(), game_clock()
        bonds = dict(st.get("bonds", {}))
    k = social.key(a, b)
    bonds[k] = bonds.get(k, 0) + plan["bond"]
    st["bonds"] = bonds
    st.setdefault("chatted", {})[k] = clock
    if plan["storm"]:
        other = b if plan["storm"] == a else a
        st.setdefault("stormed", {})[plan["storm"]] = {"until": clock + social.STORM_OFF, "from": other}
    save_social(st)
    day, hhmm = clock // game.GAME_DAY_MINUTES + 1, game.fmt_hhmm(clock % game.GAME_DAY_MINUTES)
    na, nb = world.npcs[a].name, world.npcs[b].name
    big = plan["kind"] in ("quarrel", "makeup")
    what = {"quarrel": "had a row with", "makeup": "made up with", "gossip": "gossiped with", "chat": "chatted with"}[plan["kind"]]
    said = {ln["speaker"]: memory._q(ln["text"], 100) for ln in plan["lines"]}     # what they remember of it: the other's words
    for x, y, name in ((a, b, nb), (b, a, na)):
        mems = memory.add(mems, x, day, hhmm, {"kind": "chat", "about": y, "importance": 5 if big else 2,
                          "text": f"I {what} {name}." + (f' {name} said: "{said[y]}"' if said.get(y) else "")},
                          guest=not g.user, clock=clock)
    if plan["heard"]:
        mems = memory.add(mems, b, day, hhmm, plan["heard"], guest=not g.user, clock=clock)
        world.bonds = bonds
        change_affinity(b, social.gossip_affinity(world, b, a, plan["heard"]["tone"], bonds))
    save_memories(mems)
    names = {n.id: n.name for n in world.npcs.values()}
    entries = [{"id": game.new_id("l"), "ts": game.now_iso(), "game_time": world.game_time, "type": "npc_chat",
                "actor_id": ln["speaker"], "text": f"{names[ln['speaker']]}: {ln['text']}", "message_id": ""}
               for ln in plan["lines"]]
    if g.user:
        repo().add_logs(g.user.username, entries)
    else:
        session["guest_logs"] = (session.get("guest_logs", []) + entries)[-MAX_GUEST_LOGS:]
    return jsonify(chat={"a": a, "b": b, "kind": plan["kind"], "lines": plan["lines"], "storm": plan["storm"],
                         "log": entries})


# ---------------------------------------------------------------- 5. logs
@bp.get("/logs")
def logs():
    limit = request.args.get("limit", 50, type=int)
    if not 1 <= limit <= 200:
        return err("bad_request", "limit must be between 1 and 200", 400)
    before = request.args.get("before") or None
    if g.user:
        rows = repo().list_logs(g.user.username, limit + 1, before)
    else:
        player_id()
        rows = sorted(session.get("guest_logs", []), key=lambda e: e["id"], reverse=True)
        if before:
            rows = [e for e in rows if e["id"] < before]
        rows = rows[:limit + 1]
    more = len(rows) > limit
    rows = rows[:limit]
    return jsonify(entries=rows, next_before=rows[-1]["id"] if more and rows else None)


# ---------------------------------------------------------------- 6. change the map
@bp.post("/player/move")
def player_move():
    body = request.get_json(silent=True) or {}
    settle_busy()
    if game_over():
        return dead_error()
    take_over()
    world = snapshot()
    if player_busy():
        return busy_error()
    if body.get("location_id") in town().ruins:
        return err("ruined", "It collapsed: only ruins are left there.", 409)
    try:
        action = game.validate_action(
            {"type": "move", "params": {"location_id": body.get("location_id")}}, world)
    except game.InvalidAction as e:
        return err("bad_request", str(e), 400)
    dest = action["params"]["location_id"]
    shut = game.door_shut(world, dest)
    if shut:
        return err("closed", shut, 409)
    if world.is_full(dest):
        return err("full", f"{world.locations[dest].name} is full right now. Try again later.", 409)
    if g.user:
        g.user.current_location = dest
        repo().save_user(g.user)
        version = repo().bump_version("world_version")
    else:
        player_id()
        session["guest_loc"] = dest
        version = repo().get_versions()["world_version"]
    x, y = player_xy(world, dest)
    return jsonify(changes={"player": {"location_id": dest, "x": x, "y": y, "points_delta": 0},
                            "npcs": []},
                   world_version=version)


@bp.post("/player/use")
def player_use():
    """A building's button ("Eat a meal", "See the doctor"): walk there and use it.
    Same result as typing it, but no typing and no guest message used."""
    body = request.get_json(silent=True) or {}
    return _do({"type": "use", "params": {"location_id": body.get("location_id"), "function": body.get("function")}})


@bp.post("/player/item")
def player_item():
    """Eat, drink, read or play with something from your backpack: {"item": id}."""
    return _do({"type": "use_item", "params": {"item": (request.get_json(silent=True) or {}).get("item")}})


@bp.post("/player/buy")
def player_buy():
    """Buy something to take along: {"location_id": shop, "item": id}."""
    body = request.get_json(silent=True) or {}
    return _do({"type": "buy", "params": {"location_id": body.get("location_id"), "item": body.get("item")}})


@bp.post("/player/auto")
def player_auto():
    """Should your character look after themselves while you do nothing? {"on": true | false}"""
    on = (request.get_json(silent=True) or {}).get("on")
    if not isinstance(on, bool):
        return err("bad_request", "on must be true or false", 400)
    if not on:
        settle_busy()
        take_over()
    keep("auto", on)
    return jsonify(auto=on, busy=busy_view(), needs=needs_view(player_needs()))


def _do(raw: dict):
    """A button instead of a sentence: check the action, do it, save it."""
    settle_busy()
    if game_over():
        return dead_error()
    take_over()
    world = snapshot()
    if player_busy():
        return busy_error()
    if raw["type"] == "buy" and raw["params"].get("item") not in bags.ITEMS or \
            raw["type"] == "use_item" and raw["params"].get("item") not in bags.ITEMS:
        return err("bad_request", f"No such thing: {raw['params'].get('item')}", 400)
    try:
        action = game.validate_action(raw, world)
    except game.InvalidAction as e:
        return err("bad_request", str(e), 400)
    outcome = game.resolve(action, world)
    settle_extras(outcome, world.npcs)
    names = {n.id: n.name for n in world.npcs.values()}
    logs = game.log_entries("", player_id(), action, outcome, world, game.new_id("m"), names)[1:]
    if outcome.player_needs is not None:
        save_player_needs(outcome.player_needs)
    if outcome.busy:
        start_busy(outcome.busy)
    if outcome.company:                              # the doctor comes over
        save_company(outcome.company)
    for ch in outcome.npc_changes:
        change_affinity(ch["id"], slow_bond(ch["id"], ch["affinity_delta"], game_clock()))
    if g.user:
        g.user.points = max(0, g.user.points + outcome.points_delta)
        g.user.current_location = outcome.player_location
        repo().save_user(g.user)
        repo().add_logs(g.user.username, logs)
        version = repo().bump_version("world_version")
    else:
        session["guest_loc"] = outcome.player_location
        session["guest_logs"] = (session.get("guest_logs", []) + logs)[-MAX_GUEST_LOGS:]
        version = repo().get_versions()["world_version"]
    x, y = player_xy(world, outcome.player_location)
    return jsonify(changes={"player": {"location_id": outcome.player_location, "x": x, "y": y,
                                       "points_delta": outcome.points_delta,
                                       "points": g.user.points if g.user else 0,
                                       "needs": needs_view(player_needs()), "busy": busy_view(), **belongings()},
                            "npcs": []},
                   got=[bags.view(i) for i, n in outcome.items.items() if n > 0], did=bool(outcome.busy or outcome.items),
                   reply=outcome.reply, log=logs, world_version=version)


@bp.post("/player/stop")
def player_stop():
    """Stop what you are doing before it is done (get up early, leave the film): you keep the part you
    did. Someone who passed out can't."""
    if game_over():
        return dead_error()
    b = player_busy()
    if not b:
        return err("bad_request", "You are not doing anything.", 400)
    if b["fn"] == "pass_out":
        return err("busy", "You passed out. You will come round in a while.", 409)
    entry = _stop_busy(b)
    return jsonify(needs=needs_view(player_needs()), busy=None, log=[entry], **belongings())


# ---------------------------------------------------------------- 7. your own clock and save
@bp.post("/new_game")
def new_game():
    """Start over: a fresh save (Day 1, 08:00, full health). Used after game over."""
    now = time.time()
    if g.user:
        u = g.user
        u.needs, u.needs_t, u.notes, u.moods, u.busy, u.world = {}, 0, {}, {}, {}, {}   # the starting town again
        u.clock = game.new_clock(now, current_app.config["GAME_SPEED"])
        u.current_location, u.points, u.saved_at = "player_home", 0, game.now_iso()
        repo().save_user(u)
        me = player_id()
        for r in repo().list_relationships():
            if r.to_id == me and r.affinity:
                repo().save_relationship(Relationship(r.from_id, r.to_id, 0))
        repo().clear_logs(u.username)
    else:
        for k in ("guest_needs", "guest_needs_t", "guest_notes", "guest_moods", "guest_busy",
                  "guest_aff", "guest_logs", "guest_loc", "guest_parties", "guest_today_with", "guest_company",
                  "guest_fed", "guest_bond", "guest_money", "guest_bag", "guest_love", "guest_wedding", "guest_news", "guest_cards", "guest_card_hands", "guest_card_night", "guest_low_days"):
            session.pop(k, None)
        session["guest_clock"] = game.new_clock(now, current_app.config["GAME_SPEED"])
    g.pop("clock", None)
    g.pop("settled", None)
    return jsonify(me_dict())


@bp.post("/clock")
def set_clock():
    """Speed up, slow down or pause time in this player's world: {"speed": 0 | 0.5 | 1 | 2 | 5 | 20}."""
    body = request.get_json(silent=True) or {}
    speed = body.get("speed")
    if isinstance(speed, bool) or not isinstance(speed, (int, float)) or speed not in game.SPEEDS:
        return err("bad_request", f"speed must be one of {list(game.SPEEDS)}", 400)
    _clock_speed(speed)
    return jsonify(clock_view())


@bp.post("/save")
def save_game():
    """Save this player's world to the cloud now. The page also calls it when you leave,
    so the clock stops exactly there. Everything else is already saved after each action."""
    if not g.user:
        player_clock()
        return err("login_required", "Log in to keep your save in the cloud.", 401)
    c = player_clock()
    g.user.clock = dict(c, seen=time.time())
    g.user.saved_at = game.now_iso()
    repo().save_user(g.user)
    return jsonify(saved_at=g.user.saved_at, **clock_view())


@bp.patch("/map/objects/<obj_id>")
def patch_object(obj_id: str):
    """Show / hide a building (any player), or move it (admins). Only in this player's own town:
    it is saved in their save, like everything else they change. Nobody else's town changes."""
    if not g.user:
        return err("login_required", "Log in first: the change is kept in your own saved town.", 401)
    body = request.get_json(silent=True) or {}
    if ("x" in body or "y" in body) and not is_admin():
        return err("forbidden", "Only admins can move buildings", 403)
    t = town()
    loc = next((l for l in t.map_locations if l.id == obj_id), None)
    if loc is None:
        return err("not_found", f"No such map object: {obj_id}", 404)
    if "visible" in body and not isinstance(body["visible"], bool):
        return err("bad_request", "visible must be true or false", 400)
    W, H = t.settings.get("width", 2000), t.settings.get("height", 1300)
    for key, lo, hi in (("x", -W, 2 * W), ("y", -H, 2 * H)):
        if key in body:
            v = body[key]
            if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
                return err("bad_request", f"{key} must be an integer from {lo} to {hi}", 400)
    w = my_world()
    if "visible" in body:
        godworld.hide(w, t, obj_id, body["visible"])
    if "x" in body or "y" in body:
        godworld.move(w, t, obj_id, body.get("x", loc.x), body.get("y", loc.y))
    _save_world(w)
    obj = next(l for l in town().map_locations if l.id == obj_id)
    return jsonify(object=obj.to_dict(), version=map_version())


def _save_world(w: dict) -> None:
    w["rev"] += 1
    g.user.world = w
    repo().save_user(g.user)
    g.pop("town", None)


# ---------------------------------------------------------------- 9. god mode
@bp.post("/god")
def god_command():
    """The god box: {"text": "..."} -> people die or come back, buildings collapse or go up,
    roads grow, newcomers move in. Only in this player's own saved town."""
    if not g.user:
        return err("login_required", "God mode changes your own saved town: log in first.", 401)
    body = request.get_json(silent=True) or {}
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        return err("bad_request", "text is required", 400)
    text = text.strip()
    if len(text) > MAX_TEXT:
        return err("bad_request", f"text is at most {MAX_TEXT} characters", 400)
    r, w, t = repo(), my_world(), town()
    names = {l.id: l.name for l in t.map_locations}
    facts = god.Facts(npcs={i: n.name for i, n in t.npcs.items()}, dead={d["id"]: d["name"] for d in w["dead"]},
                      places={i: l.name for i, l in t.locations.items()}, ruins={i: names[i] for i in t.ruins},
                      types={l.id: l.type for l in t.map_locations})
    retriever = current_app.extensions.get("god_rag")
    if retriever:                                      # grounded prompt: who works where, whose house is whose
        facts.about = god.describe(list(t.npcs.values()), t.map_locations)
    thinker = ai_brain()
    with thinking():
        plan = god.decide(text, facts, thinker, retriever)
    w, t = my_world(), town()
    clock = game_clock()
    day, hhmm = clock // game.GAME_DAY_MINUTES, game.fmt_hhmm(clock % game.GAME_DAY_MINUTES)
    base_locs, base_npcs, settings = r.list_locations(), r.list_npcs(), r.get_map_settings()
    lines, done, moved_in = [], 0, {}
    if plan.flag != "ok":
        lines.append(("error", "The heavens stay silent. (God mode only changes your town.)"))
    elif not plan.actions and plan.note:
        lines.append(("error", plan.note))
    elif not plan.actions:
        lines.append(("error", "Nothing happens. Try: \"Bob dies\", \"the library collapses\", "
                               "\"grow a road to the left\", \"build 3 houses there\", "
                               "\"a hairdresser named Lily moves in\"."))
    for a in plan.actions:
        v = godworld.view(w, base_locs, base_npcs, settings)       # each step sees the ones before it
        try:
            kind = a["type"]
            if kind == "kill":
                line = _lay_to_rest(w, a["npc_id"], day, hhmm)
            elif kind == "revive":
                line = godworld.revive(w, a["npc_id"])
                w["funerals"] = [f for f in w.get("funerals", []) if f["id"] != a["npc_id"]]
            elif kind == "collapse":
                line = godworld.collapse(w, v, a["location_id"], player_location())
            elif kind == "festival":
                f = festivals.held(a["festival_id"], day + 1, clock % game.GAME_DAY_MINUTES, v.locations, a.get("location_id"))
                if not f:
                    raise godworld.GodError("There is nowhere to hold it.")
                w["festival_now"] = {"id": f["id"], "day": day + 1, "from": f["from"], "venue": f["venue"]}
                line = f"{f['icon']} {f['name']} starts now at {v.locations[f['venue']].name}, until {f['to']}. Everyone is on their way."
            elif kind == "routine":
                line = godworld.set_plan(w, v, a["npc_id"], a["time"], a["location_id"], a.get("activity"))
            elif kind == "road":
                line = godworld.grow_road(w, v, a.get("side"), a.get("heading"), a.get("length") or "normal",
                                          a.get("shape") or "gentle", a.get("width") or "normal",
                                          a.get("surface") or "cobble", a.get("from_id"), a.get("to_id"))
            elif kind == "expand":
                line = godworld.expand(w, v, a.get("heading"), a.get("count") or 2)
            elif kind == "build":
                ruin = a.get("on_ruin")
                btype = a.get("building_type") or next((l.type for l in v.map_locations if l.id == ruin), "house")
                line = godworld.build(w, v, base_locs, btype, a.get("count", 1), a.get("side"), ruin, a.get("name"),
                                      fresh=bool(a.get("fresh")))
            else:
                line = godworld.spawn(w, v, base_locs, base_npcs, a.get("name"), a.get("occupation"),
                                      a.get("personality"), a.get("temper") or godworld.temper_from(a.get("personality") or ""), a.get("gender"))
                new = w["npcs"][-1]                       # their first memory here
                home = next((l["name"] for l in w["locations"] if l["id"] == new["home"]), None)
                moved_in[new["id"]] = f"I moved to this town today{', into my own house' if home else ''}. I don't know anybody here yet."
            lines.append(("god", line))
            done += 1
        except godworld.GodError as e:
            lines.append(("error", str(e)))
    if plan.actions and plan.note:                        # most of it was done; this one thing the town has not got
        lines.append(("error", plan.note))
    if done:
        _save_world(w)
    for i, words in moved_in.items():
        remember(i, {"kind": "chat", "importance": 7, "about": i, "text": words})
    entries = [{"id": game.new_id("l"), "ts": game.now_iso(), "game_time": hhmm, "message_id": None,
                "type": "god_command", "actor_id": player_id(), "text": text}]
    entries += [{"id": game.new_id("l"), "ts": game.now_iso(), "game_time": hhmm, "message_id": None,
                 "type": kind, "actor_id": "god", "text": line} for kind, line in lines]
    r.add_logs(g.user.username, entries)
    return jsonify(log=entries, changed=bool(done), source=plan.source, map_version=map_version())
