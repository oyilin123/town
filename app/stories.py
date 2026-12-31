"""What people do of their own accord: with you, and with each other.

WITH YOU (needs a friendship; strangers only say hello):
* RECALL. Someone who likes you (RECALL_AT) brings up something you once told them about yourself.
  A close friend (closeness 3) may have kept a small present for you.
* INVITE. A friend (INVITE_AT) asks you along: to a film, a concert, a walk, dinner... somewhere open
  now that suits what you told them or what they like. Say yes and they lead the way, treat you, and
  do it with you (app/api.py /api/invite). Say no, or nothing, and nothing happens.
  At most one of these a day in the whole town, and the same person waits ASK_GAP days.

WITH EACH OTHER: now and then something starts between two residents and goes on for days: a falling
out (and perhaps a friend who talks them round), a friendship, a love story, someone teaching someone
their craft. It grows out of how they feel about each other (app/social.py bonds) and changes that in
turn. They really meet at the places and times it says; people who were there remember it. Nobody
announces it to the player: you see it, overhear it, or ask. At most MAX_ACTIVE at a time.

Rules only, no model calls: the model only puts it into words when people talk."""
from __future__ import annotations

import random
import re

from . import family, life, love, social, temper, voices

# ---------------------------------------------------------------- with you
RECALL_AT = 20
INVITE_AT = 35
ASK_GAP = 3                      # days before the same person takes the initiative again
INVITE_MINUTES = 60              # how long an invitation stands (game minutes)
HOURS = (9 * 60, 20 * 60 + 30)   # nobody is asked out in the middle of the night

# functions two people can do together, and what the other one is doing meanwhile
TOGETHER = {
    "movie": "Watching a movie with you", "concert": "Listening to the music with you",
    "exhibits": "Looking at the exhibits with you", "read": "Reading next to you", "stroll": "Taking a walk with you",
    "fountain": "Relaxing by the fountain with you", "cafe_meal": "Having coffee with you",
    "hot_dinner": "Having dinner with you", "swim": "Swimming with you", "tea_and_cake": "Eating cake with you",
    "ice_cream": "Eating ice cream with you", "go_fishing": "Fishing with you", "workout": "Working out with you",
    "browse_books": "Reading next to you",
}
ASK = {
    "movie": "watch a movie", "concert": "listen to some music", "exhibits": "look at the exhibits", "read": "read for a while",
    "stroll": "take a walk", "fountain": "sit by the fountain", "cafe_meal": "have a coffee", "hot_dinner": "have dinner",
    "swim": "go for a swim", "tea_and_cake": "have tea and cake", "ice_cream": "have an ice cream", "go_fishing": "go fishing",
    "workout": "work out", "browse_books": "look through the books",
}
# what someone says about themselves -> what suits it, and a small thing a close friend might bring
THEMES = [
    (r"\b(sea|ocean|waves?|beach|swim\w*|river|fish\w*)\b|大海|海边|游泳|海浪|钓鱼|河", ("swim", "go_fishing", "stroll"), None),
    (r"\b(stars?|moon|night sky|sunsets?|walks?|nature|trees|autumn)\b|星星|月亮|散步|夕阳|大自然|秋天", ("stroll", "fountain"), None),
    (r"\b(books?|reading|read|novels?|stor(y|ies)|poems?|poetry|writ\w+)\b|看书|读书|小说|故事|诗|写作", ("read", "browse_books"), "mystery_novel"),
    (r"\b(films?|movies?|cinema|actors?|actress)\b|电影|演员", ("movie",), None),
    (r"\b(music|songs?|sing\w*|piano|guitar|violin|concerts?|danc\w+)\b|音乐|唱歌|钢琴|吉他|跳舞", ("concert",), None),
    (r"\b(art|paint\w*|draw\w*|history|museums?)\b|画画|绘画|艺术|历史|博物馆", ("exhibits",), None),
    (r"\b(flowers?|roses?|garden\w*)\b|花园|玫瑰|种花|鲜花", ("stroll",), "flowers"),
    (r"\b(coffee)\b|咖啡", ("cafe_meal",), "coffee"),
    (r"\b(tea|cakes?|sweets?|chocolate|ice cream)\b|喝茶|蛋糕|甜|巧克力|冰淇淋", ("tea_and_cake", "ice_cream", "cafe_meal"), "chocolate"),
    (r"\b(cook\w*|bak\w+|food|dinner|kitchen)\b|做饭|烤面包|美食|厨房", ("hot_dinner", "cafe_meal"), "bread"),
    (r"\b(lonely|alone|homesick|sad|tired|worried|afraid|scared)\b|孤独|孤单|想家|难过|累|担心|害怕", ("stroll", "cafe_meal", "fountain"), None),
]
_ABOUT_ME = re.compile(
    r"\b(i|i'm|i've|i'd)\b.{0,24}\b(love|miss|grew up|used to|dream\w*|always wanted|wish|hope|hate|afraid|scared|lonely|homesick|worried|"
    r"sad|like to|enjoy|come from|came from|lost|remember|never (had|got|learned)|favou?rite)\b|"
    r"\bmy (dream|childhood|favou?rite|mother|father|mom|dad|parents|grand\w+|brother|sister|family|hometown|old)\b|"
    r"我.{0,6}(喜欢|爱看|爱吃|爱听|想念|怀念|想家|从小|小时候|梦想|希望|害怕|讨厌|担心|孤独|孤单|难过|来自|一直想|以前)|我的(梦想|童年|家乡|妈妈|爸爸|父母|奶奶|爷爷|外婆|外公|家人)", re.I)
_TO_THEM = re.compile(r"\bi (love|like|hate|miss) you\b|我(喜欢|爱|讨厌|想)你", re.I)


def about_me(text: str) -> bool:
    """Does the player tell something about themselves (worth keeping, worth coming back to)?"""
    return bool(_ABOUT_ME.search(text or "")) and not _TO_THEM.search(text or "") and len(text or "") >= (5 if re.search(r"[\u4e00-\u9fff]", text or "") else 8)


def told(store: dict, npc_id: str, clock: int, used: list) -> dict | None:
    """The thing the player told them about themselves that they come back to: at least since
    yesterday, not brought up before. {"quote", "when", "key"}."""
    from . import memory
    for r in reversed((store or {}).get(npc_id, [])):
        m = re.match(r'They said: "([^"]+)"', r.get("x", ""))
        key = f"{npc_id}:{r.get('d')}:{r.get('t')}"
        if m and r.get("me") and key not in used and memory._at(r) // 1440 < clock // 1440 and memory.clarity(r, clock) >= memory.FORGET:
            return {"quote": m.group(1), "when": memory.when(r, clock), "key": key}
    return None


def theme(text: str) -> tuple[tuple, str | None]:
    for pattern, fns, item in THEMES:
        if re.search(pattern, text or "", re.I):
            return fns, item
    return (), None


def outing(world, npc_id: str, clock: int, outdoor_ok: bool, quote: str, rng: random.Random) -> dict | None:
    """Where they would take the player now, and what for: {"place", "fn"}. Only what is open, has room
    for two and is not their own workplace; what suits the player's words first, then what they like."""
    want = theme(quote)[0]
    likes = " ".join(world.npcs[npc_id].likes)
    mine = theme(likes)[0]
    job, best = life.workplace(world.npcs[npc_id]), []
    here = {}
    for n in world.npcs:
        here[world.npc_location(n)] = here.get(world.npc_location(n), 0) + 1
    for loc in world.locations.values():
        if not loc.visible or getattr(loc, "ruined", False) or loc.id in (world.player_location, job, world.player_home):
            continue
        if not world.is_open(loc) or (loc.type in life.OPEN_AIR_TYPES and not outdoor_ok):
            continue
        if here.get(loc.id, 0) + 2 > life.capacity(loc):
            continue
        for fn in life.functions_for(loc):
            if fn["id"] not in TOGETHER or not life.can_use(fn, loc.id, world.player_home) \
                    or not life.in_hours(life.FN_HOURS.get(fn["id"]), world.game_time):
                continue
            if fn["id"] == "hot_dinner" and not "17:00" <= world.game_time <= "20:30":
                continue
            best.append((6 * (fn["id"] in want) + 3 * (fn["id"] in mine) + 2 * rng.random(), loc.id, fn["id"]))
    if not best:
        return None
    _, place, fn = max(best)
    return {"place": place, "fn": fn}


def approach(world, npc_id: str, store: dict, state: dict, clock: int, outdoor_ok: bool, rng: random.Random) -> dict | None:
    """Do they do more than say hello this time? None, {"kind": "recall", "quote", "when", "item"} or
    {"kind": "invite", "place", "fn", "quote"}. Friendship first, and rarely."""
    from . import game
    today, minute = clock // 1440, clock % 1440
    aff = world.affinity.get(npc_id, 0)
    if aff < RECALL_AT or state.get("day") == today or today - state.get("asked", {}).get(npc_id, -99) < ASK_GAP:
        return None
    if (world.festival or {}).get("id") == "funeral" and (world.festival or {}).get("in_days") == 0:
        return None
    note = told(store, npc_id, clock, state.get("used", []))
    if aff >= INVITE_AT and not family.child(world.npcs[npc_id]) and HOURS[0] <= minute <= HOURS[1] and not world.company and npc_id not in world.at_festival \
            and game.willing(world, npc_id)[0] and (note or rng.random() < 0.5):
        go = outing(world, npc_id, clock, outdoor_ok, (note or {}).get("quote", ""), rng)
        # their words only when the place really has to do with them
        fits = go and note and go["fn"] in theme(note["quote"])[0]
        if go and (fits or not note or rng.random() < 0.5):
            return {"kind": "invite", **go, **(note if fits else {})}
    if note:
        item = theme(note["quote"])[1] if temper.closeness(aff, bool(love.stage(world.love, npc_id))) >= 3 else None
        return {"kind": "recall", **note, "item": item}
    return None


def spent(state: dict, npc_id: str, moment: dict, clock: int) -> dict:
    """The state after they did it."""
    return {**state, "day": clock // 1440, "asked": {**state.get("asked", {}), npc_id: clock // 1440},
            "used": (state.get("used", []) + ([moment["key"]] if moment.get("key") else []))[-40:]}


RULE_ASK = {
    "cheerful": "Hey! Want to {do} with me at {place}? My treat!", "shy": "Um... would you maybe... {do} with me? At {place}...",
    "grumpy": "I'm going to {place} to {do}. You can come. If you want.", "calm": "I was going to {do} at {place}. Would you like to join me?",
    "dramatic": "Darling, come {do} with me at {place}! I insist!", "lazy": "Thinking I'll {do} at {place}. Wanna come?",
}
RULE_RECALL = {
    "cheerful": "I keep thinking of what you told me: \"{quote}\" Tell me more!", "shy": "Um... you said \"{quote}\"... I remembered that.",
    "grumpy": "You said \"{quote}\" Hmph. It stuck with me.", "calm": "You told me: \"{quote}\" I have been thinking about it.",
    "dramatic": "\"{quote}\" Your words! They have not left me!", "lazy": "You said \"{quote}\", right? Yeah. That was nice.",
}
YES = re.compile(r"^\W*(yes|yeah|yep|sure|ok(ay)?|of course|gladly|let'?s( go)?|i'?d love to|love to|why not|sounds (good|great|fun))\b|"
                 r"^\W*(好|行|可以|走吧|当然|没问题|乐意|去吧|我(很)?(愿意|想去))", re.I)
NO = re.compile(r"^\W*(no\b|not (now|today)|sorry|maybe later|another time|i can'?t)|^\W*(不|没空|下次|改天|算了|抱歉)", re.I)


def rule_line(kind: str, moment: dict, place: str) -> str:
    if moment["kind"] == "invite":
        return RULE_ASK[kind].format(do=ASK[moment["fn"]], place=place)
    return RULE_RECALL[kind].format(quote=moment["quote"].rstrip(".")[:70]) + (" I brought you something." if moment.get("item") else "")


# ---------------------------------------------------------------- with each other
MAX_ACTIVE = 2
START_CHANCE = 0.45              # a day with room for a new story: about one every two or three days
KEEP_DAYS = 6                    # a finished one is still talked about this long
FEUDS = ("a borrowed umbrella that came back broken", "a joke that went too far", "loud music late at night",
         "whose turn it was to sweep the street", "a promise that was forgotten", "the best spot at the next market")
CRAFTS = {
    "bakery": "how to bake bread", "cafe": "how to make good coffee", "library": "how to find old records", "farm": "how to grow pumpkins",
    "tavern": "an old sea song", "flower": "how to tie a bouquet", "gym": "a proper training plan", "salon": "how to trim hair",
    "cinema": "how a projector works", "museum": "the history of the town", "workshop": "how to carve wood",
    "music_hall": "a tune on the piano", "pool": "how to swim properly", "school": "how to draw", "clinic": "first aid",
}
AGE = {"young": 0, "adult": 1, "old": 2}


def _age(npc) -> int:
    return next((v for k, v in AGE.items() if f"_{k}" in (voices.voice_for(npc.id, npc.appearance) or "")), 1)


def active(st: dict) -> list[dict]:
    return [s for s in st.get("stories", []) if not s.get("over")]


def couple_of(st: dict, npc_id: str) -> str | None:
    for a, b, *_ in st.get("couples", []):
        if npc_id in (a, b):
            return b if npc_id == a else a
    return None


def _start(world, st: dict, d: int, rng: random.Random) -> dict | None:
    """Something begins between two people, out of how they feel about each other."""
    busy = {x for s in active(st) for x in (s["a"], s["b"])}
    lately = {(s["kind"], social.key(s["a"], s["b"])) for s in st.get("stories", [])}
    ids = sorted(n for n in world.npcs if n not in busy)
    pairs = [(a, b, social.bond(world, a, b, world.bonds)) for i, a in enumerate(ids) for b in ids[i + 1:]
             if family.child(world.npcs[a]) == family.child(world.npcs[b]) and not family.related(world.npcs[a], world.npcs[b])]
    names = {i: n.name.lower() for i, n in world.npcs.items()}
    fond = lambda a, b: any(names[b] == x.lower() for x in world.npcs[a].likes)   # noqa: E731
    taken = {x for c in st.get("couples", []) for x in c[:2]} | {n for n in world.npcs if love.stage(world.love, n) or love.romance(world.love, n) >= 20} \
        | {n for n, x in world.npcs.items() if family.spouse(x, world.npcs)}
    options = []
    feud = [p for p in pairs if -60 < p[2] <= -8]
    if feud:
        options.append(("feud", 3, feud))
    friends = [p for p in pairs if 12 <= p[2] < 55]
    if friends:
        options.append(("friends", 2, friends))
    hearts = [p for p in pairs if not {p[0], p[1]} & taken and all(love.adult(world.npcs[x], world.notes.get(x, "")) for x in p[:2]) and _age(world.npcs[p[0]]) == _age(world.npcs[p[1]])
              and (p[2] >= 22 or fond(p[0], p[1]) or fond(p[1], p[0]))]
    if hearts and len(st.get("couples", [])) < 3 and not any(s["kind"] == "love" for s in active(st)):
        options.append(("love", 2, hearts))
    lessons = [p for p in pairs if p[2] >= 5 and any(_craft(world, x) for x in p[:2])]
    if lessons:
        options.append(("lessons", 2, lessons))
    options = [(k, w, [p for p in ps if (k, social.key(p[0], p[1])) not in lately]) for k, w, ps in options]
    options = [o for o in options if o[2]]
    if not options:
        return None
    kind, _, ps = rng.choices(options, weights=[o[1] for o in options])[0]
    if kind == "feud":
        a, b, _ = rng.choice(sorted(ps, key=lambda p: p[2])[:6])
    elif kind == "love":
        a, b, _ = max(ps, key=lambda p: (fond(p[0], p[1]) or fond(p[1], p[0]), p[2] + 12 * rng.random()))
        if fond(b, a) and not fond(a, b):
            a, b = b, a
    else:
        a, b, _ = rng.choice(sorted(ps, key=lambda p: -p[2])[:8])
    s = {"id": f"{kind}{d}", "kind": kind, "a": a, "b": b, "since": d, "step": 0, "next": d, "facts": []}
    if kind == "feud":
        s["topic"] = rng.choice(FEUDS)
    if kind == "lessons":
        if not _craft(world, a):
            s["a"], s["b"] = a, b = b, a
        s["topic"] = _craft(world, a)
    return s


def _craft(world, npc_id: str) -> str | None:
    loc = world.locations.get(life.workplace(world.npcs[npc_id]) or "")
    return CRAFTS.get(loc.type) if loc else None


def _friend_of(world, s: dict, npc_id: str) -> str | None:
    """Someone they would tell: their best friend who is not part of it."""
    return next((o for o, _ in social.ties(world, npc_id, world.bonds, k=4)["friends"] if o not in (s["a"], s["b"])), None)


def _place(world, types: tuple) -> str | None:
    return next((l.id for t in types for l in sorted(world.locations.values(), key=lambda l: l.id)
                 if l.type == t and l.visible and not getattr(l, "ruined", False)), None)


def _meet(world, day: int, types: tuple, frm: str, to: str, what: dict) -> dict | None:
    if any(family.child(world.npcs[n]) for n in what if n in world.npcs):
        types = tuple(t for t in types if t not in family.NOT_FOR_CHILDREN)
    place = _place(world, types)
    return {"day": day, "from": frm, "to": to, "place": place, "who": what} if place else None


def _step(world, st: dict, s: dict, d: int, rng: random.Random) -> list[tuple]:
    """The next thing that happens in a story, on day d. Changes s (and bonds, couples in st); returns
    what people remember of it: [(npc id, about, text, importance)]."""
    a, b = s["a"], s["b"]
    na, nb = world.npcs[a].name, world.npcs[b].name
    k, bonds, out = social.key(a, b), st.setdefault("bonds", {}), []
    bump = lambda v: bonds.__setitem__(k, bonds.get(k, 0) + v)           # noqa: E731
    fact = lambda text: s["facts"].append({"d": d, "x": text})           # noqa: E731
    both = lambda x, y, m=6: out.extend([(a, b, x, m), (b, a, y, m)])     # noqa: E731
    s["step"] += 1
    s["meet"] = None
    n, v = s["step"], social.bond(world, a, b, bonds)
    if s["kind"] == "feud":
        if n == 1:
            bump(-14)
            fact(f"{na} and {nb} fell out over {s['topic']}. They are not on speaking terms.")
            both(f"{nb} and I fell out over {s['topic']}.", f"{na} and I fell out over {s['topic']}.")
            s["next"] = d + 2
        elif n == 2:
            c = _friend_of(world, s, a) or _friend_of(world, s, b)
            s["c"] = c
            if c:
                one = a if c in [o for o, _ in social.ties(world, a, world.bonds, k=4)["friends"]] else b
                other = nb if one == a else na
                fact(f"{world.npcs[c].name} is trying to talk {world.npcs[one].name} into making up with {other}.")
                out.append((c, one, f"I told {world.npcs[one].name} to make up with {other}: {s['topic']} is not worth a friendship.", 5))
                out.append((one, c, f"{world.npcs[c].name} says I should make up with {other}.", 5))
                s["meet"] = _meet(world, d + 1, ("tavern", "cafe"), "18:00", "19:30", {
                    c: f"Talking with {world.npcs[one].name}", one: f"Talking with {world.npcs[c].name}"})
            s["next"] = d + 2
        elif rng.random() < (0.75 if s.get("c") else 0.4):
            bump(26)
            fact(f"{na} and {nb} have made up.")
            both(f"{nb} and I made up. I am glad that is over.", f"{na} and I made up. I am glad that is over.")
            s["meet"] = _meet(world, d + 1, ("park", "plaza"), "17:00", "18:00", {a: f"Chatting with {nb}", b: f"Chatting with {na}"})
            s["over"] = d
        else:
            bump(-6)
            fact(f"{na} and {nb} still do not talk to each other because of {s['topic']}.")
            both(f"I am done with {nb}.", f"I am done with {na}.")
            s["over"] = d
    elif s["kind"] == "friends":
        bump(6)
        if n < 4:
            if n == 1:
                fact(f"{na} and {nb} have started having dinner together now and then.")
                both(f"{nb} and I are going to have dinner together. I look forward to it.", f"{na} and I are going to have dinner together.")
            else:
                both(f"I had dinner with {nb}. We talked for a long time.", f"I had dinner with {na}. We talked for a long time.", 5)
            s["meet"] = _meet(world, d + 1, ("tavern", "cafe"), "18:00", "19:30", {a: f"Having dinner with {nb}", b: f"Having dinner with {na}"})
            s["next"] = d + 3
        else:
            fact(f"{na} and {nb} have become good friends.")
            both(f"{nb} has become a real friend.", f"{na} has become a real friend.")
            s["over"] = d
    elif s["kind"] == "lessons":
        bump(5)
        shop = life.workplace(world.npcs[a])
        if n < 4:
            if n == 1:
                fact(f"{na} is teaching {nb} {s['topic']}.")
                both(f"I promised to teach {nb} {s['topic']}.", f"{na} is going to teach me {s['topic']}.")
            else:
                both(f"I gave {nb} another lesson: {s['topic']}. {['Slow going.', 'Getting better.'][n - 2]}",
                     f"{na} gave me another lesson: {s['topic']}. {['It is harder than it looks.', 'I am getting better.'][n - 2]}", 5)
            loc = world.locations.get(shop)
            if loc:
                close = life.HOURS.get(loc.type, ("09:00", "18:00"))[1]
                s["meet"] = {"day": d + 1, "place": shop, "who": {b: f"Talking with {na}: a lesson"},
                             **dict(zip(("from", "to"), ("16:00", "17:00") if close >= "17:00" else ("13:00", "14:00")))}
            s["next"] = d + 2
        else:
            fact(f"{nb} has learned {s['topic']} from {na}.")
            both(f"{nb} has really learned {s['topic']}. I am proud.", f"I have learned {s['topic']}, thanks to {na}.")
            s["over"] = d
    elif s["kind"] == "love":
        if n == 1:
            c = _friend_of(world, s, a)
            s["c"] = c
            s["secret"] = True
            fact(f"{na} is in love with {nb} and has not told {nb}." + (f" Only {world.npcs[c].name} knows." if c else ""))
            out.append((a, b, f"I can't stop thinking about {nb}. I have not told {nb}.", 7))
            if c:
                out.append((c, a, f"{na} told me a secret: {na} is in love with {nb}. I promised to keep it to myself.", 6))
            s["next"] = d + 3
        elif n == 2:
            fact(f"{na} has asked {nb} to go for a walk.")
            both(f"I asked {nb} to go for a walk with me. I am so nervous.", f"{na} asked me to go for a walk.")
            s["meet"] = _meet(world, d + 1, ("park", "plaza"), "17:00", "18:30", {a: f"Talking with {nb}", b: f"Talking with {na}"})
            s["next"] = d + 2
            bump(4)
        elif n == 3:
            s["secret"] = False
            if rng.random() < max(0.25, min(0.9, 0.45 + v / 80)):
                bump(8)
                fact(f"{na} told {nb} how {na} feels, and {nb} feels the same. They are seeing each other.")
                both(f"I told {nb} how I feel, and {nb} feels the same!", f"{na} told me how {na} feels. I feel the same.", 8)
                st.setdefault("couples", []).append([a, b, d])
                s["meet"] = _meet(world, d + 1, ("cinema", "cafe", "tavern"), "18:00", "19:30", {a: f"Out with {nb}, talking", b: f"Out with {na}, talking"})
            else:
                bump(-4)
                fact(f"{na} told {nb} how {na} feels, but {nb} only wants to be friends. {na} is heartbroken.")
                both(f"I told {nb} how I feel. {nb} only wants to be friends. It hurts.", f"{na} is in love with me. I had to say no.", 8)
            s["over"] = d
    return out


def live(world, st: dict, d: int, rng: random.Random) -> list[tuple]:
    """One day of the town's own stories. Changes st["stories"], st["couples"], st["bonds"]; returns
    what people remember: [(npc id, about, text, importance)]."""
    alive = lambda s: s["a"] in world.npcs and s["b"] in world.npcs          # noqa: E731
    st["stories"] = [dict(s, facts=list(s["facts"])) for s in st.get("stories", []) if alive(s) and d - s.get("over", d) <= KEEP_DAYS]
    st["bonds"] = dict(st.get("bonds", {}))
    st["couples"] = [list(c) for c in st.get("couples", []) if c[0] in world.npcs and c[1] in world.npcs]
    out = []
    for c in list(st["couples"]):                          # a couple that can't get on any more
        if social.bond(world, c[0], c[1], st["bonds"]) < 0:
            st["couples"].remove(c)
            x, y = world.npcs[c[0]].name, world.npcs[c[1]].name
            out += [(c[0], c[1], f"{y} and I have broken up.", 8), (c[1], c[0], f"{x} and I have broken up.", 8)]
    for s in active(st):
        if s["next"] <= d:
            out += _step(world, st, s, d, rng)
    if len(active(st)) < MAX_ACTIVE and rng.random() < START_CHANCE:
        s = _start(world, st, d, rng)
        if s:
            st["stories"].append(s)
            out += _step(world, st, s, d, rng)
    return out


def meets(world, st: dict, day: int) -> dict:
    """{npc id: (place, activity)} for the people a story brings together right now."""
    out = {}
    for s in st.get("stories", []):
        m = s.get("meet")
        if not m or m["day"] != day or not m["from"] <= world.game_time < m["to"]:
            continue
        loc = world.locations.get(m["place"])
        if not loc or not world.is_open(loc):
            continue
        who = [n for n in m["who"] if n in world.npcs]
        if len(who) < len(m["who"]) or any(world.npc_anim(n) == "sleep" or world.npc_needs(n).get("sick") or n in world.company
                                           or n in world.at_festival for n in who):
            continue                                       # one of them can't come: nobody waits there alone
        out.update({n: (m["place"], m["who"][n]) for n in who})
    return out


def lines(world, npc_ids, clock_day: int) -> list[str]:
    """What these people know of what is going on between the residents: for the model."""
    npc_ids, out = set(npc_ids), []
    for s in world.stories:
        inside = {s["a"], s["b"], s.get("c")} & npc_ids
        if not s["facts"]:
            continue
        f = s["facts"][-1]
        ago = clock_day - f["d"]
        when = "today" if ago <= 0 else "yesterday" if ago == 1 else f"{ago} days ago"
        if s.get("secret"):
            knows = {s["a"], s.get("c")} & npc_ids
            if knows and s["b"] not in npc_ids:            # never said where the other one can hear it
                out.append(f"- SECRET, known only to {', '.join(sorted(world.npcs[i].name for i in knows if i in world.npcs))} here, told only to a "
                           f"close friend: {f['x']}")
        elif inside or ago >= 1:                           # the town hears of it by the next day
            out.append(f"- ({when}) {f['x']}")
    for a, b, *_ in world.couples:
        if a in world.npcs and b in world.npcs:
            out.append(f"- {world.npcs[a].name} and {world.npcs[b].name} are a couple.")
    return out[:8]
