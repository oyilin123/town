"""What each townsperson remembers: their long-term memory, which fades like a person's.

Every message that involves someone leaves a short note in THEIR memory, from their point of
view ("They gave me maple syrup.", "They hugged me."), and so do chats with other townspeople
and the gossip they hear (app/social.py). The notes live in the player's save
(user.world["memories"]; a guest keeps a few in the session).

How it fades (all in game minutes; a game day is 1440):
  * every note has an IMPORTANCE from 1 (small talk) to 10 (a life-changing moment);
  * its CLARITY falls from 1 with the time since it was last recalled: half-life
    HALF_LIFE * importance ** 1.5 (importance 2: about 2 days, 5: 8 days, 7: 13 days);
  * notes of importance CORE (8) or more never fade: a grudge, a rescue, a confession;
  * a note whose clarity falls under FORGET is forgotten for good;
  * recalling a note (it reaches the prompt and they talk about it) makes it clear again,
    and a little more important: what is retold is remembered.
Recall is a matter of chance: the clearer and the more important, the likelier it comes to
mind, and a faint one comes back as "vaguely". So people forget small things, misremember
nothing they never knew, and never forget what really mattered.
"""
from __future__ import annotations

import math
import random
import re

MAX_NOTES = 60          # per person, in a saved game (after forgetting)
GUEST_NOTES = 2         # a guest's notes ride in the session cookie: keep them few and short
MAX_TEXT = 160
HALF_LIFE = 1440 * 0.7  # game minutes; times importance ** 1.5
CORE = 8                # this important or more: never forgotten
FORGET = 0.04           # clarity under this: gone
VAGUE = 0.35            # clarity under this: only vaguely remembered
RECALL = 10             # notes that come to mind at most, per person and moment

# how much a kind of moment matters, 1-10
IMPORTANCE = {"greet": 1, "talk": 2, "gesture": 2, "chat": 2, "refused": 3, "heard": 3, "plan": 4,
              "come": 4, "follow": 5, "party": 5, "gift": 5, "hug": 6, "thought": 6, "festival": 5,
              "grudge": 8, "love": 5, "love_yes": 9, "heartbreak": 9}


def importance(kind: str, mood_delta: int = 0) -> int:
    """A note's importance: its kind, raised by a strong feeling."""
    return max(1, min(10, IMPORTANCE.get(kind, 2) + (2 if abs(mood_delta) >= 4 else 1 if abs(mood_delta) >= 2 else 0)))


def _q(s: str, n: int = 80) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _at(r: dict) -> int:
    """A note's time as a game clock (minutes since the start)."""
    h, m = (r.get("t") or "0:0").split(":")
    return (max(1, r.get("d") or 1) - 1) * 24 * 60 + int(h) * 60 + int(m)


def when(r: dict, clock: int) -> str:
    """When a note is from, as people say it: "today at 12:30", "yesterday at 18:30", "3 days ago"."""
    ago = clock // 1440 - _at(r) // 1440
    return (f"today at {r.get('t')}" if ago <= 0 else f"yesterday at {r.get('t')}" if ago == 1 else f"{ago} days ago")


def _imp(r: dict) -> int:
    return r.get("m") or IMPORTANCE.get(r.get("k"), 2)


def clarity(r: dict, clock: int) -> float:
    """How clearly they remember it now, 0..1."""
    imp = _imp(r)
    if imp >= CORE:
        return 1.0
    since = max(0, clock - r.get("r", _at(r)))
    return 0.5 ** (since / (HALF_LIFE * imp ** 1.5))


def note_for(action: dict, outcome, text: str, place: str) -> dict | None:
    """The note the person the player dealt with keeps, or None (nobody involved, or nothing
    happened between them)."""
    kind, npc = action["type"], action.get("target_id")
    if not npc or kind in ("move", "use", "ignore", "describe"):
        return None
    if outcome.reply is None and kind not in ("hold_grudge", "come_here", "stop_follow"):
        return None                                            # they weren't there: nothing happened
    said = _q(outcome.reply["text"]) if outcome.reply else ""
    p = action.get("params", {})
    if kind == "gift":
        k, t = "gift", f'They gave me {p.get("item", "a present")} at {place}.'
    elif kind == "hold_grudge":
        k, t = "grudge", f'They were rude to me: "{_q(text)}"'
    elif kind == "invite_party":
        k, t = "party", f'They invited me to a party at {p.get("location_id", place)}.'
    elif kind == "follow":
        k, t = ("follow", "I agreed to walk around with them.") if outcome.company else \
            ("refused", "They asked me to come along; I said no.")
    elif kind == "come_here":
        k, t = ("come", "They called me over and I went.") if outcome.company else \
            ("refused", "They called me over; I didn't go.")
    elif kind == "stop_follow":
        k, t = "talk", "We stopped walking together."
    elif kind == "gesture":
        g = p.get("gesture", "")
        if g == "hug":
            k, t = ("hug", "They hugged me.") if outcome.gesture == "hug" else ("refused", "They tried to hug me; too soon.")
        else:
            k, t = "gesture", f"They did this towards me: {g.replace('_', ' ')}."
    elif kind == "lead":
        k, t = ("follow", f'I showed them the way to {p.get("location_id", "a place")}.') if outcome.company else \
            ("refused", "They asked me to take them somewhere; I said no.")
    elif kind == "flirt":
        k, t = ("love", "They flirted with me and I liked it.") if (outcome.love or {}).get("romance", 0) > 0 else \
            ("talk", "They flirted with me.")
    elif kind == "ask_out":
        k, t = ("love_yes", "They asked me out and I said yes: we are a couple.") if outcome.love else \
            ("refused", "They asked me out; I said no.")
    elif kind == "propose":
        k, t = ("love_yes", "They proposed to me and I said yes!") if outcome.love else ("refused", "They proposed; I said no.")
    elif kind == "break_up":
        k, t = ("heartbreak", "They broke up with me.") if outcome.love else ("talk", "They spoke of breaking up.")
    elif kind == "ask_food":
        k, t = ("talk", f"They asked me for food and I gave them {' and '.join(i.replace('_', ' ') for i in outcome.items)}.") \
            if outcome.items else ("talk", "They asked me for food; I said no.")
    elif kind == "suggest_plan":
        k, t = "plan", f'They suggested: "{_q(text)}"' + (" I took it up." if outcome.plan else " I said no.")
    elif kind == "write_background":
        return None
    else:
        k, t = "talk", f'They said: "{_q(text)}"'
    if said:
        t += f' I said: "{said}"'
    note = {"npc": npc, "kind": k, "item": p.get("item", ""), "text": t[:MAX_TEXT]}
    from . import stories
    if k == "talk" and t.startswith("They said") and stories.about_me(text):
        note.update(me=1, importance=6)                        # it matters to them: kept for weeks
    return note


def add(store: dict, npc_id: str, day: int, time: str, note: dict, guest: bool = False,
        clock: int | None = None) -> dict:
    """Store one note (a copy of store is returned). Faded notes are forgotten here; when there
    are still too many, the faintest, least important ones go first. Core memories stay."""
    store = {k: list(v) for k, v in (store or {}).items()}
    row = {"d": day, "t": time, "k": note["kind"], "x": note["text"][: 100 if guest else MAX_TEXT],
           "m": note.get("importance") or importance(note["kind"], note.get("mood_delta", 0))}
    if note.get("me"):                         # the player told something about themselves (app/stories.py)
        row["me"] = 1
    if note.get("item"):
        row["i"] = note["item"][:40]
    if note.get("about"):
        row["a"] = note["about"]                 # who it is about, when not the player
    if clock is None:
        h, m = (time or "0:0").split(":")
        clock = (max(1, day) - 1) * 1440 + int(h) * 60 + int(m)
    notes = [r for r in store.get(npc_id, []) if clarity(r, clock) >= FORGET] + [row]
    limit = GUEST_NOTES if guest else MAX_NOTES
    if len(notes) > limit:
        keep = sorted(range(len(notes) - 1), key=lambda i: (_imp(notes[i]) >= CORE,
                      clarity(notes[i], clock) * _imp(notes[i]), i), reverse=True)[: limit - 1]
        notes = [notes[i] for i in sorted(keep)] + [row]
    store[npc_id] = notes
    return store


def recall(store: dict, npc_id: str, clock: int, about: str = "", seed: str = "",
           limit: int = RECALL) -> tuple[list[str], list[int]]:
    """What comes to their mind now: (lines for the prompt, indexes of the notes recalled).
    Core memories always come back; others by chance, the clearer and the more important the
    likelier, plus a nudge for notes that share words with what is being talked about."""
    notes = (store or {}).get(npc_id, [])
    rng = random.Random(f"{seed}|{npc_id}|{clock}")
    words = {w for w in about.lower().split() if len(w) > 3}
    picked = []
    for i, r in enumerate(notes):
        c, imp = clarity(r, clock), _imp(r)
        if c < FORGET:
            continue
        rel = 0.3 if words and words & set(r["x"].lower().split()) else 0.0
        chance = 1.0 if imp >= CORE else min(1.0, c * (0.45 + imp / 12) + rel)
        if rng.random() < chance:
            picked.append((imp * c + rel * 5, i))
    recent = set(range(max(0, len(notes) - 2), len(notes)))   # what just happened is on their mind
    for i in recent:
        if all(i != j for _, j in picked) and clarity(notes[i], clock) >= FORGET:
            picked.append((99, i))
    chosen = sorted(i for _, i in sorted(picked, reverse=True)[:limit])
    out = []
    for i in chosen:
        r = notes[i]
        c = clarity(r, clock)
        tag = " (vaguely remembered)" if c < VAGUE else " (will never forget)" if _imp(r) >= CORE else ""
        out.append(f"{when(r, clock).capitalize()}: {r['x']}{tag}")
    return out, chosen


def of_someone(store: dict, npc_id: str, who: str, name: str, clock: int, limit: int = 5) -> list[dict]:
    """What they still remember of one person (a townsperson who died): the notes about them or
    that name them, the clearest and most important ones, oldest first."""
    named = re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.I)
    notes = [r for r in (store or {}).get(npc_id, [])
             if (r.get("a") == who or named.search(r["x"])) and clarity(r, clock) >= FORGET]
    best = sorted(notes, key=lambda r: (_imp(r) * clarity(r, clock), _at(r)), reverse=True)[:limit]
    return sorted(best, key=_at)


def of_player(store: dict, npc_id: str, clock: int, limit: int = 5) -> list[dict]:
    """What they still remember of the player."""
    notes = [r for r in (store or {}).get(npc_id, []) if r.get("k") in PLAYER_KINDS + ("thought", "heard")
             and r.get("k") != "greet" and clarity(r, clock) >= FORGET]
    best = sorted(notes, key=lambda r: (_imp(r) * clarity(r, clock), _at(r)), reverse=True)[:limit]
    return sorted(best, key=_at)


def rehearse(store: dict, npc_id: str, idx: list[int], clock: int) -> dict:
    """The notes they just recalled grow clear again (and a bit more important when they were
    already worth something): retelling keeps a memory alive."""
    store = {k: list(v) for k, v in (store or {}).items()}
    notes = store.get(npc_id, [])
    for i in idx:
        if 0 <= i < len(notes):
            r = dict(notes[i])
            r["r"] = clock
            if 3 <= _imp(r) < CORE - 1 and random.Random(f"{npc_id}{i}{clock}").random() < 0.15:
                r["m"] = _imp(r) + 1
            notes[i] = r
    store[npc_id] = notes
    return store


def lines(store: dict, npc_id: str, limit: int = 12) -> list[str]:
    """Their newest notes as text, oldest first (no forgetting: for tests and tools)."""
    return [f"Day {r['d']} {r['t']}: {r['x']}" for r in (store or {}).get(npc_id, [])[-limit:]]


PLAYER_KINDS = ("talk", "gift", "grudge", "party", "follow", "come", "refused", "hug", "gesture", "plan", "greet",
                "love", "love_yes", "heartbreak")


def last(store: dict, npc_id: str, kinds: tuple = ()) -> dict | None:
    for r in reversed((store or {}).get(npc_id, [])):
        if not kinds or r["k"] in kinds:
            return r
    return None


# ---------------------------------------------------------------- saying hello first
GREET_GAP = 240          # game minutes before the same person greets the player again
GREET_MIN_AFFINITY = 10  # strangers wait for you to speak; people who like you say hi
TALKED_GAP = 60          # game minutes after the last thing between you before a fresh hello


def wants_to_greet(world, npc_id: str, store: dict, greeted: dict, clock: int) -> bool:
    """Would they say hello first, right now? They must be with the player, awake and well,
    like the player at least a little (or remember them fondly), and not have greeted lately."""
    if world.npc_location(npc_id) != world.player_location and npc_id not in world.met:
        return False
    if world.npc_anim(npc_id) == "sleep" or world.npc_needs(npc_id).get("sick"):
        return False
    if clock - greeted.get(npc_id, -10 ** 9) < GREET_GAP:
        return False
    r = last(store, npc_id, PLAYER_KINDS)
    if r and r.get("d") and clock - _at(r) < TALKED_GAP:   # you were just talking: no "hello" again
        return False
    aff = world.affinity.get(npc_id, 0)
    known = bool((store or {}).get(npc_id))
    if world.npcs[npc_id].mood < -20 or aff < 0:
        return False
    return aff >= GREET_MIN_AFFINITY or (known and aff >= 0 and world.temper(npc_id) != "shy")


def rule_greeting(world, npc_id: str, store: dict, moment: dict | None = None) -> tuple[str, str]:
    """A hello in their own tone that remembers the last thing that happened (no model needed).
    Returns (line, gesture)."""
    from . import temper
    kind = world.temper(npc_id)
    hi = temper.TEMPERS[kind]["lines"]["hi"]
    r = last(store, npc_id, ("gift", "hug", "follow", "party", "grudge", "come", "talk"))
    extra = ""
    if r and r["k"] == "gift":
        extra = {"cheerful": f"Thanks again for the {r.get('i', 'present')}! I loved it!",
                 "shy": f"Um... the {r.get('i', 'present')}... thank you again.",
                 "grumpy": f"...The {r.get('i', 'present')} wasn't bad. That's all.",
                 "calm": f"I still think of the {r.get('i', 'present')} you gave me. Thank you.",
                 "dramatic": f"The {r.get('i', 'present')}! I treasure it with my whole heart!",
                 "lazy": f"Oh, the {r.get('i', 'present')}... yeah, that was nice of you."}[kind]
    elif r and r["k"] in ("hug", "follow", "party", "come"):
        extra = {"cheerful": "That was so fun last time!", "shy": "Last time was... nice.",
                 "grumpy": "Don't expect me to say last time was fun. ...It was okay.",
                 "calm": "I enjoyed our time together.", "dramatic": "I still remember our grand day!",
                 "lazy": "Last time was chill. Let's do that again sometime."}[kind]
    elif r and r["k"] == "talk":
        extra = {"cheerful": "Back again? Yay!", "shy": "You came back...", "grumpy": "You again.",
                 "calm": "Good to see you again.", "dramatic": "You return!", "lazy": "Oh, you again. Cool."}[kind]
    gesture = {"cheerful": "wave", "shy": "wave_small", "grumpy": "nod", "calm": "bow",
               "dramatic": "cheer", "lazy": "wave_small"}[kind]
    if moment:
        from . import stories
        return stories.rule_line(kind, moment, moment.get("name") or "town"), gesture
    return (f"{hi} {extra}".strip(), gesture)


# ---------------------------------------------------------------- thinking it over at night
_PREFIX = {"cheerful": "Today was something! ", "shy": "Um... ", "grumpy": "Hmph. ", "calm": "",
           "dramatic": "What a day! ", "lazy": "Eh... "}


def reflect(store: dict, npc_id: str, day: int, affinity: int, temper_kind: str, player: str) -> dict | None:
    """Before sleep, someone who had a lot happen with the player that day sums it up in one
    thought (kept as an important memory): the gist lasts longer than the details."""
    notes = [r for r in (store or {}).get(npc_id, []) if r.get("d") == day and
             (r.get("k") in PLAYER_KINDS or r.get("k") == "heard") and r.get("k") != "greet"]
    if sum(_imp(r) for r in notes) < 6:
        return None
    kinds = [r["k"] for r in notes]
    good = sum(k in ("gift", "hug", "follow", "come", "party", "love", "love_yes") for k in kinds)
    bad = sum(k in ("grudge", "heartbreak") for k in kinds)
    heard = sum(k == "heard" for k in kinds)
    if bad and bad >= good:
        text, imp = f"I keep thinking about how {player} treated me. It still stings.", 8
    elif good >= 2 or (good and affinity >= 40):
        text, imp = f"{player} has been really kind to me. I think we're becoming friends.", 7
    elif heard and heard >= len(kinds) - heard:
        text, imp = f"People keep talking about {player}. I wonder what they're really like.", 5
    else:
        before = [r for r in (store or {}).get(npc_id, []) if r.get("k") == "thought" and f"{player} c" in r["x"]]
        if len(before) < 3:
            text, imp = f"{player} came by {'again ' if before else ''}today. They seem alright.", 5
        elif day - max(r.get("d", 0) for r in before) >= 3:
            text, imp = f"{player} comes by so often now. I would miss it if they stopped.", 6
        else:
            return None                    # the same thought every evening is no memory
    text = _PREFIX.get(temper_kind, "") + text[0].upper() + text[1:]
    return {"kind": "thought", "text": f"My thought: {text}", "importance": imp}
