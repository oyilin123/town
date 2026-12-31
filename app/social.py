"""How the townspeople feel about each other, what they say when they meet, and how news travels.

* BONDS. Every pair has a bond from -100 (can't stand each other) to 100 (best friends). It
  starts from who they are (temperaments that get along, shared likes, working together, a bit
  of chance; base_bond) and moves with every chat (the change is kept in the player's save,
  world["bonds"]). The same town plays out differently for every player.
* CHATS. Two people together may talk (the page asks /api/chatter when they are near the
  player; the day's other meetings are played out quietly by settle_day). Friends chat warmly,
  people who don't get along snipe, and very bad bonds end in a QUARREL: shouting, stomping,
  and sometimes one of them storms off home.
* AVOIDING. When a bond is AVOID or worse, the two don't stay in the same place: one of them
  (the shy, the calm and the lazy give way first, the grumpy never) goes home instead.
* GOSSIP. In a chat, someone may pass on what they remember of the player ("Did you hear? They
  gave me maple syrup"). The other keeps it as something they HEARD (app/memory.py), and it
  colours how they see the player: kindness to a friend warms them, rudeness to a friend
  cools them, rudeness to someone they dislike... not so much.
"""
from __future__ import annotations

import hashlib
import random

from . import family, festivals

AVOID = -45              # this bad: they keep out of each other's way
QUARREL = -20            # this bad: a meeting turns into an argument
FRIEND = 15
PAIR_GAP = 300           # game minutes before the same two chat again
STORM_OFF = 120          # game minutes someone stays away after storming off

# how well temperaments get along, -15..15 (symmetric)
_COMPAT = {
    ("cheerful", "cheerful"): 12, ("cheerful", "shy"): 6, ("cheerful", "grumpy"): -12,
    ("cheerful", "calm"): 8, ("cheerful", "dramatic"): 5, ("cheerful", "lazy"): 4,
    ("shy", "shy"): 4, ("shy", "grumpy"): -8, ("shy", "calm"): 10, ("shy", "dramatic"): -6,
    ("shy", "lazy"): 6, ("grumpy", "grumpy"): -4, ("grumpy", "calm"): 6, ("grumpy", "dramatic"): -15,
    ("grumpy", "lazy"): -6, ("calm", "calm"): 8, ("calm", "dramatic"): 0, ("calm", "lazy"): 8,
    ("dramatic", "dramatic"): -5, ("dramatic", "lazy"): -8, ("lazy", "lazy"): 10,
}
# how much they talk (chance a meeting becomes a chat) and pass on news
CHATTY = {"cheerful": 0.8, "dramatic": 0.9, "calm": 0.5, "lazy": 0.4, "grumpy": 0.35, "shy": 0.25}
# who gives way when two people avoid each other (higher leaves first)
YIELD = {"shy": 3, "calm": 2, "lazy": 2, "cheerful": 1, "dramatic": 1, "grumpy": 0}


def key(a: str, b: str) -> str:
    return "|".join(sorted((a, b)))


def compat(t1: str, t2: str) -> int:
    return _COMPAT.get((t1, t2), _COMPAT.get((t2, t1), 0))


def base_bond(world, a: str, b: str) -> int:
    """Where a pair starts: temperaments, shared likes, working together, and a bit of chance."""
    na, nb = world.npcs[a], world.npcs[b]
    if family.related(na, nb):
        return 75                             # their own family
    v = compat(world.temper(a), world.temper(b))
    likes_a, likes_b = {x.lower() for x in na.likes}, {x.lower() for x in nb.likes}
    v += 6 * len(likes_a & likes_b)
    v -= 6 * len(likes_a & {x.lower() for x in nb.dislikes}) + 6 * len(likes_b & {x.lower() for x in na.dislikes})
    from . import life
    if life.workplace(na) and life.workplace(na) == life.workplace(nb):
        v += 8
    h = hashlib.sha256(f"{getattr(world, 'seed', '')}:{key(a, b)}".encode()).digest()
    v += h[0] % 31 - 15                       # chance: -15..15
    if a.startswith("n_") or b.startswith("n_"):      # someone who moved in later: no friends and no enemies yet,
        return max(-8, min(12, v // 4))              # only a first impression; the rest comes from their days together
    return max(-60, min(60, v))


def bond(world, a: str, b: str, deltas: dict) -> int:
    least = 40 if family.related(world.npcs[a], world.npcs[b]) else -100     # a family never falls out for good
    return max(least, min(100, base_bond(world, a, b) + deltas.get(key(a, b), 0)))


def label(v: int) -> str:
    return ("best friends" if v >= 55 else "good friends" if v >= 30 else "friends" if v >= FRIEND else
            "can't stand each other" if v <= AVOID else "don't get along" if v <= QUARREL else
            "a bit cool" if v < 0 else "acquaintances")


def ties(world, npc_id: str, deltas: dict, k: int = 2) -> dict:
    """Their closest friends and worst rivals: {"friends": [(id, bond)], "rivals": [...]}."""
    others = [(o, bond(world, npc_id, o, deltas)) for o in world.npcs if o != npc_id]
    others.sort(key=lambda x: x[1], reverse=True)
    return {"friends": [x for x in others if x[1] >= FRIEND][:k],
            "rivals": [x for x in reversed(others) if x[1] <= QUARREL][:k]}


# ---------------------------------------------------------------- staying out of each other's way
def avoiding(world, deltas: dict, stormed: dict, clock: int) -> dict:
    """{npc id: (place, activity)} for those keeping away from someone right now: anyone who
    stormed off lately, and in every pair at AVOID or worse that ends up in the same place (not
    anyone's own home), the one who gives way first goes home."""
    out = {}
    for npc_id, s in (stormed or {}).items():
        if s.get("until", 0) > clock and npc_id in world.npcs:
            other = world.npcs.get(s.get("from"))
            out[npc_id] = (world.npcs[npc_id].home or s.get("place"),
                           f"Stormed off after a row with {other.name if other else 'someone'}")
    where = {n: world.npc_location(n) for n in world.npcs if n not in out}
    ids = sorted(where)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if a in out or b in out or where[a] != where[b]:
                continue
            place = where[a]
            if place in (world.npcs[a].home, world.npcs[b].home, world.player_home):
                continue
            if bond(world, a, b, deltas) > AVOID:
                continue
            ya, yb = YIELD[world.temper(a)], YIELD[world.temper(b)]
            go, stay = (a, b) if (ya, a) > (yb, b) else (b, a)
            if world.npcs[go].home and world.npcs[go].home in world.locations:
                out[go] = (world.npcs[go].home, f"Keeping away from {world.npcs[stay].name}")
    return out


# ---------------------------------------------------------------- what they say
def _summary(r: dict, teller: str) -> tuple[str, str, int]:
    """How a memory of the player is retold: (as the teller says it, as the listener keeps it,
    tone: +1 kind, -1 unkind, 0 plain)."""
    k, item = r.get("k"), r.get("i") or "a present"
    told = {"gift": (f"gave me {item}", f"gave {teller} {item}", 1),
            "grudge": ("was really rude to me", f"was really rude to {teller}", -1),
            "hug": ("gave me a hug", f"hugged {teller}", 1),
            "follow": ("walked around town with me", f"walked around town with {teller}", 1),
            "come": ("came to find me", f"went to find {teller}", 1),
            "party": ("invited me to a party", f"invited {teller} to a party", 1),
            "love": ("said the sweetest things to me", f"was flirting with {teller}", 1),
            "love_yes": ("and I are together", f"is together with {teller}", 1),
            "heartbreak": ("broke my heart", f"broke {teller}'s heart", -1),
            "refused": ("asked me for something, and I said no", f"asked {teller} for something", 0)}
    return told.get(k, ("stopped by for a chat", "stopped by for a chat", 0))


def gossip_topic(world, a: str, b: str, mems: dict) -> dict | None:
    """Something a remembers about the player that b has not heard yet (the most important)."""
    from . import memory
    heard_b = {r.get("x", "") for r in mems.get(b, []) if r.get("k") == "heard"}
    best = None
    for r in mems.get(a, []):
        if r.get("k") not in memory.PLAYER_KINDS or r.get("k") == "greet":
            continue
        if any(r["x"][:40] in h for h in heard_b):
            continue
        if best is None or (r.get("m") or 0) >= (best.get("m") or 0):
            best = r
    return best


LINES = {
    # temperament -> (to a friend, to a rival, when quarrelling, when making up)
    "cheerful": ("Hey {b}! How's everything at {work}?", "Oh... hi, {b}.", "Why do you always have to be like this, {b}?!", "Hey {b}... friends again?"),
    "shy": ("Oh, um, hi {b}...", "...", "P-please stop it, {b}...", "Um... sorry about before, {b}."),
    "grumpy": ("Hmph. {b}. Still alive?", "What do YOU want, {b}?", "I've had it with you, {b}!", "...Fine. Truce, {b}."),
    "calm": ("Good to see you, {b}. How have you been?", "Hello, {b}.", "{b}, I think you should leave me be.", "Let's put it behind us, {b}."),
    "dramatic": ("{b}! My dearest! What news?", "Ugh, {b}. Of all people.", "How DARE you, {b}! I am wounded!", "{b}! Let us forgive and forget!"),
    "lazy": ("Hey {b}... what's up?", "Oh. {b}. Cool.", "Ugh, can you just not, {b}?", "Eh, whatever, {b}. We're good."),
}
REPLIES = {
    # temperament -> (warm reply, cool reply, angry reply)
    "cheerful": ("Haha, all good! So nice to see you!", "Uh-huh. Sure.", "You started it!"),
    "shy": ("Oh... it's good, thanks...", "...Okay.", "I... I didn't do anything..."),
    "grumpy": ("Could be worse. Could be better.", "Hmph.", "Get lost!"),
    "calm": ("Quite well, thank you. And you?", "Hm. I see.", "There's no need for this."),
    "dramatic": ("Oh, the stories I could tell you!", "Whatever you say, darling.", "The nerve! The absolute NERVE!"),
    "lazy": ("Eh, same old, same old.", "Mm.", "Ugh, too tired for this."),
}
GESTURE = {"friend": {"cheerful": "wave", "shy": "wave_small", "grumpy": "nod", "calm": "bow", "dramatic": "cheer", "lazy": "wave_small"},
           "cool": {"cheerful": "shrug", "shy": "shy", "grumpy": "cross_arms", "calm": "nod", "dramatic": "facepalm", "lazy": "shrug"},
           "angry": {"cheerful": "stomp", "shy": "cry", "grumpy": "stomp", "calm": "shake_head", "dramatic": "stomp", "lazy": "sigh"}}


def plan_chat(world, a: str, b: str, deltas: dict, mems: dict, rng: random.Random,
              player: str = "the newcomer") -> dict:
    """What happens when a and b meet: {"kind": chat|gossip|quarrel|makeup, "lines": [...],
    "bond": change, "heard": note for b or None, "storm": who storms off or None}."""
    v = bond(world, a, b, deltas)
    ta, tb = world.temper(a), world.temper(b)
    na, nb = world.npcs[a], world.npcs[b]
    from . import life
    fill = {"b": nb.name, "work": (lambda l: l.name if "'s " in l.name or l.name.startswith("Your") else f"the {l.name}")(world.locations[life.workplace(nb)])
            if life.workplace(nb) in world.locations else "work"}
    say = lambda who, text, g: {"speaker": who, "text": text.replace("{b}", fill["b"]).replace("{work}", fill["work"]),  # noqa: E731
                                "gesture": g}
    if festivals.mourning(world.festival, world.game_time):             # at a funeral: a few low words, no gossip, no rows
        name = world.festival["dead_name"]
        first = {"cheerful": "I can't find any words today.", "shy": f"{name} is really... gone.", "grumpy": "Hmph. Bad day.",
                 "calm": f"It is quiet without {name}.", "dramatic": f"My heart is so heavy. Poor {name}.", "lazy": "I didn't sleep at all."}[ta]
        then = {"cheerful": "Me neither. Stay close to me.", "shy": "I know... I'm sad too.", "grumpy": "It is. Come, stand here.",
                "calm": "Yes. Let us stand here a while.", "dramatic": "Nor can I stop my tears.", "lazy": "Me neither. It hurts."}[tb]
        return {"kind": "chat", "bond": 1, "heard": None, "storm": None, "lines": [say(a, first, "sigh"), say(b, then, "nod")]}
    if v <= QUARREL and rng.random() < 0.12:                           # a chance to make up
        return {"kind": "makeup", "bond": 12, "heard": None, "storm": None,
                "lines": [say(a, LINES[ta][3], "scratch_head"), say(b, REPLIES[tb][0], GESTURE["friend"][tb])]}
    if v <= QUARREL:
        storm = None
        if v <= AVOID + 10 and rng.random() < 0.5:
            storm = a if YIELD[ta] >= YIELD[tb] else b
        lines = [say(a, LINES[ta][2], GESTURE["angry"][ta]), say(b, REPLIES[tb][2], GESTURE["angry"][tb])]
        if storm:
            lines.append(say(storm, "I'm out of here!" if world.temper(storm) != "shy" else "I'm going home...",
                             "stomp" if world.temper(storm) != "shy" else "cry"))
        return {"kind": "quarrel", "bond": -4, "heard": None, "storm": storm, "lines": lines}
    r = gossip_topic(world, a, b, mems) if rng.random() < CHATTY[ta] else None
    if r:
        what, kept, tone = _summary(r, na.name)
        opener = {"cheerful": "Guess what? {p} {what}!", "shy": "Um... {p}... {what}.",
                  "grumpy": "{p} {what}. Just so you know.", "calm": "You know, {p} {what}.",
                  "dramatic": "You will NOT believe it! {p} {what}!",
                  "lazy": "Oh yeah, {p} {what}. Anyway."}[ta].format(what=what, p=player)
        opener = opener[0].upper() + opener[1:]
        react = {1: {"cheerful": "Aww, that's so sweet!", "shy": "Oh... that's nice.", "grumpy": "Hmph. Not bad.",
                     "calm": "That's kind of them.", "dramatic": "How utterly delightful!", "lazy": "Huh, nice."},
                 -1: {"cheerful": "What? That's not okay!", "shy": "Oh no... that's awful...",
                      "grumpy": "Figures. Never trusted them.", "calm": "That's a shame. I'll keep it in mind.",
                      "dramatic": "Scandalous! Unforgivable!", "lazy": "Ugh, rude."},
                 0: {"cheerful": "Oh, fun!", "shy": "Oh...", "grumpy": "And?", "calm": "I see.",
                     "dramatic": "Do tell me more!", "lazy": "Cool."}}[tone][tb]
        g_react = {1: "laugh" if tb in ("cheerful", "dramatic") else "nod", -1: "surprised" if tb == "dramatic" else "shake_head",
                   0: "nod"}[tone]
        heard = {"kind": "heard", "about": a, "text": f"{na.name} told me that {player} {kept}.",
                 "importance": 3 + (1 if r.get("m", 0) >= 6 else 0), "tone": tone, "src": r.get("x", "")[:40]}
        return {"kind": "gossip", "bond": 2 if v >= 0 else 1, "heard": heard, "storm": None,
                "lines": [say(a, opener, "point" if ta != "shy" else "shy"), say(b, react, g_react)]}
    warm = v >= FRIEND
    lines = [say(a, LINES[ta][0 if v >= 0 else 1], GESTURE["friend" if warm else "cool"][ta]),
             say(b, REPLIES[tb][0 if v >= 0 else 1], GESTURE["friend" if warm else "cool"][tb])]
    return {"kind": "chat", "bond": 2 if warm else 1 if v >= 0 else -1, "heard": None, "storm": None, "lines": lines}


def gossip_affinity(world, listener: str, teller: str, tone: int, deltas: dict) -> int:
    """How hearing it changes the listener's feeling for the player: kindness to a friend warms,
    rudeness to a friend cools, rudeness to someone they dislike hardly matters."""
    v = bond(world, listener, teller, deltas)
    if tone > 0:
        return 2 if v >= FRIEND else 1 if v >= 0 else 0
    if tone < 0:
        return -4 if v >= FRIEND else -2 if v >= 0 else 0
    return 0


# ---------------------------------------------------------------- the day's meetings, off screen
SAMPLE_TIMES = (9 * 60 + 30, 12 * 60 + 30, 16 * 60, 19 * 60 + 30)


def meetings(world, positions: list[dict], rng: random.Random) -> list[tuple[str, str]]:
    """Pairs who met during a day (same place at the sampled times) and got talking."""
    out, seen = [], set()
    for where in positions:
        by_place = {}
        for n, loc in where.items():
            by_place.setdefault(loc, []).append(n)
        for loc, ids in by_place.items():
            ids.sort()
            for i, a in enumerate(ids):
                for b in ids[i + 1:]:
                    if key(a, b) in seen:
                        continue
                    chatty = (CHATTY[world.temper(a)] + CHATTY[world.temper(b)]) / 2
                    if rng.random() < chatty * 0.6:
                        seen.add(key(a, b))
                        out.append((a, b) if rng.random() < 0.5 else (b, a))
    return out
