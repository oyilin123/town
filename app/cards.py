"""Blackjack at the tavern: the rules of the table, and how each townsperson plays.

Everyone plays against the dealer, side by side. Two decks; the dealer stands on every 17 and looks
for blackjack first; blackjack pays 3 to 2; double on any two cards; one split (split aces get one
card each).

How well a townsperson plays depends on their wits (1-5), which belong to the person and never
change, not on their temperament (that decides how much they bet and what they say):

  5  counts cards: works out the best move from the cards still in the shoe, bets more when it is good
  4  by the book: the best move for a full shoe ("basic strategy")
  3  knows the rough rules, forgets the fine points, slips now and then
  2  one rule for everything: never risk going over, or copy the dealer
  1  plays by feeling

They know only what they could see: the dealer's face-down card and the order of the shoe are never
used. The rules decide everything here; no model is asked, so a hand is quick and free.
No Flask in this file.
"""
from __future__ import annotations

import hashlib
import random
from functools import lru_cache

DECKS = 2
RESHUFFLE = 62                      # cards dealt before the shoe is shuffled again
BETS = (0, 2, 4, 10)                # 0 = for matchsticks
MATES = 4                           # townspeople at the table besides you
MOVES = ("hit", "stand", "double", "split")
RANKS = "A23456789TJQK"
FULL = (4 * DECKS,) * 9 + (16 * DECKS,)   # how many of each value: ace, 2..9, ten


# ---------------------------------------------------------------- cards and totals
def shoe(seed: int) -> list[str]:
    cards = [r + s for r in RANKS for s in "SHDC"] * DECKS
    random.Random(seed).shuffle(cards)
    return cards


def value(card: str) -> int:
    """1 = ace ... 10 = ten, jack, queen, king."""
    return min(10, RANKS.index(card[0]) + 1)


def total(cards: list[str]) -> tuple[int, bool]:
    """(best total, whether an ace counts 11 in it)."""
    t = sum(value(c) for c in cards)
    soft = any(value(c) == 1 for c in cards) and t + 10 <= 21
    return (t + 10 if soft else t), soft


def is_blackjack(hand: dict) -> bool:
    return len(hand["cards"]) == 2 and not hand.get("split") and total(hand["cards"])[0] == 21


# ---------------------------------------------------------------- the best move
def _add(t: int, soft: bool, v: int) -> tuple[int, bool]:
    t += v
    if v == 1 and t + 10 <= 21:
        return t + 10, True
    if soft and t > 21:
        return t - 10, False
    return t, soft


@lru_cache(maxsize=512)
def dealer_ends(up: int, p: tuple) -> dict[int, float]:
    """Where the dealer ends up (17..21, 22 = over), knowing they have looked: no blackjack."""
    out = dict.fromkeys(range(17, 23), 0.0)

    def go(t, soft, chance):
        if t >= 17:
            out[min(t, 22)] += chance
            return
        for v in range(1, 11):
            if p[v - 1]:
                go(*_add(t, soft, v), chance * p[v - 1])

    start = _add(0, False, up)
    never = {1: 10, 10: 1}.get(up)                   # the hole card that would have been blackjack
    rest = 1 - (p[never - 1] if never else 0)
    for v in range(1, 11):
        if v != never and p[v - 1]:
            go(*_add(*start, v), p[v - 1] / rest)
    return out


def _stand(t: int, up: int, p: tuple) -> float:
    if t > 21:
        return -1.0
    return sum(c * (1 if d == 22 or t > d else -1 if t < d else 0) for d, c in dealer_ends(up, p).items())


@lru_cache(maxsize=20000)
def _hit(t: int, soft: bool, up: int, p: tuple) -> float:
    return sum(p[v - 1] * _best(*_add(t, soft, v), up, p) for v in range(1, 11) if p[v - 1])


def _best(t: int, soft: bool, up: int, p: tuple) -> float:
    """What a hand is worth, played well from here."""
    if t > 21:
        return -1.0
    return _stand(t, up, p) if t >= 21 else max(_stand(t, up, p), _hit(t, soft, up, p))


def _double(t: int, soft: bool, up: int, p: tuple) -> float:
    return 2 * sum(p[v - 1] * _stand(_add(t, soft, v)[0], up, p) for v in range(1, 11))


def chances(left) -> tuple:
    n = sum(left) or 1
    return tuple(round(x / n, 5) for x in left)


def worth(cards: list[str], up: int, can: list[str], left=FULL) -> dict[str, float]:
    """What each move is worth, in bets, with these cards still to come."""
    p, (t, soft) = chances(left), total(cards)
    out = {"stand": _stand(t, up, p), "hit": _hit(t, soft, up, p)}
    if "double" in can:
        out["double"] = _double(t, soft, up, p)
    if "split" in can:
        v = value(cards[0])
        one = _add(0, False, v)
        if v == 1:                                   # one card on each ace
            each = sum(p[x - 1] * _stand(_add(*one, x)[0], up, p) for x in range(1, 11))
        else:
            each = 0.0
            for x in range(1, 11):
                h = _add(*one, x)
                each += p[x - 1] * max(_best(*h, up, p), _double(*h, up, p))
        out["split"] = 2 * each
    return {k: v for k, v in out.items() if k in can}


def best_move(cards: list[str], up: int, can: list[str], left=FULL) -> str:
    w = worth(cards, up, can, left)
    return max(w, key=w.get)


def unseen(seen: list[str]) -> list[int]:
    """How many of each value are still to come, for someone who watched every card on the table."""
    left = list(FULL)
    for c in seen:
        left[value(c) - 1] -= 1
    return [max(0, x) for x in left]


def true_count(seen: list[str]) -> float:
    """The card counter's number (Hi-Lo): above 0 the shoe is rich in tens and aces, good for players."""
    run = sum(1 if 2 <= value(c) <= 6 else -1 if value(c) in (1, 10) else 0 for c in seen)
    return run / max(0.5, (52 * DECKS - len(seen)) / 52)


# ---------------------------------------------------------------- the townspeople
CLEVER_JOBS = ("doctor", "librar", "teach", "curator", "mayor", "profess", "engineer", "scien", "lawyer",
               "account", "banker", "detective", "astronom")
READS = {5: "counts the cards", 4: "plays by the book", 3: "knows the basics", 2: "has one simple rule",
         1: "plays by feeling"}
READ_AFTER = 5                      # hands together before you can tell how somebody plays


def _hash(npc_id: str, salt: str) -> int:
    return hashlib.sha256(f"{salt}:{npc_id}".encode()).digest()[0]


def wits(npc_id: str, occupation: str) -> int:
    clever = any(j in occupation.lower() for j in CLEVER_JOBS)
    return (4, 5, 5)[_hash(npc_id, "cards") % 3] if clever else (1, 1, 2, 2, 3, 3, 4)[_hash(npc_id, "cards") % 7]


NERVE = {"dramatic": .15, "cheerful": .06, "grumpy": 0.0, "calm": -.04, "lazy": -.12, "shy": -.14}
GUT = {12: .75, 13: .68, 14: .6, 15: .52, 16: .44, 17: .28, 18: .16, 19: .07, 20: .02}


def choose(level: int, temper: str, npc_id: str, cards: list[str], up: int, can: list[str], seen: list[str],
           rng: random.Random) -> str:
    """The move this person makes. `seen`: every card that has been face up since the shuffle."""
    t, soft = total(cards)
    if level >= 5:
        return best_move(cards, up, can, unseen(seen))
    if level == 4:
        return best_move(cards, up, can)
    if level == 3:
        pair = value(cards[0])
        if "split" in can and pair in (1, 8):
            return "split"
        if "double" in can and t == 11 and not soft:
            return "double"
        want = "hit" if t < 12 or (soft and t < 18) or (t < 17 and not 2 <= up <= 6) else "stand"
        if 12 <= t <= 17 and rng.random() < .12:     # "or was it the other way round?"
            want = "stand" if want == "hit" else "hit"
        return want
    if level == 2:
        if _hash(npc_id, "habit") % 2:               # never go over
            return "hit" if t < 12 or (soft and t < 17) else "stand"
        return "hit" if t < 17 else "stand"          # do as the dealer does
    if "split" in can and rng.random() < .35:
        return "split"                               # two hands look better than one
    if "double" in can and rng.random() < .08 + max(0, NERVE.get(temper, 0)):
        return "double"
    if t < 12:
        return "hit"
    return "hit" if t < 21 and rng.random() < GUT[t] + NERVE.get(temper, 0) else "stand"


def wager(level: int, temper: str, seen: list[str], last: int, rng: random.Random) -> int:
    """How much they put down. `last`: what their last hand brought (chasing losses, riding luck)."""
    if level >= 5:                                   # more only when the shoe is in their favour
        c = true_count(seen)
        return 10 if c >= 2 else 4 if c >= 1 else 2
    i = {"dramatic": 3, "cheerful": 2, "grumpy": 2, "lazy": 1, "calm": 1, "shy": 1}.get(temper, 1)
    if level <= 2:
        i += 1 if last and rng.random() < .5 else 0
        i -= 1 if rng.random() < .3 else 0
    return BETS[max(1, min(3, i))]


# what they say at the table: their temperament's words for what just happened
SAY = {
    "cheerful": {"hello": "Pull up a chair! The more the merrier!", "win": "Ha! Drinks are on me! ...Small ones.",
                 "lose": "Oh well! Next one's mine!", "bust": "Whoops! One too many!", "bj": "Blackjack! Did you see that?!",
                 "you_bj": "Blackjack for you! Fantastic!", "you_bust": "Aww, so close!", "no": "Hee, you'll have to ask me nicely!",
                 "bye": "That was fun! Let's do it again!",
                "join": "Is that chair free? Deal me in!", "broke": "That was my last coin! Totally worth it!",
                "sour": "Phew, not my night! I need some air.", "enough": "I'll stop while I'm smiling! Have fun!"},
    "shy": {"hello": "Oh... um, you can sit here.", "win": "Oh... I won?", "lose": "...I thought so.",
            "bust": "Sorry... too many.", "bj": "Um... is this... twenty-one?", "you_bj": "That's... really good.",
            "you_bust": "It happens to me too...", "no": "Um... I'd rather not say...", "bye": "Thank you for... letting me play.",
           "join": "Um... may I take that chair?", "broke": "I... don't have any coins left. Sorry.",
           "sour": "I think... I'd better stop.", "enough": "I'll just... go now. Thank you."},
    "grumpy": {"hello": "Sit down, then. And don't talk through my hand.", "win": "Hmph. About time.",
               "lose": "Rigged. The whole thing.", "bust": "Of course. Of course it is.", "bj": "Twenty-one. Pay up.",
               "you_bj": "Beginner's luck.", "you_bust": "What did you expect?", "no": "Play your own cards.",
               "bye": "You're not the worst at this table.",
              "join": "About time somebody got up. Move over.", "broke": "Cleaned out. Happy now?",
              "sour": "That's it. I've had enough of these cards!", "enough": "I'm done. Don't follow me."},
    "calm": {"hello": "Good to have you with us.", "win": "That went well.", "lose": "It evens out in the end.",
             "bust": "Ah. That was a risk.", "bj": "Twenty-one. How kind.", "you_bj": "Beautifully dealt.",
             "you_bust": "No matter. There is always another hand.", "no": "I'd rather you trusted yourself.",
             "bye": "A pleasant game. Thank you.",
            "join": "If the chair is free, I'll join you.", "broke": "My purse is empty. Good night, all.",
            "sour": "I'm not enjoying this. Better to stop.", "enough": "That will do for me tonight."},
    "dramatic": {"hello": "A challenger approaches the table of destiny!", "win": "Victory! Let the bards sing of it!",
                 "lose": "Ruined! RUINED!", "bust": "Betrayed by a single card!", "bj": "Twenty-one! Fate itself bows to me!",
                 "you_bj": "Fortune's darling! I am sick with envy!", "you_bust": "Oh, the tragedy! I can't look!",
                 "no": "And rob you of your own destiny? Never!", "bye": "We shall meet again across these cards!",
                "join": "An empty chair! Destiny calls me to it!", "broke": "Penniless! I leave with nothing but my honour!",
                "sour": "Enough! These cards have broken my heart!", "enough": "I depart at the height of my powers!"},
    "lazy": {"hello": "Mm, sit wherever.", "win": "Huh. Nice.", "lose": "Eh. Easy come...", "bust": "Oops. Too much effort anyway.",
             "bj": "Oh, hey. Twenty-one.", "you_bj": "Whoa. Nice one.", "you_bust": "Eh, happens.",
             "no": "Mm... thinking's a lot of work.", "bye": "That was all right. Night, or whatever.",
            "join": "Mm, a free chair. Don't mind if I do.", "broke": "Out of coins. Oh well, less to carry.",
            "sour": "Nah. This is getting annoying. I'm off.", "enough": "That's enough thinking for one night."},
}
# other ways to say it, so that two people of the same temperament, or one person twice, differ
MORE = {
    "cheerful": {"win": ["Look at that, a winner!", "Yes! I had a feeling about that one!"],
                 "lose": ["Ha, got me there!", "Never mind, I like the company!"],
                 "bust": ["Too greedy! My own fault!", "And over I go!"], "bj": ["Twenty-one! Somebody pinch me!"],
                 "hello": ["Oh good, a new face at the table!"], "join": ["Ooh, my turn at last!"]},
    "shy": {"win": ["Did I do that right?", "Oh! Um... sorry, everyone."], "lose": ["That's all right...", "I should have stayed quiet."],
            "bust": ["Oh no... I took one too many.", "I knew I shouldn't..."], "bj": ["Oh! I... I think that's the good one."],
            "hello": ["H-hello. We just started."], "join": ["Is it... all right if I sit?"]},
    "grumpy": {"win": ["Took long enough.", "Don't look at me like that. I won it fairly."],
               "lose": ["Typical.", "Who shuffled this?"], "bust": ["Rubbish cards.", "Bah."], "bj": ["There. That's how it's done."],
               "hello": ["Another one. Fine. Sit."], "join": ["Let me show you how it's played."]},
    "calm": {"win": ["Patience pays.", "A fair hand."], "lose": ["So it goes.", "Well played, Henry."],
             "bust": ["One card too far.", "I might have waited."], "bj": ["Well, would you look at that."],
             "hello": ["Please, sit. There is no hurry."], "join": ["I have watched long enough. May I?"]},
    "dramatic": {"win": ["The crowd goes wild! ...You may clap.", "I was born for this table!"],
                 "lose": ["The cards conspire against me!", "Tell my family I was brave!"],
                 "bust": ["Oh, cruel, cruel ten!", "I flew too close to twenty-one!"], "bj": ["Behold! Perfection, in two cards!"],
                 "hello": ["Ah! At last, an audience!"], "join": ["Make way! The star has arrived!"]},
    "lazy": {"win": ["Didn't even have to try.", "Oh. I won. Neat."], "lose": ["Meh.", "Can't win them all. Can't be bothered to."],
             "bust": ["Should've just sat still.", "Yeah... that was one too many."], "bj": ["Twenty-one, first try. No work at all."],
             "hello": ["Oh, hi. Chair's free, I think."], "join": ["Well, I was standing anyway."]},
}
CHATTY = {"cheerful": .5, "shy": .15, "grumpy": .3, "calm": .25, "dramatic": .6, "lazy": .2}


# ---------------------------------------------------------------- who gets up, and why
# Everybody brings some coins for the evening and a mood. Out of coins: they have to go. Losing spoils the
# mood (some take it worse than others), winning mends it, and it settles a little between rounds; below
# SOUR they have had enough. And now and then somebody simply stops, a clever one rather when ahead.
SOUR = 15
TAKES_IT = {"cheerful": 7, "shy": 11, "grumpy": 14, "calm": 7, "dramatic": 15, "lazy": 8}


def purse(npc_id: str, day: int) -> int:
    """The coins somebody brings to the table that evening."""
    return 12 + 4 * (_hash(npc_id, f"purse {day}") % 8)


def leaving(t: dict, rng: random.Random) -> list[tuple[dict, str]]:
    """After a round: who gets up, and why ("broke", "sour" or "enough"). Out of coins: all of them;
    otherwise one at a time, so a table never empties at a stroke."""
    mates = [s for s in t["seats"] if s["id"] != "you" and s["n"]]
    out = [(s, "broke") for s in mates if s["purse"] < BETS[1]]
    if not out:
        out = [(s, "sour") for s in sorted(mates, key=lambda s: s["spirit"]) if s["spirit"] < SOUR and s["last"] < 0][:1]
    if not out:
        out = [(s, "enough") for s in mates if s["n"] >= 5
               and rng.random() < (.09 if s["wits"] >= 4 and s["net"] >= 12 else .015)][:1]
    return out


def say(temper: str, what: str, who: str = "", n: int = 0) -> str:
    """n: the round, so the next time it is another line."""
    temper = temper if temper in SAY else "calm"
    lines = [SAY[temper][what]] + MORE[temper].get(what, [])
    return lines[(n + _hash(who, "line")) % len(lines)]


def reason(level: int, npc_id: str, move: str, cards: list[str], up: int, seen: list[str]) -> str:
    """What they answer when you ask what to do: as clever, or as silly, as they are."""
    t, dealer = total(cards)[0], "an ace" if up == 1 else "an eight" if up == 8 else f"a {up}"
    word = {"hit": "Take a card", "stand": "Stay as you are", "double": "Double it", "split": "Split them"}[move]
    if level >= 5:
        c = true_count(seen)
        shoe_ = "The tens are still in the shoe" if c >= 1 else "Most of the tens are gone" if c <= -1 else "The shoe is even"
        return f"{word}. {shoe_}, and it's {t} against {dealer}."
    if level == 4:
        return f"{word}. {t} against {dealer}: the book is clear on that."
    if level == 3:
        return f"{word}, I think. {t} against {dealer}... yes, I'm fairly sure."
    if level == 2:
        return f"{word}. " + ("Never go over, that's my rule!" if _hash(npc_id, "habit") % 2 else "The dealer goes to seventeen, so I do too.")
    return f"{word}! " + ("I've got a good feeling." if move != "stand" else "My knee says stop.")


# ---------------------------------------------------------------- the table
# A plain dict, kept with the player's save (never shown whole: it holds the shoe):
#   seats   [{id, name, wits, temper, net, last, n, purse, spirit, calm}] in order, you are "you"
#           (purse = coins they have left, spirit = their mood at the table, calm = where it settles)
#   hands   [{who, cards, bet, state: "" | stand | bust | done, split, doubled, pay}] in playing order
#   dealer  [cards]; phase "bet" | "play"; turn = index of your hand while you play
def new_table(loc: str, dealer: str | None, mates: list[dict], seed: int) -> dict:
    t = {"loc": loc, "dealer_id": dealer, "seed": seed, "pos": 0, "n": 0, "phase": "bet", "turn": None,
         "hands": [], "dealer": [], "seats": []}
    set_mates(t, mates)
    return t


def set_mates(t: dict, mates: list[dict]) -> tuple[list[str], list[str]]:
    """Who sits there now: whoever stays keeps their place, whoever is new takes a chair that came free.
    Returns (came, went)."""
    ids = {m["id"]: m for m in mates}
    old = {s["id"]: s for s in t["seats"]}
    went = [i for i in old if i != "you" and i not in ids]
    new = [dict(id=m["id"], name=m["name"], wits=m["wits"], temper=m["temper"], net=0, last=0, n=0,
                purse=m.get("purse", 10 ** 6), spirit=m.get("mood", 60), calm=m.get("mood", 60))
           for m in mates if m["id"] not in old][:MATES - sum(i in ids for i in old)]
    came = [s["id"] for s in new]
    if not old:
        t["seats"] = new[:2] + [dict(id="you", name="You", net=0, last=0, n=0)] + new[2:]    # you sit in the middle
        return came, went
    seats = [s if s["id"] == "you" or s["id"] in ids else new.pop(0) if new else None for s in t["seats"]]
    t["seats"] = [s for s in seats if s]
    for s in new:                                    # more than before: on the emptier side of you
        i = next(k for k, x in enumerate(t["seats"]) if x["id"] == "you")
        t["seats"].insert(0 if i < len(t["seats"]) - 1 - i else len(t["seats"]), s)
    return came, went


def seen_cards(t: dict) -> list[str]:
    """Everything face up since the shuffle: not the dealer's hidden card."""
    out = shoe(t["seed"])[: t["pos"]]
    if t["phase"] == "play" and len(t["dealer"]) > 1:
        out.remove(t["dealer"][1])
    return out


def moves(t: dict, hand: dict) -> list[str]:
    can = ["hit", "stand"]
    if len(hand["cards"]) == 2:
        can.append("double")
        if not hand.get("split") and value(hand["cards"][0]) == value(hand["cards"][1]):
            can.append("split")
    return can


class Play:
    """One request at the table: changes `t`, collects `events` for the page to show one by one."""

    def __init__(self, t: dict):
        self.t, self.events = t, []
        self.rng = random.Random(f"{t['seed']}:{t['pos']}:{t['n']}")
        self.cards = shoe(t["seed"])
        self.said = 0

    def seat(self, who: str) -> dict:
        return next(s for s in self.t["seats"] if s["id"] == who)

    def draw(self) -> str:
        c = self.cards[self.t["pos"]]
        self.t["pos"] += 1
        return c

    def give(self, i: int) -> None:
        h, c = self.t["hands"][i], self.draw()
        h["cards"].append(c)
        self.events.append(dict(t="card", hand=i, card=c, total=total(h["cards"])[0]))

    def speak(self, who: str, what: str, sure: bool = False) -> None:
        s = self.seat(who)
        if sure or (self.said < 2 and self.rng.random() < CHATTY.get(s["temper"], .25)):
            self.said += 1
            self.events.append(dict(t="say", who=who, text=say(s["temper"], what, who, self.t["n"])))

    # ---- a round
    def deal(self, bet: int, new_seed: int) -> None:
        t = self.t
        if t["pos"] >= RESHUFFLE:
            t["seed"], t["pos"] = new_seed, 0
            self.cards = shoe(new_seed)
            self.events.append(dict(t="shuffle"))
        seen = seen_cards(t)
        t["hands"], t["dealer"], t["turn"], t["phase"] = [], [], None, "play"
        t["n"] += 1
        for s in t["seats"]:
            b = bet if s["id"] == "you" else max(x for x in BETS if x <= min(s["purse"], wager(s["wits"], s["temper"], seen, s["last"], self.rng)))
            t["hands"].append(dict(who=s["id"], cards=[], bet=b, state=""))
            self.events.append(dict(t="bet", hand=len(t["hands"]) - 1, who=s["id"], bet=b))
        for k in range(2):
            for i in range(len(t["hands"])):
                self.give(i)
            t["dealer"].append(self.draw())
            self.events.append(dict(t="dealer", card=t["dealer"][0] if k == 0 else None))
        for h in t["hands"]:
            if is_blackjack(h):
                h["state"] = "done"
                self.speak(h["who"], "bj", True) if h["who"] != "you" else self.around("you_bj")
        if total(t["dealer"])[0] == 21:              # the dealer looked: it is over before it began
            return self.finish()
        self.go_on()

    def around(self, what: str) -> None:
        """Somebody at the table has something to say about your hand."""
        mates = [s["id"] for s in self.t["seats"] if s["id"] != "you"]
        if mates:
            self.speak(self.rng.choice(mates), what)

    def go_on(self) -> None:
        """Play on until it is your turn, or the round is over."""
        t = self.t
        i = 0
        while i < len(t["hands"]):
            h = t["hands"][i]
            if h["state"]:
                i += 1
                continue
            if h["who"] == "you":
                t["turn"] = i
                self.events.append(dict(t="turn", hand=i))
                return
            s = self.seat(h["who"])
            down = sum(x["bet"] for x in t["hands"] if x["who"] == s["id"])
            can = [m for m in moves(t, h) if m in ("hit", "stand") or s["purse"] - down >= h["bet"]]
            self.move(i, choose(s["wits"], s["temper"], s["id"], h["cards"], value(t["dealer"][0]), can,
                                seen_cards(t), self.rng))
        t["turn"] = None
        self.finish()

    def move(self, i: int, what: str) -> None:
        t, h = self.t, self.t["hands"][i]
        self.events.append(dict(t="act", hand=i, who=h["who"], act=what))
        if what == "split":
            c = h["cards"].pop()
            h["split"] = True
            t["hands"].insert(i + 1, dict(who=h["who"], cards=[c], bet=h["bet"], state="", split=True))
            self.events.append(dict(t="split", hand=i))
            for k in (i, i + 1):
                self.give(k)
                if value(c) == 1 or total(t["hands"][k]["cards"])[0] == 21:
                    t["hands"][k]["state"] = "stand"
            return
        if what == "stand":
            h["state"] = "stand"
            return
        if what == "double":
            h["bet"], h["doubled"] = h["bet"] * 2, True
            self.events.append(dict(t="bet", hand=i, who=h["who"], bet=h["bet"]))
        self.give(i)
        n = total(h["cards"])[0]
        if n > 21:
            h["state"] = "bust"
            self.events.append(dict(t="bust", hand=i))
            self.speak(h["who"], "bust") if h["who"] != "you" else self.around("you_bust")
        elif what == "double" or n == 21:
            h["state"] = "stand"

    def finish(self) -> None:
        t = self.t
        self.events.append(dict(t="reveal", card=t["dealer"][1], total=total(t["dealer"])[0]))
        if any(h["state"] == "stand" for h in t["hands"]):       # somebody is still in: the dealer plays
            while total(t["dealer"])[0] < 17:
                t["dealer"].append(self.draw())
                self.events.append(dict(t="dealer", card=t["dealer"][-1], total=total(t["dealer"])[0]))
        d, dealer_bj = total(t["dealer"])[0], len(t["dealer"]) == 2 and total(t["dealer"])[0] == 21
        won = dict.fromkeys((s["id"] for s in t["seats"]), 0)
        for i, h in enumerate(t["hands"]):
            n, bj = total(h["cards"])[0], is_blackjack(h)
            if n > 21:
                h["result"], net = "bust", -h["bet"]
            elif bj and not dealer_bj:
                h["result"], net = "blackjack", h["bet"] * 3 // 2
            elif dealer_bj and not bj or (d <= 21 and n < d):
                h["result"], net = "lose", -h["bet"]
            elif d > 21 or n > d:
                h["result"], net = "win", h["bet"]
            else:
                h["result"], net = "push", 0
            h["net"] = net
            won[h["who"]] += net
            self.events.append(dict(t="result", hand=i, result=h["result"], net=net))
        for s in t["seats"]:
            s["net"], s["last"], s["n"] = s["net"] + won[s["id"]], won[s["id"]], s["n"] + 1
            if s["id"] != "you":
                s["purse"] += s["last"]
                felt = (s["last"] > 0) - (s["last"] < 0)
                s["spirit"] += felt * (TAKES_IT.get(s["temper"], 9) if felt < 0 else 9)
                s["spirit"] = min(100, s["spirit"] + max(-2, min(2, s["calm"] - s["spirit"])))   # they pull themselves together
        for s in sorted(t["seats"], key=lambda s: -abs(s["last"])):
            if s["id"] != "you" and s["last"] and not any(h["who"] == s["id"] and h["result"] in ("bust", "blackjack") for h in t["hands"]):
                self.speak(s["id"], "win" if s["last"] > 0 else "lose")
        t["phase"], t["turn"] = "bet", None

    def farewells(self) -> list[tuple[dict, str]]:
        """After a round: who gets up now. They say so; the caller finds somebody for the chair."""
        out = leaving(self.t, self.rng)
        for s, why in out:
            self.events.append(dict(t="say", who=s["id"], text=say(s["temper"], why)))
            self.events.append(dict(t="went", who=s["id"], name=s["name"], why=why))
        return out


def staked(t: dict) -> int:
    """The coins you have on the table right now."""
    return sum(h["bet"] for h in t["hands"] if h["who"] == "you")


def back(t: dict) -> int:
    """The coins that come back to you when the round is over: what you put down, plus or minus."""
    return sum(h["bet"] + h["net"] for h in t["hands"] if h["who"] == "you")


def view(t: dict, coins: int, known: dict) -> dict:
    """The table as you see it. known: {npc id: hands you have played together, ever}"""
    hidden = t["phase"] == "play"
    mine = t["hands"][t["turn"]] if t["turn"] is not None else None
    can = [m for m in moves(t, mine) if m in ("hit", "stand") or coins >= mine["bet"]] if mine else []
    dealt = t["dealer"][:1] + [None] if hidden and t["dealer"] else t["dealer"]
    return dict(location_id=t["loc"], dealer_id=t["dealer_id"], phase=t["phase"], turn=t["turn"], can=can,
                bets=list(BETS), left=52 * DECKS - t["pos"], hands_played=t["n"],
                dealer=dict(cards=dealt, total=total([c for c in dealt if c])[0] if dealt else 0),
                seats=[dict(id=s["id"], name=s["name"], net=s["net"],
                            read=READS[s["wits"]] if s["id"] != "you" and known.get(s["id"], 0) >= READ_AFTER else None)
                       for s in t["seats"]],
                hands=[dict(who=h["who"], cards=h["cards"], bet=h["bet"], total=total(h["cards"])[0], soft=total(h["cards"])[1],
                            state=h["state"], result=h.get("result"), net=h.get("net")) for h in t["hands"]])


WHY = {"broke": " I had no coins left and had to get up.", "sour": " I got fed up with my cards and left the table."}


def memory_text(t: dict, seat: dict, where: str, why: str = "") -> str:
    """What someone at the table remembers of the evening."""
    you = next(s for s in t["seats"] if s["id"] == "you")
    how = lambda n: f"won {n} coins" if n > 0 else f"lost {-n} coins" if n < 0 else "broke even"
    n = seat["n"]
    return f"We played blackjack together at {where}: {n} hand{'s' if n != 1 else ''}. I {how(seat['net'])}, they {how(you['net'])}.{WHY.get(why, '')}"
