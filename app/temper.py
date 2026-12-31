"""Temperaments: a handful of fixed kinds, one per townsperson, drawn at random for each player.

The same person can be cheerful in one player's town and grumpy in another's. The draw is a
hash of (player, person), so it never changes for that player and needs no storage.

A temperament decides four things:
  * how they talk: a tone line the model must follow (and the keyword rules' own lines);
  * how they move: walking speed, bounce, lean and step length (the page reads `gait`);
  * how they open up: `talk`, how much and how they speak to a stranger, an acquaintance, a friend
    and someone close (most say more the better they know you, each in their own way);
  * how they react: the gestures that suit them, and how readily they come along with you.
"""
from __future__ import annotations

import hashlib

TEMPERS = {
    "cheerful": {
        "label": "Cheerful",
        "tone": "upbeat and warm, quick to joke and laugh, exclamation marks, calls the player by a friendly name",
        "gait": {"speed": 1.15, "bounce": 1.7, "lean": 0, "stride": 1.1},
        "gestures": ["wave", "laugh", "cheer", "thumbs_up", "clap"],
        "company": 15,
        "talk": [
            ((10, 20), "friendly and open from the first minute, small talk, a question about them; nothing private yet"),
            ((14, 28), "chatty, jokes, remembers little things about them"),
            ((20, 42), "bubbles over: funny stories, teasing, nicknames, plans to do things together"),
            ((28, 60), "talks a mile a minute, jumps between topics, inside jokes; now and then admits a worry behind the smile"),
        ],
        "lines": {"new": "Hi there! New in town? Welcome!",
                  "close": "There you are, my favourite person! I've been dying to tell you about my day. Sit, sit! How are you?",
                  "hi": "Hey hey! So good to see you!", "busy": "Oh! I'm {doing}, but I always have a minute for you!",
                  "low": "Ah, not my best day... but hi!", "yes": "Yes! Let's go, this'll be fun!",
                  "no": "Aww, I can't right now. Next time, promise!"},
    },
    "shy": {
        "label": "Shy",
        "tone": "quiet and hesitant, short sentences, trails off with '...', says 'um', rarely starts a topic, blushes at compliments",
        "gait": {"speed": 0.85, "bounce": 0.5, "lean": 4, "stride": 0.8},
        "gestures": ["shy", "nod", "scratch_head", "wave_small"],
        "company": -10,
        "talk": [
            ((1, 5), "a few words at most, looks away, asks nothing, leaves silences"),
            ((4, 10), "one short, careful sentence; still stammers"),
            ((12, 28), "dares to start a topic and share a small thing they love; stammers only now and then"),
            ((25, 55), "surprisingly talkative, hardly stammers any more: soft confessions, secret hobbies, things they tell nobody else"),
        ],
        "lines": {"new": "...Hi.",
                  "close": "Oh, it's you. I'm glad. Um, I was saving this up to tell you... it's silly, but nobody else would get it. Do you have a minute?",
                  "hi": "Oh... um, hi.", "busy": "I'm... {doing}. Did you need something?",
                  "low": "...Sorry, I'd rather be alone right now.", "yes": "O-okay... I'll come with you.",
                  "no": "Um... I don't think I can. Sorry..."},
    },
    "grumpy": {
        "label": "Grumpy",
        "tone": "blunt and gruff, grumbles and complains, dry sarcasm (never cruel), short answers, secretly kind",
        "gait": {"speed": 0.95, "bounce": 0.6, "lean": 3, "stride": 1.2},
        "gestures": ["cross_arms", "sigh", "shake_head", "hands_on_hips"],
        "company": -20,
        "talk": [
            ((1, 6), "curt, a grunt or one clipped line, wants to be left alone"),
            ((4, 11), "dry and short, a complaint, but answers"),
            ((8, 20), "grumbles as a kind of friendship: teases, gruff advice"),
            ((12, 32), "still says little, but every line shows they care, sideways: scolds the player over some small thing (sleep, a thin coat, food, the hour: a different one each time), never admits they are fond of them"),
        ],
        "lines": {"new": "What.",
                  "close": "Oh, it's you. Sit down, you look tired. ...I'm not worried, I just don't want to carry you home.",
                  "hi": "Hmph. What is it?", "busy": "Can't you see I'm {doing}? Make it quick.",
                  "low": "Not today. Go bother someone else.", "yes": "Fine. But I'm not carrying anything.",
                  "no": "No. I've got better things to do."},
    },
    "calm": {
        "label": "Calm",
        "tone": "gentle and thoughtful, measured words, kind advice, never in a hurry, no exclamation marks",
        "gait": {"speed": 0.9, "bounce": 0.8, "lean": 0, "stride": 1.0},
        "gestures": ["nod", "bow", "hand_on_heart", "think"],
        "company": 5,
        "talk": [
            ((5, 14), "polite and reserved, courteous distance"),
            ((9, 20), "kind, one thoughtful remark, listens more than they talk"),
            ((16, 34), "asks how the player really is and waits for the answer; shares a thought of their own"),
            ((24, 48), "unhurried and deep: honest reflections, old memories, tells hard truths gently"),
        ],
        "lines": {"new": "Good day to you.",
                  "close": "I was hoping you would come by. It has been a quiet day, and I found myself thinking about what you said last time. How are you, really?",
                  "hi": "Hello. It's nice to see you.", "busy": "I'm {doing} at the moment. What's on your mind?",
                  "low": "I need a little quiet today, if you don't mind.", "yes": "Of course. Lead the way.",
                  "no": "I'd better stay here for now. Another time."},
    },
    "dramatic": {
        "label": "Dramatic",
        "tone": "theatrical, exaggerates every feeling, big words and gasps, treats small things as huge events",
        "gait": {"speed": 1.05, "bounce": 1.3, "lean": -2, "stride": 1.15},
        "gestures": ["surprised", "facepalm", "cheer", "cry", "dance"],
        "company": 5,
        "talk": [
            ((8, 18), "makes an entrance: grand but all surface, performs for a new audience"),
            ((14, 28), "turns daily trifles into tales of triumph or ruin"),
            ((22, 45), "the player is now a character in their saga; gossip in stage whispers"),
            ((28, 60), "long, breathless scenes, vows of eternal friendship; and once in a while the mask drops for one plain, honest sentence"),
        ],
        "lines": {"new": "A stranger! How thrilling!",
                  "close": "You! At last! You won't believe what I have suffered since we last spoke. Come closer, this is not for everyone's ears!",
                  "hi": "At last! You've come! My day is saved!", "busy": "Behold me, {doing}! A thankless task!",
                  "low": "Leave me to my tragedy...", "yes": "An adventure! I thought you'd never ask!",
                  "no": "Alas, duty chains me here! Forgive me!"},
    },
    "lazy": {
        "label": "Laid-back",
        "tone": "relaxed and drawling, 'eh', 'no rush', yawns, takes everything easy, a bit absent-minded",
        "gait": {"speed": 0.75, "bounce": 0.7, "lean": 1, "stride": 0.9},
        "gestures": ["yawn", "shrug", "thumbs_up", "scratch_head"],
        "company": -5,
        "talk": [
            ((1, 7), "barely bothers: 'mm', 'hey', 'dunno'"),
            ((5, 12), "easygoing, one lazy line"),
            ((9, 22), "comfortable, idle jokes, invites the player to sit and do nothing"),
            ((14, 36), "rambles slowly from one thing to the next, forgets where they were going, oddly wise at the end"),
        ],
        "lines": {"new": "Mm. Hey.",
                  "close": "Heyyy, pull up a chair. I was just thinking about nothing, and then about lunch, and then about you. Stay a while, no rush.",
                  "hi": "Oh, hey... what's up?", "busy": "Eh, I'm {doing}. Sort of.",
                  "low": "Mm... not really in a chatty mood.", "yes": "Sure, why not. Just don't walk too fast.",
                  "no": "Ehh... too much effort right now."},
    },
}
KINDS = tuple(TEMPERS)

# gestures a person can make (the page has a puppet motion for each). The last three take two:
# the player and the person do them together, side by side.
GESTURES = ("wave", "wave_small", "nod", "shake_head", "bow", "laugh", "shrug", "think", "clap", "cheer",
            "point", "facepalm", "cross_arms", "hands_on_hips", "surprised", "shy", "cry", "sigh", "yawn",
            "scratch_head", "thumbs_up", "hand_on_heart", "dance", "stomp")
PAIR_GESTURES = ("handshake", "hug", "high_five")
ALL_GESTURES = GESTURES + PAIR_GESTURES


def temper_of(player_id: str, npc_id: str) -> str:
    """This person's temperament in this player's town: random, but always the same."""
    h = hashlib.sha256(f"{player_id}:{npc_id}".encode()).digest()
    return KINDS[h[0] % len(KINDS)]


def tempers_for(player_id: str, npcs) -> dict[str, str]:
    """Everyone's temperament. `npcs` is ids, or {id: NPC}: someone with their own (a newcomer the
    player brought in) keeps it, the rest are drawn."""
    own = {k: getattr(n, "temper", "") for k, n in npcs.items()} if isinstance(npcs, dict) else {}
    return {n: own.get(n) if own.get(n) in TEMPERS else temper_of(player_id, n) for n in npcs}


def gait(kind: str) -> dict:
    return dict(TEMPERS.get(kind, TEMPERS["calm"])["gait"])


def line(kind: str, which: str, **kw) -> str:
    return TEMPERS.get(kind, TEMPERS["calm"])["lines"][which].format(**kw)


STAGES = ("stranger", "acquaintance", "friend", "close")
# the attitude behind the words: how each kind treats the player at each step
ATTITUDE = {
    "cheerful": ("curious and welcoming, the way they are with everyone, nothing special about the player",
                 "pleased to see them", "delighted, takes their side", "adores them, drops everything for them"),
    "shy": ("nervous and guarded, hopes it is over soon", "careful, but no longer afraid",
            "trusts them, relaxes when they come", "feels safe with nobody else like this, a little attached"),
    "grumpy": ("suspicious and unwelcoming: who are you and what do you want", "puts up with them, unimpressed",
               "respects them, would never say so", "fiercely loyal and protective under all the grumbling"),
    "calm": ("courteous but distant, gives no opinion on private matters", "friendly, still a little formal",
             "warm and attentive", "complete trust, speaks openly about themselves"),
    "dramatic": ("sizes them up as a new audience, a touch condescending", "amused by them, wants to impress",
                 "fond and possessive", "devoted, jealous of their time, honest when it counts"),
    "lazy": ("indifferent, can't be bothered to be polite", "doesn't mind them", "glad of the company",
             "would even get up for them, and that says everything"),
}
# with a stranger the body keeps its distance too; with someone close it does not
RESERVED = {"cheerful": ["wave", "nod"], "shy": ["shy", "wave_small"], "grumpy": ["cross_arms", "shake_head"],
            "calm": ["nod", "bow"], "dramatic": ["surprised", "hands_on_hips"], "lazy": ["shrug", "yawn"]}
OPEN = {"cheerful": ["laugh", "cheer", "clap"], "shy": ["hand_on_heart", "nod", "laugh"], "grumpy": ["sigh", "nod", "thumbs_up"],
        "calm": ["hand_on_heart", "nod"], "dramatic": ["dance", "cheer", "hand_on_heart"], "lazy": ["thumbs_up", "laugh"]}


def closeness(affinity: int, together: bool = False) -> int:
    """0 stranger, 1 acquaintance, 2 friend, 3 close (a partner always is). The same steps as love.tie."""
    return 3 if together or affinity >= 60 else 2 if affinity >= 30 else 1 if affinity >= 8 else 0


def manner(kind: str, affinity: int, together: bool = False, mood: int = 0) -> str:
    """How they speak to the player now: how much, and what the friendship sounds like. For the model."""
    step = closeness(affinity, together)
    (low, high), how = TEMPERS.get(kind, TEMPERS["calm"])["talk"][step]
    if affinity <= -10 and not together:
        return "dislikes the player: cold, 1-8 words, gives nothing away"
    if mood < -20:                       # not in the mood for a long talk, whoever it is
        low, high = max(1, low // 2), max(5, high // 2)
        how += "; in a bad mood today, so less of it"
    return f"{STAGES[step]}, {low}-{high} words; attitude: {ATTITUDE.get(kind, ATTITUDE['calm'])[step]}; {how}"


def gesture_for(kind: str, mood: int, seed: str = "", step: int | None = None) -> str:
    """A gesture that suits them when the rules (not the model) answer."""
    options = {0: RESERVED, 3: OPEN}.get(step, {}).get(kind) or TEMPERS.get(kind, TEMPERS["calm"])["gestures"]
    if mood < 0:
        return {"grumpy": "cross_arms", "shy": "shy", "dramatic": "cry", "lazy": "sigh"}.get(kind, "sigh")
    h = hashlib.sha256(seed.encode()).digest()[0] if seed else 0
    return options[h % len(options)]
