"""Game rules: clock, the "brain" that turns a player's sentence into ONE action,
the validator every action must pass, and the code that applies it.

    text --brain--> action JSON --validate_action--> apply --> changes + log

The brain here is a rule-based stand-in (dev-approach: "fake AI first, real model later").
The next stage swaps in an LLM that must return the same JSON; it goes
through the same validate_action, so a bad LLM answer can never break the world.
No Flask in this file.
"""
from __future__ import annotations

import re
import secrets
import time
from dataclasses import dataclass, field

from . import bag as bags, family, life, love, temper
from .models import ACTIONS, NPC, Location, now_iso
from .townmap import door_point

# ---------------------------------------------------------------- clock
# One real second = one game minute, so a game day lasts 24 real minutes and
# you can watch NPCs walk to work, lunch and home while you play.
GAME_DAY_MINUTES = 24 * 60


def game_minutes(real_seconds: float | None = None, speed: float = 1.0) -> int:
    t = time.time() if real_seconds is None else real_seconds
    return int(t * speed) % GAME_DAY_MINUTES


def game_abs_minutes(real_seconds: float | None = None, speed: float = 1.0) -> int:
    """Game minutes since the start of game time (day number = this // 1440)."""
    t = time.time() if real_seconds is None else real_seconds
    return int(t * speed)


# Every player has their own world, so every player has their own clock, kept in their save:
#     {"game": game minute at "real", "real": real seconds, "speed": game minutes per real second,
#      "seen": last time a page was open}
# Time stands still while nobody is playing: a gap longer than IDLE_PAUSE is skipped.
SPEEDS = (0, 0.5, 1, 2, 5, 20)           # 0 = paused; the buttons over the map
IDLE_PAUSE = 90                          # real seconds
START_MINUTE = GAME_DAY_MINUTES + 8 * 60  # a new save starts on day 1 at 08:00


def new_clock(now: float, speed: float = 1.0) -> dict:
    return {"game": START_MINUTE, "real": now, "speed": speed, "seen": now}


def clock_now(c: dict, now: float) -> float:
    """Absolute game minute of clock `c` at real time `now`."""
    return c["game"] + max(0.0, now - c["real"]) * c["speed"]


def touch_clock(c: dict, now: float) -> dict:
    """The player is here at `now`. If they were away (no page open) the world waited for them."""
    c = dict(c)
    if now - c.get("seen", now) > IDLE_PAUSE:
        c["game"], c["real"] = clock_now(c, c["seen"]), now
    c["seen"] = now
    return c


def set_speed(c: dict, speed: float, now: float) -> dict:
    if speed not in SPEEDS:
        raise ValueError(f"speed must be one of {SPEEDS}")
    return {"game": clock_now(c, now), "real": now, "speed": speed, "seen": now}


def fmt_duration(minutes: int) -> str:
    h, m = divmod(int(minutes), 60)
    return f"{h} h {m} min" if h and m else f"{h} h" if h else f"{m} min"


def busy_fn(busy: dict) -> dict:
    """The building function someone is busy with (a sleep has its own length and effects)."""
    fn = dict(life.FUNCTIONS[busy["fn"]], id=busy["fn"])
    if busy.get("item") in bags.ITEMS:                 # something from the backpack
        i = bags.ITEMS[busy["item"]]
        fn.update(icon=i["icon"], label=f"{item_verb(busy['item'])[1]} {i['name']}", effects=i["effects"])
    return dict(fn, effects=busy["effects"]) if busy.get("effects") else fn


def item_verb(item: str) -> tuple[str, str]:
    """What you did with it and what you are doing: ("drank", "Drinking")."""
    i = bags.ITEMS[item]
    if i["use"] == "eat":
        return ("drank", "Drinking") if item in ("coffee", "tea", "wine") else ("ate", "Eating")
    return ("read", "Reading") if i["use"] == "read" else ("played with", "Playing with")


def finish_use(needs: dict, since: int, busy: dict, locations: dict) -> tuple[dict, str]:
    """The player finishes what they were busy with (at busy["until"]).
    Needs drift over the time it took (no energy loss while sleeping), then the effects land.
    Returns (new needs, log line)."""
    fn = busy_fn(busy)
    after = life.busy_needs(needs, busy["until"] - since, fn)
    changed = [f"{k} {'+' if v > 0 else ''}{v}" for k, v in fn["effects"].items()]
    extra = " You feel better, the sickness is gone." if fn.get("cures") and needs["sick"] else ""
    loc = locations.get(busy["loc"])
    where = f" at {place_name(loc)}" if loc else ""
    did = life.DID[fn["id"]]
    if busy.get("item") in bags.ITEMS:
        did, where = f"{item_verb(busy['item'])[0]} the {bags.ITEMS[busy['item']]['name']}", ""
    got = f" You earned {life.wage(fn)} coins." if life.wage(fn) else ""
    if fn.get("gives"):
        got += f" You have {bags.ITEMS[fn['gives']]['name']} in your backpack now."
    return after, f"You {did}{where} ({', '.join(changed)}).{extra}{got}"


def fmt_hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


# ---------------------------------------------------------------- ids
_last_us = 0


def new_id(prefix: str) -> str:
    """Time-ordered id: later ids sort after earlier ones as plain strings.
    Microsecond timestamp, bumped by 1 if two ids land in the same microsecond,
    plus a random tail so two server instances don't collide."""
    global _last_us
    _last_us = max(time.time_ns() // 1000, _last_us + 1)
    return f"{prefix}_{_last_us:016d}{secrets.token_hex(2)}"


# ---------------------------------------------------------------- world view
@dataclass
class World:
    """Read-only snapshot the brain and validator work on."""
    locations: dict[str, Location]
    npcs: dict[str, NPC]
    game_time: str
    player_location: str
    affinity: dict[str, int] = field(default_factory=dict)   # npc id -> affinity to player
    days: dict = field(default_factory=dict)            # npc id -> life.NPCDay (needs, errand)
    player_needs: dict = field(default_factory=life.fresh_needs)
    player_home: str = "player_home"
    met: frozenset = frozenset()     # people you are standing next to out on the street
    beside: tuple = ()                # inside a place: who the page shows within a step or two of the player, closest first
    doing: dict = field(default_factory=dict)   # {npc_id: what the page shows them doing}, a key of DOING
    talking: frozenset = frozenset()  # two people in the middle of a chat with each other: not to be interrupted
    tempers: dict = field(default_factory=dict)   # npc id -> temperament in this player's town (app/temper.py)
    # who is with the player: npc id -> {"kind": "follow" | "come", "place", "until"} (app/api.py keeps it)
    company: dict = field(default_factory=dict)
    # keeping out of someone's way (app/social.py): npc id -> (place, activity)
    avoid: dict = field(default_factory=dict)
    festival: dict | None = None      # today's or the next festival (app/festivals.py), with "in_days"
    at_festival: frozenset = frozenset()   # who is at the festival right now
    bonds: dict = field(default_factory=dict)   # changes to how townspeople feel about each other
    fed: frozenset = frozenset()      # who gave the player something to eat in the last FED_WAIT minutes
    talks: dict = field(default_factory=dict)   # npc id -> how often the player chatted with them today
    gifted: frozenset = frozenset()   # who already got a present from the player today
    money: int | None = None          # the player's coins (None: not counted, everything is free)
    bag: dict | None = None           # their backpack {item id: count} (None: not looked at)
    love: dict = field(default_factory=dict)    # app/love.py: {npc id: {"stage", "romance", "since", "flirts"}}
    notes: dict = field(default_factory=dict)   # what the player wrote about people
    gave: frozenset = frozenset()     # who already gave the player something today
    day: int = 1                      # game day, from 1
    birthdays: frozenset = frozenset()   # whose birthday is today
    wished: frozenset = frozenset()   # who the player already wished a happy birthday today
    my_birthday: bool = False         # today is the player's
    stories: list = field(default_factory=list)   # what is going on between the residents (app/stories.py)
    couples: list = field(default_factory=list)   # [[npc id, npc id, since day]]
    meets: dict = field(default_factory=dict)     # npc id -> (place, activity): a story brings them together now
    offer: str = ""                   # a friend just asked the player along: said to the model
    can_marry: bool = True            # a guest's town is not saved: no wedding there
    _resting: dict | None = None

    def resting(self) -> dict[str, list[str]]:
        """The shops whose people all have the day off today (app/routine.py): {place: names}."""
        if self._resting is None:
            from . import routine
            self._resting = routine.resting(self.npcs.values(), self.day - 1, self.locations)     # (it counts days from 0)
        return self._resting

    def is_open(self, loc) -> bool:
        return life.is_open(loc, self.game_time) and loc.id not in self.resting()

    def why_closed(self, loc, name: str = "It") -> str:
        who = self.resting().get(loc.id)
        if who:
            return f"{name} is closed today: {' and '.join(who)} {'has' if len(who) == 1 else 'have'} the day off."
        return f"{name} is closed now. It opens at {life.HOURS[loc.type][0]}."

    def temper(self, npc_id: str) -> str:
        return self.tempers.get(npc_id, "calm")

    def is_full(self, loc_id: str) -> bool:
        """No room for the player there right now (their own home always has room)."""
        if loc_id in (self.player_home, self.player_location) or loc_id not in self.locations:
            return False
        if self.festival and self.at_festival and loc_id == self.festival["venue"]:
            return False                        # a festival has room for everyone
        here = sum(1 for n in self.npcs if self.npc_location(n) == loc_id)
        return here >= life.capacity(self.locations[loc_id])

    def npc_location(self, npc_id: str) -> str:
        at = self._npc_location(npc_id)
        n = self.npcs[npc_id]                   # whatever takes them there: a child is never in the tavern
        return at if at not in self.locations or family.allowed(n, self.locations[at]) else n.home

    def _npc_location(self, npc_id: str) -> str:
        c = self.company.get(npc_id)
        if c:                                   # walking with you, or came over to see you
            return self.player_location if c["kind"] == "follow" else c["place"]     # (lead: they are there)
        if npc_id in self.met:                  # walking past you: they are with you for a chat
            return self.player_location
        if npc_id in self.avoid:                # keeping out of someone's way
            return self.avoid[npc_id][0]
        if npc_id in self.at_festival:
            return self.festival["venue"]
        if npc_id in self.meets:
            return self.meets[npc_id][0]
        if npc_id in self.days:
            return self.days[npc_id].location
        return self.npcs[npc_id].location_at(self.game_time)

    def npc_needs(self, npc_id: str) -> dict:
        return self.days[npc_id].needs if npc_id in self.days else life.fresh_needs()

    def npc_anim(self, npc_id: str) -> str:
        """Animation name for what the NPC is doing now. Schedule entries may set
        "anim" (e.g. "bake", "read", "sleep"); the browser falls back to "idle"
        for names it has no animation for yet."""
        if npc_id in self.at_festival and npc_id not in self.company:
            return "festival"
        with_you = self.company.get(npc_id, {})
        if with_you.get("kind") in ("with", "cards"):      # doing something together with you
            return "eat" if re.search(r"dinner|coffee|eating", with_you.get("activity") or "", re.I) else "idle"
        if npc_id in self.meets and npc_id not in self.company:
            return "eat" if "dinner" in self.meets[npc_id][1] else "idle"
        if npc_id in self.days:
            anim = self.days[npc_id].anim
            return "idle" if anim == "sleep" and npc_id in self.company else anim    # up and about with you
        n = self.npcs[npc_id]
        anim = "idle"
        for s in n.schedule:
            if s["time"] <= self.game_time:
                anim = s.get("anim", "idle")
        return anim

    def npc_activity(self, npc_id: str) -> str:
        c = self.company.get(npc_id)
        if c and c.get("activity"):
            return c["activity"]
        if c:
            return {"follow": "Walking around with you", "party": "At your party",
                    "doctor": "Looking after you", "lead": "Showing you around"}.get(c["kind"], "Came over to see you")
        if npc_id in self.avoid and npc_id not in self.met:
            return self.avoid[npc_id][1]
        if npc_id in self.at_festival:
            return f"At the {self.festival['name']}"
        if npc_id in self.meets:
            return self.meets[npc_id][1]
        if npc_id in self.days:
            return self.days[npc_id].activity
        n = self.npcs[npc_id]
        if not n.schedule:
            return ""
        act = n.schedule[-1]["activity"]
        for s in n.schedule:
            if s["time"] <= self.game_time:
                act = s["activity"]
        return act


def anchor(loc: Location) -> tuple[int, int]:
    """Where people stand at a location: its front door (app/townmap.py)."""
    return door_point(loc)



# ---------------------------------------------------------------- brain
# Longer items first, so "maple syrup" wins over "syrup".
GIFT_ITEMS = ("maple syrup", "mystery novel", "roses", "rose", "daisies", "flowers", "flower",
              "cinnamon roll", "bread", "cake", "cookies", "coffee", "hot tea", "tea", "old book",
              "book", "pumpkin", "wine", "drawing", "letter", "chocolate", "syrup")
GIFT_NAMES = tuple(dict.fromkeys(GIFT_ITEMS + tuple(w for i in bags.ITEMS.values() for w in i["words"] if w.isascii())))
MOVE_WORDS = ("go", "walk", "head", "visit", "run", "move", "travel", "take me", "stroll")
GIFT_WORDS = ("give", "gift", "bring", "brought", "present", "hand")
PARTY_WORDS = ("party", "invite", "celebration", "get-together")
RUDE_WORDS = ("stupid", "idiot", "ugly", "hate you", "shut up", "get lost", "go away",
              "disgusting", "terrible", "awful", "loser", "boring")
HOME_WORDS = ("go home", "my home", "my house", "head home", "back home", "new home")
FOLLOW_WORDS = ("follow me", "come with me", "come along", "walk with me", "join me", "go with me",
                "跟着我", "跟我走", "跟我来", "陪我", "一起去", "一起走")
# "take me to the library", "带我去图书馆", "带我逛逛": they lead, you follow
LEAD_WORDS = ("take me", "lead me", "show me the way", "show me to", "guide me", "show me around", "bring me to",
              "lead the way", "带我", "领我", "带路", "帮我指路", "你带路")
FLIRT_WORDS = ("flirt", "kiss", "i like you a lot", "you are beautiful", "you're beautiful", "you look beautiful",
               "you are cute", "you're cute", "you are handsome", "you're handsome", "i love you", "love you",
               "holding hands", "hold hands", "hold your hand", "i have a crush", "调情", "亲你", "吻", "我爱你", "喜欢你",
               "你真美", "你好美", "你真漂亮", "你好漂亮", "你真帅", "你好帅", "你好可爱", "牵手", "想你", "表白")
ASK_OUT_WORDS = ("be my girlfriend", "be my boyfriend", "be my partner", "go out with me", "on a date", "date me",
                 "be together", "做我女朋友", "做我男朋友", "当我女朋友", "当我男朋友", "跟我交往", "和我交往", "在一起吧",
                 "和我在一起", "跟我在一起", "约会", "谈恋爱")
PROPOSE_WORDS = ("marry me", "will you marry", "be my wife", "be my husband", "propose", "嫁给我", "娶我", "和我结婚",
                 "跟我结婚", "我们结婚", "求婚")
BREAK_UP_WORDS = ("break up", "it's over between us", "divorce", "分手", "离婚")
BUY_WORDS = ("buy", "purchase", "买")
EAT_ITEM_WORDS = ("eat", "drink", "have my", "吃掉", "吃", "喝", "read my", "play with my")
BIRTHDAY_WORDS = ("happy birthday", "birthday", "生日")
# asking someone here for something to eat: "给我点吃的", "can I have some food?"
FOOD_ASK = ("give me", "can i have", "could i have", "can i get", "spare", "share", "feed me",
            "给我", "分我", "请我", "能不能给", "可以给", "有没有")
FOOD_THINGS = ("food", "something to eat", "snack", "a bite", "bread", "lunch", "breakfast", "dinner", "meal",
               "coffee", "吃的", "食物", "吃点", "饭", "面包", "零食", "点心", "东西吃")
STOP_WORDS = ("stop following", "you can go", "go back", "leave me", "bye", "别跟", "不用跟", "你走吧", "回去吧")
COME_WORDS = ("come here", "come over", "come to me", "过来", "来找我", "来我这")
# a few words for the player's own body actions (the model knows many more)
GESTURE_WORDS = (("hug", "hug"), ("抱", "hug"), ("shake hands", "handshake"), ("handshake", "handshake"),
                 ("握手", "handshake"), ("high five", "high_five"), ("high-five", "high_five"), ("击掌", "high_five"),
                 ("wave", "wave"), ("挥手", "wave"), ("bow", "bow"), ("鞠躬", "bow"), ("dance", "dance"),
                 ("跳舞", "dance"), ("clap", "clap"), ("鼓掌", "clap"))


def _has(text: str, words) -> bool:
    """Whole-word match, case-insensitive ("go" matches "go to", not "good")."""
    return any(re.search(rf"\b{re.escape(w)}\b", text) for w in words)


# a new habit for someone: "from now on go to the gym every morning", "每天晚上7点去酒馆"
ROUTINE_WORDS = ("every day", "every morning", "every evening", "every night", "every afternoon", "daily",
                 "from now on", "routine", "habit", "each day", "each morning", "each evening",
                 "每天", "每晚", "每天早上", "每天晚上", "以后", "从今天起", "日常", "习惯", "每早")
# a part of the day -> when it starts
DAY_PARTS = (("早上", "07:30"), ("清晨", "06:30"), ("上午", "09:00"), ("中午", "12:00"), ("下午", "15:00"),
             ("傍晚", "17:30"), ("晚上", "19:00"), ("夜里", "21:00"), ("半夜", "23:00"),
             ("morning", "07:30"), ("noon", "12:00"), ("lunch", "12:00"), ("afternoon", "15:00"),
             ("evening", "19:00"), ("night", "21:00"))
_ZH_NUM = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
           "十一": 11, "十二": 12}


def clock_time(text: str) -> str | None:
    """A time of day in a sentence -> "HH:MM" (or None): "7pm", "19:30", "晚上8点半", "every morning"."""
    t = text.lower()
    pm = bool(re.search(r"(?<![a-z])pm\b|p\.m\.|下午|晚上|傍晚|夜里|evening|night|afternoon", t))
    am = bool(re.search(r"(?<![a-z])am\b|a\.m\.|早上|上午|清晨|morning", t))
    m = (re.search(r"\b(\d{1,2})[:：](\d{2})\b", t) or re.search(r"(\d{1,2})\s*(?:点|時|时)(半|\d{1,2}分?)?", t)
         or re.search(r"\b(\d{1,2})\s*(?:o'clock|am|pm|a\.m\.|p\.m\.)", t)
         or re.search(r"(十[一二]?|[一二两三四五六七八九])\s*点(半)?", t))
    if m:
        h = m.group(1)
        h = _ZH_NUM[h] if h in _ZH_NUM else int(h)
        rest = m.group(2) if m.lastindex and m.lastindex >= 2 else None
        minute = 30 if rest == "半" else int(re.sub(r"\D", "", rest)) if rest and re.sub(r"\D", "", rest) else 0
        if pm and h < 12:
            h += 12
        if am and h == 12:
            h = 0
        if 0 <= h <= 23 and 0 <= minute <= 59:
            return f"{h:02d}:{minute:02d}"
    for word, hhmm in DAY_PARTS:
        if word in t:
            return hhmm
    return None


def valid_hhmm(v) -> str | None:
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(v or "").strip())
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def _find_npc(text: str, world: World) -> str | None:
    hits = [(m.start(), npc.id) for npc in world.npcs.values()
            for m in [re.search(rf"\b{re.escape(npc.name.lower())}\b", text)] if m]
    return min(hits)[1] if hits else None


# places in Chinese, by type (the names on the map are English)
ZH_PLACES = {"library": "图书馆", "bakery": "面包店", "cafe": "咖啡", "park": "公园", "plaza": "广场", "clinic": "诊所|医院",
             "tavern": "酒馆|酒吧", "store": "商店|杂货店|超市", "flower": "花店", "salon": "理发店|发廊", "gym": "健身房",
             "cinema": "电影院|影院", "chapel": "教堂", "museum": "博物馆", "hotel": "旅馆|酒店", "post": "邮局", "school": "学校",
             "workshop": "工坊|木工坊", "music_hall": "音乐厅", "town_hall": "市政厅|镇政府", "farm": "农场|农田", "pool": "泳池|游泳池",
             "bookshop": "书店", "tea_house": "茶馆|茶楼", "ice_cream": "冰淇淋店|冰激凌店", "cemetery": "墓地|墓园", "windmill": "风车|磨坊",
             "fire_station": "消防站|消防局", "toy_shop": "玩具店", "bathhouse": "澡堂|浴场|温泉", "greenhouse": "温室",
             "fishing_hut": "钓鱼小屋|渔屋", "fair": "庙会|节日广场"}


def _location_names(loc: Location) -> list[str]:
    name = loc.name.lower()
    names = [name, loc.id.replace("_", " ")]
    words = name.split()
    if len(words) > 1 and len(words[-1]) >= 4 and "'s" not in name:
        names.append(words[-1])        # "town square" -> "square", "maple inn" -> no ("inn" is short)
    return names


def _find_location(text: str, world: World) -> str | None:
    if _has(text, HOME_WORDS) or re.search(r"\bhome\b", text) and not re.search(r"\w+'s home", text):
        if "player_home" in world.locations:
            return "player_home"
    # "Alice's place / home / house" -> where Alice lives
    m = re.search(r"\b(\w+)'s (place|home|house)\b", text)
    if m:
        npc = next((n for n in world.npcs.values() if n.name.lower() == m.group(1)), None)
        if npc and npc.home in world.locations:
            return npc.home
    hits = []
    for loc in world.locations.values():
        for name in _location_names(loc):
            mm = re.search(rf"\b{re.escape(name)}\b", text)
            if mm:
                hits.append((mm.start(), -len(name), loc.id))
    if not hits and not text.isascii():
        if re.search("回家|我家|家里", text) and "player_home" in world.locations:
            return "player_home"
        m = re.search("去(\\w+?)家|(\\w+?)的?家", text)       # "去Alice家"
        npc = next((n for n in world.npcs.values() if n.name.lower() in text), None) if m else None
        if npc and npc.home in world.locations and re.search(re.escape(npc.name.lower()) + "\\s*的?\\s*家", text):
            return npc.home
        for loc in sorted(world.locations.values(), key=lambda l: l.id):
            m = re.search(ZH_PLACES[loc.type], text) if loc.type in ZH_PLACES and loc.visible else None
            if m:
                hits.append((m.start(), 0, loc.id))
    return min(hits)[2] if hits else None


def _use_spot(world: World, fn_ok, prefer: str | None):
    """Where to use a function: the named place if it offers one, else the nearest place that does."""
    def offers(loc):
        return next((f for f in life.functions_for(loc)
                     if fn_ok(f) and life.can_use(f, loc.id, world.player_home)), None)
    if prefer and prefer in world.locations and world.locations[prefer].visible:
        f = offers(world.locations[prefer])
        if f:
            return prefer, f["id"]
    here = world.locations.get(world.player_location)
    best = None
    for loc in world.locations.values():
        f = offers(loc) if loc.visible else None
        if f:
            d = 0 if not here else (door_point(loc)[0] - door_point(here)[0]) ** 2 + (door_point(loc)[1] - door_point(here)[1]) ** 2
            shut = not world.is_open(loc) or not life.in_hours(life.FN_HOURS.get(f["id"]), world.game_time)
            if best is None or (shut, d) < best[0]:            # the nearest one that is open
                best = ((shut, d), loc.id, f["id"])
    return (best[1], best[2]) if best else None


def _find_use(text: str, world: World, loc_id: str | None):
    """"watch a movie", "I'm hungry", "eat at the cafe", "see a doctor" -> (location, function)."""
    loc_name = world.locations[loc_id].name.lower() if loc_id else ""
    words = sorted(((w, fid) for fid, f in life.FUNCTIONS.items() for w in f["words"]),
                   key=lambda x: -len(x[0]))
    for w, fid in words:
        if _has(text, [w]) and w not in loc_name:
            spot = _use_spot(world, lambda f, fid=fid: f["id"] == fid, loc_id)
            if spot:
                return spot
    for kind, kw in (("heal", life.HEAL_WORDS), ("sleep", life.SLEEP_WORDS), ("eat", life.EAT_WORDS)):
        if _has(text, kw):
            prefer = loc_id or (world.player_home if kind == "sleep" else None)
            if kind == "heal" and not loc_id:
                prefer = "clinic"
            spot = _use_spot(world, lambda f, kind=kind: f["kind"] == kind, prefer)
            if spot:
                return spot
    return None


# what people are seen doing at a festival, on a playground, in the gym (the page's "stations"): in words
DOING = {
    "guitar": "playing the electric guitar for everyone", "fiddle": "playing the fiddle for everyone", "sing": "singing into a microphone for everyone",
    "tug": "pulling the rope in a tug of war", "ring": "dancing in a ring with others", "jig": "dancing", "twist": "dancing",
    "roast": "roasting corn over the fire", "pie": "holding a pie to share", "snack": "eating a snack from a stall",
    "cheer": "cheering", "clap": "clapping along", "juggle": "juggling", "hawk": "selling at their stall", "haggle": "haggling at a stall",
    "toss": "tossing a coin into the fountain", "release": "letting a paper lantern rise", "wish": "making a wish",
    "swing": "on the swing", "slide": "going down the slide", "seesaw": "on the seesaw", "sand": "building a sand castle",
    "lookout": "up on the lookout tower", "shoot": "shooting hoops", "fish": "fishing", "feed": "feeding the ducks", "chess": "playing chess",
    "ride": "on a fairground ride", "aim": "trying their luck at a shooting or throwing stall", "pick": "picking apples", "tyre": "on the tyre swing",
    "maze": "finding the way through the hay maze", "flume": "on the water slide", "volley": "playing volleyball", "soak": "soaking in the warm water",
    "squat": "lifting a barbell", "press": "lifting a barbell", "curl": "lifting dumbbells", "raise": "lifting dumbbells", "box": "hitting the punching bag",
    "run": "running on the treadmill", "stretch": "stretching", "jacks": "doing jumping jacks", "drink": "having a drink between exercises",
}


def rule_brain(text: str, world: World, target_id: str | None = None) -> dict:
    """Stand-in for the LLM: read one sentence, return ONE action dict
    {"type", "target_id", "params"}. Same shape the LLM will have to produce."""
    original = text.replace("\u2019", "'")
    text = original.lower()
    named = _find_npc(text, world)
    loc_id = _find_location(text, world)
    if named and loc_id and named in loc_id:      # "go to Alice's house": the name is part of the place
        named = None
    npc_id = named or target_id or (world.beside[0] if world.beside else None)
    # "Alice's background: she grew up on the farm" -> the player writes part of Alice's story
    m = re.search(r"\b(?:background|backstory|bio)\b\s*(?:is|:|-)?\s*(.+)", text)
    if npc_id and m and m.group(1).strip(" .:-"):
        raw = original[m.start(1):m.end(1)].strip(" :-")
        return {"type": "describe", "target_id": npc_id, "params": {"text": raw}}
    if npc_id is None:
        # nobody named: talk to whoever is here
        here = [n for n in world.npcs if world.npc_location(n) == world.player_location]
        here.sort(key=lambda n: (n in world.talking, n not in world.met))   # not those deep in a chat; the one you stopped on the street first
        if here and not loc_id:
            npc_id = here[0]

    has = lambda words: _has(text, [w for w in words if w.isascii()]) or any(w in original for w in words if not w.isascii())  # noqa: E731
    # things from your own backpack: "eat the bread", "吃面包"; and shopping: "buy a cake", "买玫瑰"
    if has(BUY_WORDS):
        item = bags.find(text)
        spot = shop_for(world, item, loc_id) if item else None
        if spot:
            return {"type": "buy", "target_id": None, "params": {"item": item, "location_id": spot}}
    if not named and world.bag and has(EAT_ITEM_WORDS) and not has(FOOD_ASK):
        item = bags.find(text, only=[k for k, n in world.bag.items() if n > 0 and bags.ITEMS[k]["use"]])
        if item:
            return {"type": "use_item", "target_id": None, "params": {"item": item}}
    if npc_id and not has(RUDE_WORDS):                      # matters of the heart, the biggest first
        for kind, words in (("break_up", BREAK_UP_WORDS), ("propose", PROPOSE_WORDS), ("ask_out", ASK_OUT_WORDS), ("flirt", FLIRT_WORDS)):
            if has(words):
                return {"type": kind, "target_id": npc_id, "params": {}}
        if has(LEAD_WORDS):
            where = loc_id or lead_where(world, npc_id)
            if where:
                return {"type": "lead", "target_id": npc_id, "params": {"location_id": where}}

    # "go to the bakery and give Alice syrup": walk there first, then the action needs Alice to be there
    go = {"go_to": loc_id} if named and loc_id and _has(text, MOVE_WORDS) else {}

    if npc_id and (_has(text, FOOD_ASK) or any(w in original for w in FOOD_ASK if not w.isascii())) \
            and (_has(text, FOOD_THINGS) or any(w in original for w in FOOD_THINGS if not w.isascii())):
        return {"type": "ask_food", "target_id": npc_id, "params": {**go}}
    if npc_id and not text.isascii() and re.search("送给?|给你|给(?!我)", text):       # "送Alice玫瑰", "这个面包给你"
        thing = bags.find(text) or next((w for w in bags.HANDMADE if not w.isascii() and w in text), None)
        if thing:
            return {"type": "gift", "target_id": npc_id, "params": {"item": bags.ITEMS[thing]["name"] if thing in bags.ITEMS else thing, **go}}
    if npc_id and _has(text, GIFT_WORDS):
        # look only after "give", so "go to the bakery and give Alice syrup" gives syrup, not bread
        cut = min(m.start() for w in GIFT_WORDS for m in [re.search(rf"\b{w}\b", text)] if m)
        rest = text[cut:]
        found = [(m.start(), -len(i), i) for i in GIFT_NAMES
                 for m in [re.search(rf"\b{re.escape(i)}\b", rest)] if m]
        item = min(found)[2] if found else "a small gift"
        return {"type": "gift", "target_id": npc_id, "params": {"item": item, **go}}
    if npc_id and (_has(text, STOP_WORDS) or any(w in original for w in STOP_WORDS)) and npc_id in world.company:
        return {"type": "stop_follow", "target_id": npc_id, "params": {}}
    if npc_id and (_has(text, FOLLOW_WORDS) or any(w in original for w in FOLLOW_WORDS)):
        return {"type": "follow", "target_id": npc_id,
                "params": {"location_id": loc_id} if loc_id and not (named and named in loc_id) else {}}
    if named and (_has(text, COME_WORDS) or any(w in original for w in COME_WORDS)):
        return {"type": "come_here", "target_id": named, "params": {}}
    if npc_id:
        g = next((g for w, g in GESTURE_WORDS if (re.search(rf"\b{w}", text) if w.isascii() else w in original)), None)
        if g:
            return {"type": "gesture", "target_id": npc_id, "params": {"gesture": g}}
    if npc_id and _has(text, PARTY_WORDS):
        return {"type": "invite_party", "target_id": npc_id, "params": {"location_id": "square", **go}}
    # "Bob, you should go to the gym every morning": a new habit for them (they may say no)
    if npc_id and loc_id and (_has(text, ROUTINE_WORDS) or any(w in original for w in ROUTINE_WORDS)):
        when = clock_time(original)
        if when:
            # the place is where THEY will go, not where you walk now
            return {"type": "suggest_plan", "target_id": npc_id, "params": {"location_id": loc_id, "time": when}}
    if npc_id and _has(text, RUDE_WORDS):
        return {"type": "hold_grudge", "target_id": npc_id, "params": {**go}}
    if not named:
        use = _find_use(text, world, loc_id)
        if use:
            return {"type": "use", "target_id": None,
                    "params": {"location_id": use[0], "function": use[1]}}
    # a person named in the sentence wins: talk walks you over to wherever they are
    if loc_id and not named and (_has(text, MOVE_WORDS) or not npc_id):
        return {"type": "move", "target_id": None, "params": {"location_id": loc_id}}
    if npc_id:
        return {"type": "talk", "target_id": npc_id, "params": {**go}}
    return {"type": "ignore", "target_id": None, "params": {}}


# ---------------------------------------------------------------- validator
class InvalidAction(ValueError):
    pass


def validate_action(action: object, world: World) -> dict:
    """Check an action from the brain (later: from the LLM). Returns a clean copy
    or raises InvalidAction. Nothing outside this whitelist ever reaches the world."""
    if not isinstance(action, dict):
        raise InvalidAction("action must be an object")
    kind = action.get("type")
    if kind not in ACTIONS:
        raise InvalidAction(f"unknown action type {kind!r}")
    target = action.get("target_id")
    params = action.get("params") or {}
    if not isinstance(params, dict):
        raise InvalidAction("params must be an object")

    needs_npc = kind in ("talk", "gift", "invite_party", "hold_grudge", "describe", "suggest_plan",
                         "follow", "stop_follow", "come_here", "gesture", "ask_food",
                         "lead", "flirt", "ask_out", "propose", "break_up")
    if needs_npc and target not in world.npcs:
        raise InvalidAction(f"{kind} needs an existing NPC target, got {target!r}")
    if not needs_npc:
        target = None

    clean: dict = {}
    if kind in ("talk", "gift", "invite_party", "hold_grudge", "suggest_plan", "ask_food") and params.get("go_to"):
        go = params["go_to"]
        if go not in world.locations or not world.locations[go].visible:
            raise InvalidAction(f"unknown location {go!r}")
        clean["go_to"] = go
    if kind == "move":
        loc = params.get("location_id")
        if loc not in world.locations:
            raise InvalidAction(f"unknown location {loc!r}")
        if not world.locations[loc].visible:
            raise InvalidAction(f"location {loc!r} is hidden")
        clean["location_id"] = loc
    elif kind == "gift":
        item = str(params.get("item") or "").strip()
        if not 1 <= len(item) <= 30:
            raise InvalidAction("gift item must be 1-30 characters")
        clean["item"] = item
    elif kind == "describe":
        text = " ".join(str(params.get("text") or "").split())
        if not 1 <= len(text) <= 300:
            raise InvalidAction("background text must be 1-300 characters")
        clean["text"] = text
    elif kind == "use":
        loc = params.get("location_id")
        if loc not in world.locations or not world.locations[loc].visible:
            raise InvalidAction(f"unknown location {loc!r}")
        fn = next((f for f in life.functions_for(world.locations[loc]) if f["id"] == params.get("function")), None)
        if fn is None:
            raise InvalidAction(f"{loc!r} has no function {params.get('function')!r}")
        if not life.can_use(fn, loc, world.player_home):
            raise InvalidAction(f"only the people who live at {loc!r} can do that")
        clean.update(location_id=loc, function=fn["id"])
    elif kind in ("buy", "use_item"):
        item = params.get("item")
        item = item if item in bags.ITEMS else bags.find(item)
        if item is None:
            raise InvalidAction(f"no such thing {params.get('item')!r}")
        clean["item"] = item
        if kind == "buy":
            loc = params.get("location_id") or params.get("go_to") or world.player_location
            if loc not in world.locations or not world.locations[loc].visible or item not in bags.stock(world.locations[loc]):
                loc = shop_for(world, item)
            if loc is None:
                raise InvalidAction(f"nobody sells {item!r}")
            clean["location_id"] = loc
    elif kind == "lead":
        loc = params.get("location_id") or params.get("go_to") or lead_where(world, target)
        if loc not in world.locations or not world.locations[loc].visible:
            raise InvalidAction(f"unknown location {loc!r}")
        clean["location_id"] = loc
    elif kind == "suggest_plan":
        loc = params.get("location_id")
        if loc not in world.locations or not world.locations[loc].visible:
            raise InvalidAction(f"unknown location {loc!r}")
        when = valid_hhmm(params.get("time"))
        if not when:
            raise InvalidAction(f"suggest_plan needs a time HH:MM, got {params.get('time')!r}")
        clean.update(location_id=loc, time=when)
        activity = " ".join(str(params.get("activity") or params.get("text") or "").split())[:60]
        if activity:
            clean["activity"] = activity
    elif kind == "follow":
        loc = params.get("location_id") or ""
        if loc:
            if loc not in world.locations or not world.locations[loc].visible:
                raise InvalidAction(f"unknown location {loc!r}")
            clean["location_id"] = loc
    elif kind == "gesture":
        g = params.get("gesture")
        if g not in temper.ALL_GESTURES:
            raise InvalidAction(f"unknown gesture {g!r}")
        clean["gesture"] = g
    elif kind == "invite_party":
        loc = params.get("location_id", "square")
        if loc not in world.locations:
            raise InvalidAction(f"unknown location {loc!r}")
        clean["location_id"] = loc
    return {"type": kind, "target_id": target, "params": clean}


# ---------------------------------------------------------------- apply
def catchphrase(npc: NPC) -> str:
    """Pull a "quoted" phrase out of the speech style, e.g. "Leave it to me!"."""
    m = re.search(r'"([^"]+)"', npc.speech_style)
    if not m:
        return ""
    p = m.group(1).strip()
    return p if p[-1] in ".!?" else p + "!"


def _likes(item: str, likes: list[str]) -> bool:
    """"rose" matches "roses", "tea" matches "hot tea"."""
    item = item.lower()
    return any(item in w.lower() or w.lower() in item for w in likes)


def _dislikes(item: str, dislikes: list[str]) -> bool:
    """Stricter: the whole dislike must be in the gift, so "flowers" is not "wilted flowers"."""
    return any(w.lower() in item.lower() for w in dislikes)


def clamp(v: int, lo: int = -100, hi: int = 100) -> int:
    return max(lo, min(hi, v))


def place_name(loc: Location) -> str:
    """'the Bakery', but "Alice's House" and 'Your New Home' without 'the'."""
    n = loc.name
    return n[0].lower() + n[1:] if n.startswith("Your") else n if "'s " in n else f"the {n}"


def _lower_first(s: str) -> str:
    return s[:1].lower() + s[1:]


def nobody_here(world: World) -> str:
    """The narrator when nobody answers: who is here, or where a few people are right now."""
    here = [n.name for n in world.npcs.values() if world.npc_location(n.id) == world.player_location]
    if here:
        return f"Nothing happens. {', '.join(here)} {'is' if len(here) == 1 else 'are'} here: try talking to them."
    seen = []
    for n in sorted(world.npcs.values(), key=lambda n: n.name):
        loc = world.locations.get(world.npc_location(n.id))
        if loc and loc.visible and len(seen) < 3:
            seen.append(f"{n.name} is at {place_name(loc)}")
    tip = f" Right now {', '.join(seen)}." if seen else ""
    return f"Nobody is here to answer.{tip}"


@dataclass
class Outcome:
    reply: dict | None
    player_location: str
    points_delta: int
    npc_changes: list[dict]          # [{"id", "mood_delta", "affinity_delta"}]
    narration: str                   # one line for the log ("You walked to the Bakery.")
    player_needs: dict | None = None  # new needs after using a building (None = unchanged)
    note: dict | None = None          # {"npc_id", "text"}: background the player added
    busy: dict | None = None          # {"fn", "loc", "minutes"}: the player is now busy doing this
    plan: dict | None = None          # {"npc_id", "time", "location", "activity"}: they took up a new habit
    company: dict | None = None       # {"npc_id", "kind": "follow"|"come"|"stop", "minutes", "place"}
    gesture: str | None = None        # what the person who answers does with their body (app/temper.py)
    player_gesture: str | None = None  # what you do (a hug, a wave...); pair gestures are done together
    asleep: bool = False              # they were asleep: whatever the model wrote, they only mumble
    party: dict | None = None         # {"npc_id", "place", "in_days", "from", "to"}: they will be there
    money: int = 0                    # coins gained or spent
    items: dict = field(default_factory=dict)   # what goes into (+) or out of (-) the backpack
    can_give: tuple = ()              # what the model may have them hand over in their reply
    from_npc: str | None = None       # who gave the player the things in `items`
    love: dict | None = None          # {"npc_id", "romance", "stage"}: what changes between them (app/love.py)
    wish: str | None = None           # whose birthday the player remembered
    fed_by: str | None = None         # who just gave the player something to eat (they won't again for a while)


def willing(world: World, npc_id: str, busy_bar: int = 40) -> tuple[bool, str]:
    """Would they come along with the player (follow, come over) right now? Their temperament,
    mood and how much they like the player decide; asleep, sick or busy at work they say no
    (at work only someone who likes the player more than `busy_bar` leaves it)."""
    npc = world.npcs[npc_id]
    if world.npc_anim(npc_id) == "sleep" or world.npc_activity(npc_id).lower().startswith("sleep"):
        return False, "asleep"
    if world.npc_needs(npc_id).get("sick"):
        return False, "sick"
    if family.child(npc) and world.affinity.get(npc_id, 0) < family.TRUSTED:
        return False, "a child: not allowed to go off with someone they hardly know"
    if family.child(npc) and not "07:00" <= world.game_time < family.HOME_BY:
        return False, "a child: has to be home by now"
    score = world.affinity.get(npc_id, 0) + (npc.mood - 20) / 2 + temper.TEMPERS[world.temper(npc_id)]["company"]
    at_work = life.workplace(npc) == world.npc_location(npc_id) and npc_id not in world.company
    if at_work and score < busy_bar:
        return False, "busy at work"
    if score < 0:
        return False, "not keen"
    return True, ""


def shop_for(world: World, item: str | None, prefer: str | None = None) -> str | None:
    """The shop that sells it: the named one, the one you are in, else the nearest, open ones first."""
    if item is None:
        return None
    sells = [l for l in world.locations.values() if l.visible and item in bags.stock(l)]
    for want in (prefer, world.player_location):
        if any(l.id == want for l in sells):
            return want
    here = world.locations.get(world.player_location)
    at = door_point(here) if here else (0, 0)
    sells.sort(key=lambda l: (not world.is_open(l),
                              (door_point(l)[0] - at[0]) ** 2 + (door_point(l)[1] - at[1]) ** 2, l.id))
    return sells[0].id if sells else None


def lead_where(world: World, npc_id: str) -> str | None:
    """"Show me around": they pick somewhere public that is open, another one every hour."""
    spots = sorted(l.id for l in world.locations.values() if l.visible and l.id != world.player_location
                   and l.type not in ("house", "apartment", "clinic", "hotel", "cemetery") and world.is_open(l)
                   and not world.is_full(l.id))
    return spots[sum(map(ord, npc_id + world.game_time[:2] + str(world.day))) % len(spots)] if spots else None


def may_give(world: World, npc_id: str) -> list[str]:
    """What they would hand the player of their own accord now ([] = nothing): people who like you
    do, once a day; on your birthday anyone who does not dislike you has a cake for you."""
    npc, aff = world.npcs[npc_id], world.affinity.get(npc_id, 0)
    if npc_id in world.gave or npc.mood < 0 or world.npc_anim(npc_id) == "sleep":
        return []
    if world.my_birthday and aff >= 5:
        return ["cake"]
    return bags.has_to_give(npc) if aff + warmth(world, npc_id) >= 25 else []


FED_WAIT = 240           # game minutes before the same person gives you food again
# how much better you feel after time with someone (fun, 0-100): your mood is your fun
CHAT_FUN = 4
CHATS_FRESH = 6          # after this many chats with the same person in a day there is little left to say
GESTURE_FUN = {"hug": 8, "high_five": 5, "handshake": 3, "dance": 6, "laugh": 4}


def cheer(world: World, fun: float, social: float = 8) -> dict:
    """The player's needs after a good moment with someone (more fun, less lonely)."""
    return life.apply_effects(world.player_needs, {"effects": {"fun": fun, "social": social}})


SMELLY = 20              # below this hygiene people notice


def smelly(world: World) -> bool:
    return world.player_needs.get("hygiene", 100) < SMELLY


def warmth(world: World, npc_id: str) -> float:
    """How their temperament takes to the player: cheerful +15 ... grumpy -20 (app/temper.py)."""
    return temper.TEMPERS.get(world.temper(npc_id), {}).get("company", 0)


def chat_fun(world: World, npc_id: str) -> float:
    """A chat cheers you up: more with a cheerful friend, little with a grumpy stranger or
    someone sick or gloomy."""
    npc, needs = world.npcs[npc_id], world.npc_needs(npc_id)
    if needs["sick"] or needs["hunger"] >= 70 or npc.mood < 0:
        return 1
    if world.talks.get(npc_id, 0) >= CHATS_FRESH:
        return 0
    fun = CHAT_FUN + warmth(world, npc_id) / 10 + (2 if npc.mood >= 30 else 0) \
        + (2 if world.affinity.get(npc_id, 0) >= 30 else 0)
    return max(1, round(fun))


def shares_food(world: World, npc_id: str) -> tuple[bool, str]:
    """Would they give the player something to eat right now? Like coming along (willing):
    their temperament, mood and how much they like you decide; a grumpy stranger won't."""
    needs = world.npc_needs(npc_id)
    if npc_id in world.fed:
        return False, "already shared earlier"
    if needs["sick"]:
        return False, "sick"
    if needs["hunger"] >= 70:
        return False, "hungry too"
    score = world.affinity.get(npc_id, 0) + (world.npcs[npc_id].mood - 20) / 2 + warmth(world, npc_id)
    return (True, "") if score >= 0 else (False, "not keen")


def food_from(world: World, npc_id: str) -> str:
    """What someone gives you when you ask for food (an item id): a baker bread, Henry a bowl of stew..."""
    return bags.food_from(world.npcs[npc_id], world.locations.get(world.npc_location(npc_id)))


NIGHT = ("22:00", "06:00")


def door_shut(world: World, loc_id: str) -> str | None:
    """Why the player can't go in there now (closed, or everyone in the house is asleep), or None."""
    loc = world.locations.get(loc_id)
    if loc is None or loc_id in (world.player_home, world.player_location):
        return None
    if world.festival and loc_id == world.festival["venue"] and world.at_festival:
        return None
    name = place_name(loc)
    name = name[:1].upper() + name[1:]
    if loc.type in ("house", "apartment"):
        people = [n for n in world.npcs.values() if n.home == loc_id]
        if not people or any(world.company.get(n.id, {}).get("kind") in ("follow", "lead") for n in people):
            return None
        home = [n for n in people if world.npc_location(n.id) == loc_id]
        if any(world.npc_anim(n.id) != "sleep" for n in home):
            return None
        if home:
            if len(home) > 2:
                return "The door is locked: everyone is asleep. Come back in the morning."
            who = " and ".join(n.name for n in home)
            return f"The door is locked: {who} {'is' if len(home) == 1 else 'are'} asleep. Come back in the morning."
        if life.in_hours(NIGHT, world.game_time):
            return "The door is locked and nobody is home. Come back in the morning."
        return None
    if not world.is_open(loc):
        return world.why_closed(loc, name)
    return None


def cannot_do(world: World, fn: dict, loc_id: str) -> str | None:
    """Why the player can't do this here and now, or None: the hour, what they feel like, and
    whether there is anyone to do it with."""
    n, loc, eff = world.player_needs, world.locations[loc_id], fn["effects"]
    span = life.FN_HOURS.get(fn["id"])
    if not life.in_hours(span, world.game_time):
        return f"That is only possible from {span[0]} to {span[1]}."
    if not world.is_open(loc) and loc_id != world.player_home and loc_id not in {
            (world.festival or {}).get("venue") if world.at_festival else None}:
        return world.why_closed(loc)
    if world.money is not None and life.price(fn) > world.money and not fn.get("credit"):
        return f"You can't afford it: it costs {life.price(fn)} coins and you have {world.money}."
    if fn["kind"] == "wash" and n.get("hygiene", 0) >= 95:
        return "You are already squeaky clean."
    if fn["kind"] == "eat" and n["hunger"] <= 5:
        return "You are too full to eat anything."
    if fn["kind"] == "sleep" and n["energy"] >= 90:
        return "You are wide awake. You can't sleep now."
    if n["energy"] + eff.get("energy", 0) < 0:
        return "You are too tired for that. Get some sleep first."
    if n["sick"] and (fn["kind"] == "work" or fn["id"] in ("workout", "swim")):
        return "You are too ill for that. See the doctor first."
    if fn["id"] == "fair_stalls":
        f = world.festival
        if not (f and f["id"] not in ("funeral", "wedding") and f["venue"] == loc_id and f.get("in_days") == 0
                and f["from"] <= world.game_time < f["to"]):
            nxt = ""
            if f and f["id"] not in ("funeral", "wedding"):
                when = "today" if f["in_days"] == 0 else "tomorrow" if f["in_days"] == 1 else f"in {f['in_days']} days"
                at = f" at {place_name(world.locations[f['venue']])}" if f["venue"] in world.locations else ""
                nxt = f" The next festival is {f['name']}, {when} from {f['from']}{at}."
            return "The stalls are empty: there is no festival here now." + nxt
    if fn["id"] == "visit":
        if loc_id == world.player_home:
            return "This is your own home. Go and see a neighbor instead."
        people = [p for p in world.npcs.values() if p.home == loc_id]
        if people and not any(world.npc_location(p.id) == loc_id and world.npc_anim(p.id) != "sleep" for p in people):
            return "You knock, but nobody answers. Nobody is home."
    return None


def party_time(now: str) -> tuple[int, str, str]:
    """When a party starts: tonight at 19:00, in half an hour if the evening has begun, or
    tomorrow when it is too late today. (days from today, from, to)"""
    m = life._hm(now)
    if m < 18 * 60 + 30:
        return 0, "19:00", "22:00"
    if m < 21 * 60:
        start = -(-(m + 30) // 10) * 10
        return 0, fmt_hhmm(start), fmt_hhmm(min(start + 180, 23 * 60 + 50))
    return 1, "19:00", "22:00"


def resolve(action: dict, world: World) -> Outcome:
    """Decide what a validated action does. Pure: returns deltas, saves nothing."""
    out = _resolve(action, world)
    who = action["target_id"]
    if out.reply and who and out.reply.get("speaker_id") == who:
        out.can_give = tuple(may_give(world, who))
    return out


def _resolve(action: dict, world: World) -> Outcome:
    kind, npc_id, p = action["type"], action["target_id"], action["params"]
    where_name = lambda lid: place_name(world.locations[lid])  # noqa: E731
    player_loc = world.player_location
    walk = ""

    dest = p.get("go_to") or (p.get("location_id") if kind in ("move", "use", "follow", "lead", "buy") else None)
    if dest and world.is_full(dest):
        cap = life.capacity(world.locations[dest])
        return Outcome(None, player_loc, 0, [],
                       f"{where_name(dest)[:1].upper() + where_name(dest)[1:]} is full right now "
                       f"({cap} people). Try somewhere else or come back later.")
    shut = door_shut(world, dest) if dest else None
    if shut and kind in ("lead", "follow") and npc_id and world.npcs[npc_id].home == dest:
        shut = None                                # it is their own door
    if shut:
        return Outcome(None, player_loc, 0, [], shut)

    if npc_id:
        npc = world.npcs[npc_id]
        where = world.npc_location(npc_id)
        if p.get("go_to") and p["go_to"] != player_loc:     # "go to the bakery and ..."
            player_loc = p["go_to"]
            walk = f"You walked to {where_name(player_loc)}. "
        if kind not in ("describe", "come_here", "stop_follow") and where != player_loc:
            # you can only talk to someone who is right here with you
            there = f" {npc.name} is at {where_name(where)}." if where in world.locations else ""
            return Outcome(None, player_loc, 0, [],
                           f"{walk}{npc.name} isn't here.{there} Go there first to talk to them.")
        phrase = catchphrase(npc)
        tail = f" {phrase}" if phrase else ""
        affinity = world.affinity.get(npc_id, 0)

    if npc_id and world.npc_anim(npc_id) == "sleep" and kind in (
            "talk", "gift", "ask_food", "invite_party", "suggest_plan", "gesture", "flirt", "ask_out", "propose"):
        return Outcome({"speaker_id": npc_id, "text": "Mmh... zzz... let me sleep..."}, player_loc, 0,
                       [{"id": npc_id, "mood_delta": -2, "affinity_delta": -1}],
                       f"{walk}{npc.name} is fast asleep and does not like being woken up.", asleep=True)

    if kind == "describe":
        return Outcome(None, world.player_location, 0, [],
                       f"You added to {npc.name}'s background: \"{p['text']}\"",
                       note={"npc_id": npc_id, "text": p["text"]})

    if kind == "move":
        dest = p["location_id"]
        if dest == player_loc:
            return Outcome(None, player_loc, 0, [], f"You are already at {where_name(dest)}.")
        return Outcome(None, dest, 0, [], f"You walked to {where_name(dest)}.")

    if kind == "use":
        dest = p["location_id"]
        fn = dict(life.FUNCTIONS[p["function"]], id=p["function"])
        if dest != player_loc:
            walk = f"You walked to {where_name(dest)}. "
        before = world.player_needs
        if fn.get("cures") and not before["sick"] and before["health"] >= 90:
            return Outcome(None, dest, 0, [], f"{walk}The doctor says you are perfectly healthy. Off you go!",
                           life.apply_effects(before, {"effects": {}}))
        no = cannot_do(world, fn, dest)
        if no:
            return Outcome(None, dest, 0, [], walk + no)
        cost = min(life.price(fn), world.money) if world.money is not None else 0
        # doing it takes time: the effects come while you do it (see life.busy_needs)
        if fn["kind"] == "sleep":                  # as long as you need
            fn["minutes"], fn["effects"] = life.sleep_plan(before["energy"])
        changed = [f"{k} {'+' if v > 0 else ''}{v}" for k, v in fn["effects"].items()]
        reply, company, changes = None, None, []
        if fn["kind"] == "heal" and fn.get("cures"):
            docs = [n for n in world.npcs.values() if "doctor" in n.occupation.lower()]
            doc = next((n for n in docs if world.npc_location(n.id) == dest), None)
            if doc:
                reply = {"speaker_id": doc.id, "text": "Let's have a look at you. Sit down, this won't take long."}
            elif docs:                             # out, or in bed: they come for you, it takes longer
                doc = docs[0]
                late = world.npc_anim(doc.id) == "sleep"
                fn["minutes"] += 20
                walk += (f"You ring the night bell and wake {doc.name}. " if late
                         else f"{doc.name} is out and comes back to see you. ")
                reply = {"speaker_id": doc.id, "text": "*yawn* You did right to ring. Let me see you."
                         if late else "Sorry to keep you waiting! Let's have a look at you."}
                company = {"npc_id": doc.id, "kind": "doctor", "minutes": fn["minutes"], "place": dest}
            else:
                walk += "There is no doctor in town now, so a nurse looks after you. "
        if fn["kind"] in ("work", "visit"):        # the people you help or call on like you for it
            changes = [{"id": n.id, "mood_delta": 2, "affinity_delta": 2 if fn["kind"] == "work" else 1}
                       for n in world.npcs.values() if world.npc_location(n.id) == dest
                       and world.npc_anim(n.id) != "sleep"
                       and dest == (n.home if fn["kind"] == "visit" else life.workplace(n))]
        paid = f" You pay {cost} coins." if cost else ""
        if life.wage(fn):
            changed.insert(0, f"+{life.wage(fn)} coins")
        return Outcome(reply, dest, fn.get("points", 0), changes,
                       f"{walk}{fn['label']} at {where_name(dest)}: takes {fmt_duration(fn['minutes'])}"
                       f" ({', '.join(changed)} when done).{paid}", money=-cost,
                       busy={"fn": fn["id"], "loc": dest, "minutes": fn["minutes"],
                             **({"effects": fn["effects"]} if fn["kind"] == "sleep" else {})}, company=company)

    if kind == "buy":
        shop, it = p["location_id"], bags.ITEMS[p["item"]]
        if shop != player_loc:
            walk = f"You walked to {where_name(shop)}. "
        if not world.is_open(world.locations[shop]):
            return Outcome(None, shop, 0, [], walk + world.why_closed(world.locations[shop]))
        if world.money is not None and world.money < it["price"]:
            return Outcome(None, shop, 0, [], f"{walk}You can't afford the {it['name']}: it costs {it['price']} coins and you have {world.money}.")
        if world.bag is not None and bags.count(world.bag) >= bags.BAG_SIZE:
            return Outcome(None, shop, 0, [], f"{walk}Your backpack is full. Eat something or give something away first.")
        return Outcome(None, shop, 0, [], f"{walk}You bought {it['name']} {it['icon']} for {it['price']} coins. It is in your backpack.",
                       money=-it["price"], items={p["item"]: 1})

    if kind == "use_item":
        item = p["item"]
        it, n = bags.ITEMS[item], world.player_needs
        if not (world.bag or {}).get(item):
            return Outcome(None, player_loc, 0, [], f"You have no {it['name']} in your backpack.")
        if not it["use"]:
            return Outcome(None, player_loc, 0, [], f"You can't use the {it['name']} yourself, but it makes a nice present.")
        if it["effects"].get("hunger", 0) <= -10 and n["hunger"] <= 5:
            return Outcome(None, player_loc, 0, [], "You are too full to eat anything.")
        fid = "eat_item" if it["use"] == "eat" else "enjoy_item"
        changed = [f"{k} {'+' if v > 0 else ''}{v}" for k, v in it["effects"].items()]
        return Outcome(None, player_loc, 0, [], f"{item_verb(item)[1]} the {it['name']} {it['icon']} ({', '.join(changed)}).",
                       items={item: -1} if it["use"] == "eat" else {},
                       busy={"fn": fid, "loc": player_loc, "minutes": life.FUNCTIONS[fid]["minutes"], "item": item})

    if kind in ("flirt", "ask_out", "propose", "break_up"):
        return heart(kind, npc_id, world, player_loc, tail)

    if kind == "ignore":
        return Outcome(None, player_loc, 0, [], nobody_here(world))

    if kind == "talk":
        doing = _lower_first(world.npc_activity(npc_id))
        needs = world.npc_needs(npc_id)
        if needs["sick"]:
            text = "*cough* I'm not feeling well today... I should get some rest."
        elif needs["hunger"] >= 70:
            text = "Sorry, I'm starving. Let's talk after I grab something to eat!"
        elif npc.mood >= 30:
            step = temper.closeness(world.affinity.get(npc_id, 0), bool(love.stage(world.love, npc_id)))
            text = f"{temper.line(world.temper(npc_id), ('new', 'hi', 'hi', 'close')[step])}{tail if step else ''}"
        elif npc.mood >= 0:
            text = f"{temper.line(world.temper(npc_id), 'busy', doing=doing)}{tail}"
        else:
            text = temper.line(world.temper(npc_id), "low")
        change, extra, told = {"id": npc_id, "mood_delta": 2, "affinity_delta": 1}, {}, f"{walk}You chatted with {npc.name}."
        if smelly(world):                          # they keep their distance
            change = {"id": npc_id, "mood_delta": -1, "affinity_delta": 0}
            told += f" {npc.name} wrinkles their nose: you could do with a wash."
        give = may_give(world, npc_id)
        # now and then a friend has something for you (with a model, the model decides: brain.voice)
        if give and (world.my_birthday or sum(map(ord, npc_id)) + world.day * 7 & 3 == 0):
            it = bags.ITEMS[give[world.day % len(give)]]
            text = f"Happy birthday! I made you a cake!{tail}" if world.my_birthday else f"{text} Here, I kept some {it['name']} for you."
            extra = dict(items={give[world.day % len(give)]: 1}, from_npc=npc_id)
        social = 8 if world.talks.get(npc_id, 0) < CHATS_FRESH else 2
        return Outcome({"speaker_id": npc_id, "text": text}, player_loc, 1, [change],
                       told, cheer(world, chat_fun(world, npc_id), social), **extra,
                       gesture=temper.gesture_for(world.temper(npc_id), npc.mood, npc_id + world.game_time,
                                                    temper.closeness(world.affinity.get(npc_id, 0), bool(love.stage(world.love, npc_id)))))

    if kind == "ask_food":
        t = world.temper(npc_id)
        ok, why = shares_food(world, npc_id)
        no = None
        if not ok:
            no = ({"already shared earlier": "I already gave you something a little while ago. Get a proper meal!",
                   "sick": "*cough* Better not take food from me today, I'm sick.",
                   "hungry too": "Sorry, I'm starving myself, I've got nothing to spare."}.get(why)
                  or temper.line(t, "no"), why)
        if no:
            return Outcome({"speaker_id": npc_id, "text": no[0]}, player_loc, 0,
                           [{"id": npc_id, "mood_delta": 0, "affinity_delta": 0}],
                           f"{walk}You asked {npc.name} for something to eat. {npc.name} said no ({no[1]}).",
                           gesture={"grumpy": "cross_arms", "shy": "shy"}.get(t, "shake_head"))
        food = food_from(world, npc_id)
        what, icon = bags.ITEMS[food]["name"], bags.ITEMS[food]["icon"]
        return Outcome({"speaker_id": npc_id, "text": f"Here, have this. {'You look hungry!' if world.player_needs['hunger'] >= 40 else 'Keep it for later!'}{tail}"}, player_loc, 1,
                       [{"id": npc_id, "mood_delta": 1, "affinity_delta": 1}],
                       f"{walk}{npc.name} gave you {what} {icon}. It is in your backpack: eat it when you like.",
                       cheer(world, 3), gesture="nod", fed_by=npc_id, items={food: 1}, from_npc=npc_id)

    if kind == "gift" and family.child(npc) and re.search(r"\b(wine|beer|whisk(e)?y|rum|ring|cigar\w*)\b|酒|烟|戒指", p["item"], re.I):
        return Outcome({"speaker_id": npc_id, "text": "I'm not allowed to have that. I'm a kid!"}, player_loc, 0, [],
                       f"{walk}That is nothing for a child. {npc.name} gives it back.", gesture="shake_head")
    if kind == "gift":
        item, taken = p["item"], {}
        if world.bag is not None and not bags.handmade(item):       # it has to be in your backpack
            have = [k for k, n in world.bag.items() if n > 0]
            iid = bags.find(item, only=have) or (have[0] if item == "a small gift" and have else None)
            if iid is None:
                known = bags.find(item)
                shop = shop_for(world, known) if known else None
                hint = f" You can buy it at {where_name(shop)} for {bags.ITEMS[known]['price']} coins." if shop else \
                    " Look in your backpack for something to give." if have else " Your backpack is empty."
                return Outcome(None, player_loc, 0, [], f"{walk}You have no {item if item != 'a small gift' else 'gift'} with you.{hint}")
            taken = {iid: -1}
            item = bags.ITEMS[iid]["name"]
        if npc_id in world.gifted:                 # a second present the same day is just too much
            d_mood, d_aff, pts = 1, 0, 0
            text = "Another one? You're spoiling me, you really don't have to!"
        elif _likes(item, npc.likes):
            d_mood, d_aff, pts = 10, 8, 5
            text = f"Wow, {item}! I love it, thank you so much!{tail}"
        elif _dislikes(item, npc.dislikes):
            d_mood, d_aff, pts = -5, -5, 0
            text = f"Um... {item}? Thanks, I guess. I don't really need it."
        else:
            d_mood, d_aff, pts = 4, 3, 2
            text = f"{item[:1].upper() + item[1:]} for me? That's so thoughtful, thanks!{tail}"
        birthday = npc_id in world.birthdays and npc_id not in world.gifted
        if birthday and d_mood > 0:
            d_mood, d_aff, text = d_mood + 8, d_aff * 2, f"You remembered my birthday! {text}"
        romance = {"npc_id": npc_id, "romance": 6 if d_aff >= 8 else 3} if d_aff > 0 and npc_id in world.love else None
        return Outcome({"speaker_id": npc_id, "text": text}, player_loc, pts,
                       [{"id": npc_id, "mood_delta": d_mood, "affinity_delta": d_aff}],
                       f"{walk}You gave {item} to {npc.name}{' for their birthday' if birthday else ''}.",
                       cheer(world, 3), items=taken, love=romance, wish=npc_id if birthday else None)

    if kind == "invite_party" and family.child(npc):
        return Outcome({"speaker_id": npc_id, "text": "A party? I have to be in bed by then..."}, player_loc, 0, [],
                       f"{walk}{npc.name} is a child: the party is too late in the evening.", gesture="shake_head")
    if kind == "invite_party":
        place = where_name(p["location_id"])
        if affinity >= 0 and npc.mood >= 20:
            days, start, end = party_time(world.game_time)
            when = f"{'tomorrow' if days else 'today'} at {start}"
            text = f"Sounds great! See you at {place} {when}, I'll be there.{tail}"
            party = {"npc_id": npc_id, "place": p["location_id"], "in_days": days, "from": start, "to": end}
            change, pts, verb = {"id": npc_id, "mood_delta": 5, "affinity_delta": 5}, 3, "said yes"
        else:
            party, when = None, party_time(world.game_time)
            when = f"{'tomorrow' if when[0] else 'today'} at {when[1]}"
            text = "Thanks for asking, but I'll pass this time."
            change, pts, verb = {"id": npc_id, "mood_delta": 0, "affinity_delta": -1}, 0, "said no"
        return Outcome({"speaker_id": npc_id, "text": text}, player_loc, pts, [change],
                       f"{walk}You invited {npc.name} to a party at {place}, {when}. {npc.name} {verb}.", party=party)

    if kind == "suggest_plan":
        place, when = where_name(p["location_id"]), p["time"]
        activity = p.get("activity") or f"Spending time at {place}"
        if affinity >= 0 and npc.mood >= 20:
            text = f"Good idea! From now on I'll go to {place} at {when} every day.{tail}"
            return Outcome({"speaker_id": npc_id, "text": text}, player_loc, 2,
                           [{"id": npc_id, "mood_delta": 3, "affinity_delta": 2}],
                           f"{walk}{npc.name} takes up a new habit: {place} at {when} every day.",
                           plan={"npc_id": npc_id, "time": when, "location": p["location_id"], "activity": activity})
        text = "Hmm, I like my days the way they are. Maybe some other time."
        return Outcome({"speaker_id": npc_id, "text": text}, player_loc, 0,
                       [{"id": npc_id, "mood_delta": 0, "affinity_delta": 0}],
                       f"{walk}You suggested {npc.name} go to {place} at {when} every day. {npc.name} said no.")

    if kind == "lead":
        t, dest = world.temper(npc_id), p["location_id"]
        if dest == player_loc:
            return Outcome({"speaker_id": npc_id, "text": "We're already here!"}, player_loc, 0, [],
                           f"You are already at {where_name(dest)}.", gesture="point")
        ok, why = willing(world, npc_id, busy_bar=5)        # showing the way is soon done: most people do, at work too
        if not ok:
            return Outcome({"speaker_id": npc_id, "text": temper.line(t, "no")}, player_loc, 0,
                           [{"id": npc_id, "mood_delta": 0, "affinity_delta": 0}],
                           f"{walk}{npc.name} won't take you there right now ({why}).",
                           gesture={"grumpy": "cross_arms", "shy": "shy", "lazy": "yawn"}.get(t, "shake_head"))
        return Outcome({"speaker_id": npc_id, "text": f"{temper.line(t, 'yes')} This way!"}, dest, 1,
                       [{"id": npc_id, "mood_delta": 1, "affinity_delta": 1}],
                       f"{npc.name} takes you to {where_name(dest)}.", cheer(world, 3, 10),
                       company={"npc_id": npc_id, "kind": "lead", "minutes": 60, "place": dest}, gesture="point")

    if kind in ("follow", "come_here"):
        kind_now = world.company.get(npc_id, {}).get("kind")
        if kind == "come_here" and where == player_loc:
            return Outcome({"speaker_id": npc_id, "text": "I'm right here!"}, player_loc, 0, [],
                           f"{npc.name} is already here with you.", gesture="wave")
        ok, why = willing(world, npc_id)
        t = world.temper(npc_id)
        if kind == "follow" and kind_now == "follow" and not p.get("location_id"):
            return Outcome({"speaker_id": npc_id, "text": temper.line(t, "yes")}, player_loc, 0, [],
                           f"{npc.name} is already walking with you.", gesture="nod")
        if not ok:
            return Outcome({"speaker_id": npc_id, "text": temper.line(t, "no")}, player_loc, 0,
                           [{"id": npc_id, "mood_delta": 0, "affinity_delta": 0}],
                           f"{walk}{npc.name} won't come along right now ({why}).",
                           gesture={"grumpy": "cross_arms", "shy": "shy", "lazy": "yawn"}.get(t, "shake_head"))
        if kind == "come_here":
            return Outcome({"speaker_id": npc_id, "text": temper.line(t, "yes")}, player_loc, 1,
                           [{"id": npc_id, "mood_delta": 1, "affinity_delta": 1}],
                           f"You called {npc.name} over. {npc.name} is coming to {where_name(player_loc)}.",
                           company={"npc_id": npc_id, "kind": "come", "minutes": 60, "place": player_loc},
                           gesture="wave")
        dest = p.get("location_id") or player_loc
        go = f" You both head to {where_name(dest)}." if dest != player_loc else ""
        return Outcome({"speaker_id": npc_id, "text": temper.line(t, "yes")}, dest, 2,
                       [{"id": npc_id, "mood_delta": 2, "affinity_delta": 2}],
                       f"{walk}{npc.name} is walking with you now.{go}",
                       company={"npc_id": npc_id, "kind": "follow", "minutes": 120, "place": dest},
                       gesture="nod")

    if kind == "stop_follow":
        t = world.temper(npc_id)
        if npc_id not in world.company:
            return Outcome(None, player_loc, 0, [], f"{npc.name} isn't with you.")
        bye = {"cheerful": "Okay! That was fun, see you around!", "shy": "Oh... okay. Bye...",
               "grumpy": "Finally. My feet hurt.", "calm": "Alright. Take care.",
               "dramatic": "Parting is such sweet sorrow! Farewell!", "lazy": "Cool, cool. Later."}[t]
        return Outcome({"speaker_id": npc_id, "text": bye}, player_loc, 0, [],
                       f"{npc.name} goes back to their day.",
                       company={"npc_id": npc_id, "kind": "stop"}, gesture="wave")

    if kind == "gesture":
        g, t, mood = p["gesture"], world.temper(npc_id), npc.mood
        close = {"hug": 25, "handshake": -20, "high_five": 0}.get(g)
        if close is not None:                  # a grumpy one needs to know you better, a cheerful one less
            close -= warmth(world, npc_id)
        if close is not None and (affinity < close or mood < -10):
            # not close enough for that: they step back
            text = {"hug": "Whoa, maybe not a hug just yet.", "handshake": "...No thanks.",
                    "high_five": "Uh... I'll leave you hanging, sorry."}[g]
            return Outcome({"speaker_id": npc_id, "text": text}, player_loc, 0,
                           [{"id": npc_id, "mood_delta": -1, "affinity_delta": 0}],
                           f"{walk}You went for a {g.replace('_', ' ')} with {npc.name}, but {npc.name} stepped back.",
                           gesture={"shy": "shy", "grumpy": "cross_arms"}.get(t, "shake_head"), player_gesture=g)
        warm = {"hug": (5, 4), "handshake": (2, 2), "high_five": (4, 3)}.get(g, (2, 1))
        if g in ("shake_head", "facepalm", "cross_arms", "stomp", "point"):
            warm = (-2, -1)
        reply = {"hug": "Aww, come here!", "handshake": "Nice to meet you properly.",
                 "high_five": "Yeah! Up top!"}.get(g) or temper.line(t, "hi")
        return Outcome({"speaker_id": npc_id, "text": reply}, player_loc, 1 if warm[0] > 0 else 0,
                       [{"id": npc_id, "mood_delta": warm[0], "affinity_delta": warm[1]}],
                       f"{walk}You {g.replace('_', ' ')} at {npc.name}." if close is None
                       else f"{walk}You and {npc.name} {g.replace('_', ' ')}.",
                       cheer(world, GESTURE_FUN.get(g, 2)) if warm[0] > 0 else None,
                       gesture=g if close is not None else temper.gesture_for(t, mood, npc_id + g),
                       player_gesture=g)

    if kind == "hold_grudge":
        return Outcome({"speaker_id": npc_id, "text": "...I'll remember that."}, player_loc, -2,
                       [{"id": npc_id, "mood_delta": -15, "affinity_delta": -20}],
                       f"{walk}{npc.name} is upset by what you said and will hold a grudge.")

    raise InvalidAction(f"unhandled action {kind!r}")   # pragma: no cover


def heart(kind: str, npc_id: str, world: World, at: str, tail: str) -> Outcome:
    """Flirting, asking out, proposing, breaking up. The rules (app/love.py) decide how it goes."""
    npc, t = world.npcs[npc_id], world.temper(npc_id)
    say = lambda s: {"speaker_id": npc_id, "text": s}                    # noqa: E731
    change = lambda m, a: [{"id": npc_id, "mood_delta": m, "affinity_delta": a}]   # noqa: E731
    now = love.stage(world.love, npc_id)
    if family.child(npc):
        return Outcome(say("Eww, no! I'm a kid!"), at, 0, change(-3, -3), f"{npc.name} is a child. That is out of the question.",
                       gesture="shake_head")
    if not love.adult(npc, world.notes.get(npc_id, "")):
        return Outcome(say("Let's just be friends, okay?"), at, 0, [], f"{npc.name} is just a friend, and that is how it stays.",
                       gesture="shake_head")
    if kind == "break_up":
        if not now:
            return Outcome(say("Break up? We aren't together."), at, 0, [], f"You and {npc.name} are not together.", gesture="surprised")
        word = {"married": "You and {} are divorced. They move back out.", "engaged": "You called off the wedding with {}."}.get(
            now, "You broke up with {}.").format(npc.name)
        return Outcome(say("So this is how it ends... Please leave me alone for a while."), at, 0, change(-30, -30), word,
                       life.apply_effects(world.player_needs, {"effects": {"fun": -20}}),
                       love={"npc_id": npc_id, "stage": "", "romance": -100}, gesture="cry")
    if kind == "flirt":
        ok, why = love.welcome(world, npc_id)
        if not ok:
            text = {"shy": "Oh! Um... I... let's just talk...", "grumpy": "Don't be ridiculous."}.get(t, "Ha, easy there! We hardly know each other.")
            return Outcome(say(text), at, 0, change(-2, -1), f"You flirted with {npc.name}, but it falls flat ({why}).",
                           gesture={"shy": "shy", "grumpy": "cross_arms"}.get(t, "shake_head"))
        times = world.love.get(npc_id, {}).get("flirts", {})
        again = times.get("n", 0) if times.get("day") == world.day else 0
        gain = 0 if again >= love.FLIRTS_A_DAY else love.FLIRT_GAIN
        text = {"shy": "Oh... *blushes* You... you really think so?", "grumpy": "Hmph. ...You're not so bad yourself.",
                "dramatic": "Be still, my beating heart!", "lazy": "Heh. Smooth."}.get(t, "Oh, stop it, you! ...No, go on.")
        return Outcome(say(text), at, 1, change(3, 1 if gain else 0),
                       f"You flirted with {npc.name}. " + ("Sparks fly. ❤️" if gain else "It is sweet, but enough for one day."),
                       cheer(world, 6 if gain else 1, 10), love={"npc_id": npc_id, "romance": gain, "flirt": True},
                       gesture="shy" if t == "shy" else "hand_on_heart")
    what = "date" if kind == "ask_out" else "marry"
    if what == "marry" and not world.can_marry:
        return Outcome(None, at, 0, [], "Log in first: a guest's town is not saved, and a wedding should be.")
    ok, why = love.says_yes(world, npc_id, what)
    if not ok:
        quiet = why.startswith("you ")                   # nothing wrong between you, it just makes no sense now
        text = {"you have no ring": "Are you... wait, where is the ring?",
                "you are already together": "Silly, we already are!"}.get(why) or (
            "You're spoken for, aren't you? Go home." if why.startswith("you are with") else
            "Slow down! We're not even a couple." if why == "you are not even dating" else
            "We already said yes to each other!" if why.startswith("you are already") else
            "I like you, I do... but it's too soon. Give me time.")
        return Outcome(say(text), at, 0, change(0, 0) if quiet else change(-1, -1),
                       f"You {'asked ' + npc.name + ' out' if what == 'date' else 'proposed to ' + npc.name}. {npc.name} said no ({why}).",
                       gesture="surprised" if quiet else "shy")
    if what == "date":
        return Outcome(say(f"Yes! I was hoping you'd ask.{tail}"), at, 5, change(10, 5), f"You and {npc.name} are a couple now! ❤️",
                       cheer(world, 25, 20), love={"npc_id": npc_id, "stage": "dating", "romance": 5}, gesture="hug", player_gesture="hug")
    return Outcome(say(f"Yes! Yes, a thousand times yes!{tail}"), at, 10, change(20, 5),
                   f"{npc.name} said yes! 💍 You are engaged.", cheer(world, 40, 20), items={"ring": -1},
                   love={"npc_id": npc_id, "stage": "engaged", "romance": 10}, gesture="hug", player_gesture="hug")


def log_entries(text: str, actor_id: str, action: dict, outcome: Outcome, world: World,
                message_id: str, npc_names: dict[str, str]) -> list[dict]:
    """The log lines one message produces (docs/api.md section 5)."""
    base = {"ts": now_iso(), "game_time": world.game_time, "message_id": message_id}
    rows = [dict(base, id=new_id("l"), type="player_command", actor_id=actor_id, text=text),
            dict(base, id=new_id("l"), type="action", actor_id=actor_id, text=outcome.narration)]
    if outcome.reply:
        sid = outcome.reply["speaker_id"]
        rows.append(dict(base, id=new_id("l"), type="npc_reply", actor_id=sid,
                         text=f"{npc_names.get(sid, sid)}: {outcome.reply['text']}"))
    return rows
