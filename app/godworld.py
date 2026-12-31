"""God mode: one player's own changes to their town, kept in their save (User.world).

Every player starts from the same starting town (the seed). Everything they change after that
lives only in their own save, on top of it: nobody else sees it, and "Start over" brings the
starting town back. Kinds of change:

    dead      people who died: [{"id", "name", "x", "y", "day", "time"}] (the grave is drawn at x, y)
    ruins     buildings that collapsed: [location id]
    removed   ruins a new building was put up on: [location id] (gone from the map)
    hidden    buildings this player hid: [location id] (the show / hide button)
    moved     buildings this player moved: {location id: {"x", "y"}}
    roads     new roads: [{"id", "kind", "width", "side", "points": [{"join": {...}} | {"x", "y"}]}]
    locations new buildings: [Location dict]
    npcs      new people: [NPC dict]
    seq, rev  counters (new ids; the map version of this world)

Only lists of objects and plain values: Firestore cannot store a list inside a list.
`view()` puts it all together; `execute()` carries out one checked god action.
"""
from __future__ import annotations

import copy
import heapq
import json
import math
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import townmap
from .models import NPC, Location

# plans: changes to someone's day, [{"npc", "time", "location", "activity"}] (god mode or a chat)
KEYS = ("dead", "ruins", "removed", "hidden", "roads", "locations", "npcs", "plans")
MAX_BUILD = 10                   # buildings one command may put up
ROAD_STEP = 800                  # px a new road grows
ENDLESS = 10 ** 7                # px: the land has no edge a town could ever reach
HOUSE_TINTS = (0, 10, 20)         # a touch more golden: a house is never bright violet, crimson or teal
FALLBACK = "square"              # where people go when their place is gone


class GodError(ValueError):
    """A god action that cannot be done (the message says why, in plain words)."""


def empty() -> dict:
    return {k: [] for k in KEYS} | {"moved": {}, "seq": 0, "rev": 0}


def norm(w: dict | None) -> dict:
    """A complete world dict (old saves, or none yet)."""
    out = empty()
    for k, v in (w or {}).items():
        out[k] = copy.deepcopy(v)
    return out


@dataclass
class View:
    """The town as this player has it now."""
    settings: dict                       # map settings with their new roads (and junctions)
    map_locations: list[Location]        # everything drawn on the map, ruins too
    locations: dict[str, Location]       # places people can go (no ruins)
    npcs: dict[str, NPC]                 # the living
    ruins: set[str] = field(default_factory=set)
    added_locations: set[str] = field(default_factory=set)
    added_roads: set[str] = field(default_factory=set)
    graves: list[dict] = field(default_factory=list)


def _resolve_join(roads: list[dict], junctions: dict, new_id: str, join: dict):
    """Where a new road meets an old one, made a shared junction so the walk graph joins the two:
    an end of that road, or ("at") any point along it, where the old road gets one more point."""
    base = next((r for r in roads if r["id"] == join["road"]), None)
    if base is None:
        return None
    pts = base["points"]
    i = 0 if join.get("end") == "first" else len(pts) - 1
    if "at" in join:
        at = (join["at"]["x"], join["at"]["y"])
        ctrl = [townmap.point(p, junctions) for p in pts]
        i = min(range(len(ctrl)), key=lambda k: math.dist(ctrl[k], at))
        if math.dist(ctrl[i], at) > 30:                   # between two of its points: add one there
            seg, best = 0, None
            for idx, xy in townmap.smooth(ctrl):
                seg = idx if idx is not None else seg
                d = math.dist(xy, at)
                if best is None or d < best[0]:
                    best = (d, seg, xy)
            i = best[1] + 1
            pts.insert(i, {"x": round(best[2][0]), "y": round(best[2][1])})
    p = pts[i]
    if isinstance(p, str):
        return p
    name = f"gj_{new_id}"
    while name in junctions:
        name += "b"
    junctions[name] = {"x": p["x"], "y": p["y"]}
    pts[i] = name
    return name


def _attach(s: dict, road: dict) -> None:
    """Put a road god mode made into the map settings, joined to the roads it meets."""
    r = copy.deepcopy(road)
    pts = []
    for p in r["points"]:
        if isinstance(p, dict) and "join" in p:
            name = _resolve_join(s["roads"], s["junctions"], r["id"], p["join"])
            if name:
                pts.append(name)
        else:
            pts.append(p)
    r["points"], r["added"] = pts, True
    s["roads"].append(r)


CREEK_STEP = 520                 # px between two bends of the creek beyond the picture
CREEK_AHEAD = 2600               # how far past the last road or building it is laid out already


def _creek_on(s: dict, places: list) -> None:
    """The creek flows on as far as the town has grown north and south (and a road's length more, so
    a new road knows where it will need a bridge). The bends are drawn by a hash: the same always."""
    ys = [townmap.point(p, s["junctions"])[1] for r in s["roads"] for p in r.get("points", [])] + \
        [y for l in places for y in (l.y, l.y + l.height)]
    if not ys or not s.get("water"):
        return
    for name, way, reach in (("creek_north", -1, min(ys) - CREEK_AHEAD), ("creek_south", 1, max(ys) + CREEK_AHEAD)):
        old = next((c for c in s["water"] if c["id"] == name), None)
        if old is None:
            continue
        end = old["points"][-1]
        pts, k = [dict(end)], 0
        while (pts[-1]["y"] - reach) * way < 0:
            k += 1
            off = random.Random(f"{name}:{k}").randint(-110, 110)
            pts.append({"x": end["x"] + off, "y": end["y"] + way * CREEK_STEP * k})
        if k:                                             # wild: not in the picture, the page draws it
            s["water"] = s["water"] + [dict(old, id=name + "_on", points=pts, wild=True)]


def view(w: dict | None, base_locations: list[Location], base_npcs: list[NPC], settings: dict,
         friends=None) -> View:
    w = norm(w)
    s = dict(settings)
    s["roads"] = copy.deepcopy(settings.get("roads", []))
    s["junctions"] = copy.deepcopy(settings.get("junctions", {}))
    added_roads = set()
    for r in w["roads"]:
        _attach(s, r)
        added_roads.add(r["id"])

    gone = set(w["removed"])
    hidden = set(w["hidden"])
    ruins = set(w["ruins"]) - gone
    locs = []
    for l in base_locations + [Location(**d) for d in w["locations"]]:
        if l.id in gone:
            continue
        if l.id in hidden and l.visible:
            l = copy.copy(l)
            l.visible = False
        if l.id in w["moved"]:
            to = w["moved"][l.id]
            dx, dy = to["x"] - l.x, to["y"] - l.y
            l = copy.copy(l)
            l.x, l.y = to["x"], to["y"]
            if l.door:                                    # the door moves along (its bends too)
                l.door = {**l.door, "x": l.door["x"] + dx, "y": l.door["y"] + dy}
                if "via" in l.door:
                    l.door["via"] = [{"x": x + dx, "y": y + dy} for x, y in map(townmap.as_xy, l.door["via"])]
        locs.append(l)
    _creek_on(s, locs)
    dead = {d["id"] for d in w["dead"]}
    npcs = {n.id: n for n in base_npcs + [NPC(**{k: x for k, x in d.items() if k != "cast"}) for d in w["npcs"]] if n.id not in dead}
    copied = set()
    for pl in w["plans"]:                                 # your changes to their day, laid over their schedule
        n = npcs.get(pl["npc"])
        if n is None:
            continue
        if n.id not in copied:                            # never change the town's own NPC objects
            n = npcs[n.id] = copy.copy(n)
            copied.add(n.id)
        n.schedule = sorted([e for e in n.schedule if e["time"] != pl["time"]]
                            + [{"time": pl["time"], "location": pl["location"], "activity": pl["activity"], "fixed": True}],
                            key=lambda e: e["time"])
    spouse = w.get("spouse")                              # married: they live with the player now
    if spouse in npcs and any(l.id == "player_home" for l in locs):
        from . import life, love
        npcs[spouse] = love.moved_in(npcs[spouse], "player_home", life.workplace(npcs[spouse]))
    _rehouse(npcs, {l.id: l for l in locs if l.id not in ruins}, {d["id"]: d.get("was", "") for d in w["locations"]}, friends)
    graves = list(w["dead"]) + ([w["my_grave"]] if w.get("my_grave") else [])
    cem = next((l for l in locs if l.type == "cemetery" and l.id not in ruins), None)
    if cem:                                              # a cemetery: everyone who died rests there, in rows
        graves = [{**d, "x": int(cem.x + cem.width * (0.22 + (i % 5) * 0.14)),
                   "y": int(cem.y + cem.height * (0.48 + (i // 5 % 3) * 0.14))} for i, d in enumerate(graves)]
    return View(settings=s, map_locations=locs,
                locations={l.id: l for l in locs if l.id not in ruins},
                npcs=npcs, ruins=ruins,
                added_locations={d["id"] for d in w["locations"]},
                added_roads=added_roads, graves=graves)


INN_ROOMS = 6                     # people who lost their home the inn can take in


def _rehouse(npcs: dict, places: dict, added: dict | set, friends=None) -> None:
    """Everyone whose home collapsed finds somewhere else to sleep, and their day goes there:
    an empty new house in town (they move in), else a room at the inn, else a friend's sofa
    (the friend they like best, else the nearest neighbour). Changes copies, never the town's NPCs."""
    lost = sorted(n.id for n in npcs.values() if n.home and n.home not in places)
    if not lost:
        return
    homes = {n.home for n in npcs.values() if n.home in places}
    was = added if isinstance(added, dict) else {i: "" for i in added}   # new building -> whose ruins it stands on
    empty = [i for i in sorted(was) if i in places and places[i].type == "house" and i not in homes]
    inn = next((l.id for l in sorted(places.values(), key=lambda l: l.id) if l.type == "hotel"), None)
    likes = None
    at_inn = 0
    # a new house where theirs stood is theirs, before anyone else picks
    own = {nid: next((i for i in empty if was[i] == npcs[nid].home), None) for nid in lost}
    empty = [i for i in empty if i not in own.values()]
    for nid in lost:
        n = npcs[nid]
        old = n.home
        if own[nid] or empty:
            new, how = own[nid] or empty.pop(0), "home"            # moves into the new house
        elif inn and at_inn < INN_ROOMS:
            new, how, at_inn = inn, "inn", at_inn + 1
        else:
            if likes is None:                                      # only asked when someone needs a sofa
                likes = (friends() if callable(friends) else friends) or {}
            pals = [f for f in likes.get(nid, []) if f in npcs and npcs[f].home in places and f not in lost]
            if not pals:                                           # nobody close: the nearest neighbour
                o = next((l for l in [places.get(old)] if l), None)
                pals = sorted((f for f in npcs if f != nid and npcs[f].home in places
                               and places[npcs[f].home].type in ("house", "apartment")),
                              key=lambda f: (abs(places[npcs[f].home].x - (o.x if o else 0))
                                             + abs(places[npcs[f].home].y - (o.y if o else 0)), f))
            new, how = (npcs[pals[0]].home, "friend") if pals else (FALLBACK, "street")
            host = npcs[pals[0]].name if pals else ""
        if new not in places:
            new = next(iter(places))
        stay = {"inn": "Staying at the inn", "home": "Settling into the new house",
                "friend": f"Staying over at {host}'s" if how == "friend" else "", "street": "Looking for a place to stay"}[how]
        n = npcs[nid] = copy.copy(n)
        n.home = new
        n.schedule = [dict(e, location=new, activity=e["activity"] if how == "home" else
                           (stay if "home" in e["activity"].lower() or "sleep" in e["activity"].lower()
                            or "wak" in e["activity"].lower() else e["activity"]))
                      if e["location"] == old else e for e in n.schedule]
        if n.current_location == old:
            n.current_location = new


# ---------------------------------------------------------------- what the words mean
TYPE_WORDS = {
    "house": ("house", "home", "cottage", "房子", "房屋", "住宅", "小屋", "民居", "家"),
    "apartment": ("apartment", "flat", "公寓"),
    "bakery": ("bakery", "面包"),
    "cafe": ("cafe", "café", "coffee", "咖啡"),
    "library": ("library", "图书馆"),
    "school": ("school", "学校"),
    "clinic": ("clinic", "hospital", "doctor", "诊所", "医院"),
    "tavern": ("tavern", "pub", "bar", "inn", "酒馆", "酒吧"),
    "store": ("store", "shop", "market", "商店", "杂货", "超市"),
    "flower": ("flower", "florist", "花店"),
    "salon": ("salon", "barber", "hair", "理发", "美发"),
    "gym": ("gym", "fitness", "健身"),
    "cinema": ("cinema", "movie", "theater", "theatre", "电影"),
    "chapel": ("chapel", "church", "教堂"),
    "museum": ("museum", "博物馆"),
    "hotel": ("hotel", "旅馆", "酒店", "宾馆"),
    "post": ("post office", "post", "mail", "邮局"),
    "workshop": ("workshop", "carpenter", "工坊", "木工", "作坊"),
    "music_hall": ("music hall", "concert", "音乐厅"),
    "town_hall": ("town hall", "city hall", "市政厅"),
    "park": ("park", "公园"),
    "farm": ("farm", "农场"),
    "pool": ("pool", "swimming", "游泳"),
    "bookshop": ("bookshop", "bookstore", "book shop", "书店"),
    "tea_house": ("tea house", "teahouse", "tea room", "茶馆", "茶室", "茶楼"),
    "ice_cream": ("ice cream", "ice-cream", "gelato", "冰淇淋", "冰激凌", "雪糕"),
    "cemetery": ("cemetery", "graveyard", "churchyard", "墓地", "墓园", "公墓", "坟地"),
    "windmill": ("windmill", "mill", "风车", "磨坊"),
    "fire_station": ("fire station", "firehouse", "消防站", "消防局"),
    "toy_shop": ("toy shop", "toyshop", "toy store", "玩具店"),
    "bathhouse": ("bathhouse", "bath house", "hot spring", "sauna", "澡堂", "浴场", "温泉", "浴室"),
    "greenhouse": ("greenhouse", "glasshouse", "温室", "花房", "暖房"),
    "fishing_hut": ("fishing hut", "fishing cabin", "fishing", "dock", "pier", "渔屋", "钓鱼", "渔夫小屋", "钓鱼小屋", "钓鱼屋", "码头"),
}
BUILDABLE = tuple(TYPE_WORDS)

# what someone who does this job works at
OCCUPATION_TYPES = (
    (("bak", "面包"), "bakery"), (("barista", "coffee", "咖啡"), "cafe"),
    (("librar", "图书"), "library"), (("teach", "老师", "教师"), "school"),
    (("doctor", "nurse", "医生", "护士"), "clinic"), (("hair", "barber", "stylist", "理发", "美发"), "salon"),
    (("farm", "农"), "farm"), (("flor", "flower", "花"), "flower"), (("post", "mail", "邮"), "post"),
    (("bartend", "innkeep", "tavern", "酒"), "tavern"), (("mayor", "clerk", "市长", "官员"), "town_hall"),
    (("carpent", "smith", "build", "木匠", "铁匠"), "workshop"), (("music", "sing", "音乐", "歌"), "music_hall"),
    (("shop", "store", "merchant", "店员", "商人"), "store"), (("trainer", "coach", "教练"), "gym"),
    (("priest", "pastor", "牧师", "神父"), "chapel"), (("curator", "馆长"), "museum"),
    (("receptionist", "前台"), "hotel"), (("projection", "放映"), "cinema"),
    (("miller", "磨坊"), "windmill"), (("firefight", "fireman", "消防"), "fire_station"),
    (("toymaker", "toy", "玩具"), "toy_shop"), (("bath", "澡堂"), "bathhouse"),
    (("gardener", "botanist", "园丁"), "greenhouse"), (("fisher", "渔"), "fishing_hut"),
    (("gravedigger", "caretaker", "守墓"), "cemetery"),
    (("bookseller", "书商", "书店"), "bookshop"), (("tea", "茶"), "tea_house"), (("ice cream", "gelato", "冰淇淋"), "ice_cream"),
)
JOB_WORDS = {"bakery": "Baking bread", "cafe": "Making coffee", "library": "Sorting books",
             "school": "Teaching class", "clinic": "Seeing patients", "salon": "Cutting hair",
             "farm": "Working the fields", "flower": "Making bouquets", "post": "Sorting the mail",
             "tavern": "Running the tavern", "town_hall": "Running town business", "workshop": "Fixing furniture",
             "music_hall": "Practicing music", "store": "Restocking the shelves", "gym": "Training people",
             "chapel": "Looking after the chapel", "museum": "Showing visitors around",
             "hotel": "Welcoming guests", "cinema": "Selling tickets", "bookshop": "Selling books",
             "tea_house": "Brewing tea", "ice_cream": "Scooping ice cream", "cemetery": "Tending the graves",
             "windmill": "Grinding flour", "fire_station": "Polishing the fire engine", "toy_shop": "Making toys",
             "bathhouse": "Looking after the baths", "greenhouse": "Watering the plants", "fishing_hut": "Mending the nets"}
# names for newcomers: the cast are only faces and characters, a newcomer gets the name the player
# gives, else one of these (never someone else's in this town)
NAMES = {
    "woman": ("Lily", "Nora", "Rosa", "Tina", "Uma", "Yara", "Zoe", "Mia", "Olive", "Hazel", "Iris",
              "June", "Ada", "Elsie", "Maya", "Ruth", "Lena", "Pearl", "Daisy", "Mabel", "Nell", "Faye",
              "Lucy", "Stella", "Agnes", "Bonnie", "Cora", "Edith", "Flora", "Lottie"),
    "man": ("Max", "Oscar", "Paul", "Quinn", "Sam", "Xavier", "Ned", "Pete", "Hugo", "Milo", "Owen",
            "Rex", "Theo", "Walt", "Abe", "Cal", "Dex", "Ezra", "Finn", "Hank", "Ike", "Jude", "Lars",
            "Moss", "Nico", "Reid", "Rudy", "Seth", "Wade", "Zeke"),
}


# Chinese names: the usual ones for foreign names, then what the last character usually says
ZH_MEN = ("雨果", "雷克斯", "马克", "杰克", "汤姆", "鲍勃", "大卫", "彼得", "约翰", "亨利", "山姆", "本", "保罗", "麦克", "迈克", "卢卡", "艾伦")
ZH_WOMEN = ("莉莉", "露西", "爱丽丝", "艾丽丝", "玛丽", "安妮", "艾米", "索菲", "苏菲", "伊芙", "格蕾丝", "艾玛", "凯特", "多丽丝")
ZH_MAN = "伟强军刚勇杰磊涛斌明辉鹏龙虎刚峰雷宇浩豪志斯克德特尔"
ZH_WOMAN = "莉丽梅兰娜芳娟婷燕雪霞玲琳静慧倩薇莎妮娅花英珍红艳萍蓉"


# who a new place needs to run it: a newcomer whose job nobody says takes the first of these that is free
OPENINGS = {"tavern": "Bartender", "cafe": "Barista", "bakery": "Baker", "tea_house": "Tea maker", "ice_cream": "Ice cream maker",
            "clinic": "Doctor", "bookshop": "Bookseller", "flower": "Florist", "store": "Shopkeeper", "cinema": "Projectionist",
            "library": "Librarian", "gym": "Fitness trainer", "music_hall": "Musician", "salon": "Hairdresser",
            "bathhouse": "Bath keeper", "toy_shop": "Toymaker"}


def unstaffed(v: View) -> list[Location]:
    """The places god mode built that nobody works at yet, the most needed first."""
    from . import life
    staff, order = {life.workplace(n) for n in v.npcs.values()}, list(OPENINGS)
    return sorted((v.locations[i] for i in v.added_locations if i in v.locations and i not in staff
                   and v.locations[i].type in OPENINGS), key=lambda l: (order.index(l.type), l.id))


def type_from(text: str) -> str | None:
    t = text.lower()
    best = None
    for kind, words in TYPE_WORDS.items():
        for w in words:
            i = t.find(w)
            if i >= 0 and (best is None or len(w) > best[1]):
                best = (kind, len(w))
    return best[0] if best else None


def job_type(occupation: str) -> str | None:
    o = occupation.lower()
    return next((kind for words, kind in OCCUPATION_TYPES if any(w in o for w in words)), None)


# ---------------------------------------------------------------- geometry
def _bounds(s: dict):
    return -ENDLESS, -ENDLESS, ENDLESS, ENDLESS


def _road_ends(s: dict):
    """(road id, "first"/"last", (x, y)) for both ends of every road."""
    J = s.get("junctions", {})
    for r in s.get("roads", []):
        if len(r.get("points", [])) < 2 or r.get("kind") == "plaza":
            continue
        yield r["id"], "first", townmap.point(r["points"][0], J)
        yield r["id"], "last", townmap.point(r["points"][-1], J)


def _outer_end(s: dict, side: str):
    ends = list(_road_ends(s))
    if not ends:
        raise GodError("There is no road to grow from.")
    return (min if side == "west" else max)(ends, key=lambda e: e[2][0])


def _rect_hits(r, others, margin=16) -> bool:
    x, y, w, h = r
    return any(x < ox + ow + margin and ox < x + w + margin and y < oy + oh + margin and oy < y + h + margin
               for ox, oy, ow, oh in others)


def _curves(s: dict) -> dict:
    return {c["id"]: c["points"] for c in townmap.road_curves(s)}


def _blocked(rect, s: dict, curves: dict, taken: list) -> bool:
    x, y, w, h = rect
    x0, y0, x1, y1 = _bounds(s)
    W, H = s.get("width", 2400), s.get("height", 1500)
    if x < x0 or y < y0 or x + w > x1 or y + h > y1:
        return True
    if _rect_hits(rect, [(0, 0, W, H)], 30):              # the old town is full: build outside it
        return True
    if _rect_hits(rect, taken):
        return True
    for r in s.get("roads", []):
        half = (r.get("width") or 40) / 2 + 8
        for px, py in curves.get(r["id"], []):
            if x - half < px < x + w + half and y - half < py < y + h + half:
                return True
    for wtr, c in zip(s.get("water", []), townmap.water_curves(s)):
        half = (wtr.get("width") or 30) / 2 + 10
        for px, py in c["points"]:
            if x - half < px < x + w + half and y - half < py < y + h + half:
                return True
    return False


# ---------------------------------------------------------------- the actions
def _next_id(w: dict, prefix: str) -> str:
    w["seq"] += 1
    return f"{prefix}{w['seq']}"


VARIANTS_FILE = Path(__file__).resolve().parents[1] / "data" / "building_variants.json"
_variants: list[dict] | None = None


def variants() -> list[dict]:
    """Extra building pictures, outside and in, made only for god mode (data/building_variants.json)."""
    global _variants
    if _variants is None:
        from .repository.seed import ASSET_DIR
        rows = json.loads(VARIANTS_FILE.read_text(encoding="utf-8")) if VARIANTS_FILE.exists() else []
        _variants = [r for r in rows if (ASSET_DIR / r["image"]).exists()]
    return _variants


# a new kind with no picture yet looks like one of these (until data/building_variants.json has one)
LOOKS_LIKE = {"bookshop": ("library", "store"), "tea_house": ("cafe",), "ice_cream": ("bakery", "cafe"),
              "cemetery": ("park",), "windmill": ("farm", "workshop"), "fire_station": ("town_hall", "workshop"),
              "toy_shop": ("store", "flower"), "bathhouse": ("hotel",), "greenhouse": ("flower",),
              "fishing_hut": ("workshop", "house")}


def _offset(door) -> dict | None:
    """A variant's door, from its top-left: {"x", "y"} or [x, y]; None = bottom middle."""
    if isinstance(door, dict) and "x" in door:
        return {"x": int(door["x"]), "y": int(door["y"])}
    if isinstance(door, (list, tuple)) and len(door) == 2:
        return {"x": int(door[0]), "y": int(door[1])}
    return None


# how a kind is said in messages and names, where its id reads oddly
LABELS = {"flower": "flower shop", "ice_cream": "ice-cream parlour", "festival_ground": "festival ground"}


def _art(kind: str, base: list[Location], w: dict, also=(), skip: int = 0) -> Location:
    """What a new building of this kind looks like: the style this town has used least so far
    (`also`: ones made earlier in the same order), the god-mode pictures before the town's own
    buildings, never the player's own home. `skip` steps to the next-least-used style."""
    same = [l for l in base if l.type == kind and l.image_url and not l.id.startswith("player")]
    extra = [v for v in variants() if v["kind"] == kind]
    pool = len(extra) + len(same)
    n = skip
    if not pool and kind in LOOKS_LIKE:                   # no picture of its own yet: borrow the nearest kind's
        for other in LOOKS_LIKE[kind]:
            same = [l for l in base if l.type == other and l.image_url]
            if same:
                a = same[n % len(same)]
                return Location(**{**a.__dict__, "type": kind, "room": a.room or a.id})
    if not pool:
        raise GodError(f"I don't know how a {kind.replace('_', ' ')} looks yet.")
    keys = [v["id"] for v in extra] + [l.room or l.id for l in same]
    used = [d.get("room") for d in w["locations"] if d["type"] == kind] + [d.get("room") for d in also]
    order = sorted(range(pool), key=lambda j: (used.count(keys[j]), j))
    i = order[skip % pool]
    if i >= len(extra):
        a = same[i - len(extra)]
        return a if a.room else Location(**{**a.__dict__, "room": a.id})   # its seats come along
    v = extra[i]
    from .repository.seed import asset_url
    ref = next((l for l in base if l.image_url), None)
    root = ref.image_url.split("/locations/")[0] if ref else "/static/assets"
    url = lambda rel: asset_url(root, rel) if rel else ""
    return Location(id=v["id"], name=v["id"], description=v.get("description", ""), image_url=url(v["image"]),
                    x=0, y=0, width=v["width"], height=v["height"], type=kind,
                    door=_offset(v.get("door")),
                    interior_url=url(v.get("interior")), floor_url=url(v.get("floor")), room=v["id"])


def _new_building(w: dict, kind: str, base: list[Location], name: str | None, door_xy,
                  art: Location | None = None) -> dict:
    """A new building of this kind whose door is at door_xy, drawn like one of the town's."""
    art = art or _art(kind, base, w)
    dx, dy = townmap.door_point(art)
    off = (dx - art.x, dy - art.y)
    lid = _next_id(w, "g")
    label = LABELS.get(kind, kind.replace("_", " "))
    return dict(id=lid, name=name or ("New House" if kind == "house" else f"New {label.title()}"),
                description=f"A new {label} at the edge of town." if kind != "house" else "A new house at the edge of town.",
                image_url=art.image_url, x=int(door_xy[0] - off[0]), y=int(door_xy[1] - off[1]),
                width=art.width, height=art.height, type=kind, visible=True, district="",
                door={"x": int(door_xy[0]), "y": int(door_xy[1])}, interior_url=art.interior_url,
                floor_url=art.floor_url, room=art.room or art.id,
                tint=HOUSE_TINTS[w["seq"] % len(HOUSE_TINTS)] if kind == "house" and not art.id.startswith(kind + "_v") else 0)


# how a new road looks: the player's words pick one of each (god.py / the model), these are the numbers
ROAD_LENGTHS = {"short": 450, "normal": ROAD_STEP, "long": 1200}
ROAD_WIDTHS = {"narrow": (28, "path"), "normal": (44, "lane"), "wide": (64, "street")}
ROAD_SHAPES = ("gentle", "straight", "winding", "s_curve")
ROAD_SURFACES = ("cobble", "dirt", "stone", "gravel")     # cobble: like the town's own roads
HEADINGS = {"west": (-1, 0), "east": (1, 0), "north": (0, -1), "south": (0, 1)}


def _room(x, y, heading, bounds) -> float:
    x0, y0, x1, y1 = bounds
    return {"west": x - x0, "east": x1 - x, "north": y - y0, "south": y1 - y}[heading]


def _bends(shape: str, rng: random.Random) -> list[float]:
    """Sideways offsets (px) of the control points after the start, the last one is the far end."""
    if shape == "straight":
        return [0, 0]
    if shape == "winding":                                # swings left and right, like a country lane
        a, b = rng.uniform(55, 85), rng.uniform(55, 85)
        return [a, 0, -b, 0, a, 0]
    if shape == "s_curve":
        return [100, 0, -100, 0]
    out, o = [], 0.0                                      # gentle: wanders a little
    for _ in range(3):
        o = max(-90, min(90, o + rng.uniform(-70, 70)))
        out.append(o)
    return out


CELL = 20                        # px of the grid roads are planned on


class _Ground:
    """What a new road may not run into: buildings, other roads; water it
    may cross (a bridge) but not follow."""

    def __init__(self, v: View, half: float):
        s = self.s = v.settings
        self.bounds, self.half = _bounds(s), half
        self.built, self.road, self.water, self.lots, self.bank = set(), {}, set(), set(), set()
        for l in v.map_locations:
            m = half + 14
            for i in range(int((l.x - m) // CELL), int((l.x + l.width + m) // CELL) + 1):
                for j in range(int((l.y - m) // CELL), int((l.y + l.height + m) // CELL) + 1):
                    self.built.add((i, j))
        for z in s.get("lots", []):                       # plots kept free for a building
            m = half + 6
            for i in range(int((z["x"] - m) // CELL), int((z["x"] + z["width"] + m) // CELL) + 1):
                for j in range(int((z["y"] - m) // CELL), int((z["y"] + z["height"] + m) // CELL) + 1):
                    self.lots.add((i, j))
        self.paved = set()
        self.curves = {c["id"]: c for c in townmap.road_curves(s) if c["kind"] != "plaza"}
        for c in self.curves.values():
            self._line(c["points"], 0, self.paved.add)
            self._line(c["points"], half + c["width"] / 2 + 8, lambda k, rid=c["id"]: self.road.setdefault(k, rid))
        for rid, c in self.curves.items():                # not close by another road's dead end without meeting it
            for x, y in (c["points"][0], c["points"][-1]):
                if all(math.dist((x, y), p) > 40 for o, k in self.curves.items() if o != rid for p in k["points"]):
                    self._line([(x, y)], 100, lambda k, rid=rid: self.road.setdefault(k, rid))
        for c in townmap.water_curves(s):
            self._line(c["points"], c["width"] / 2 + 6, self.water.add)
            self._line(c["points"], c["width"] / 2 + half + 30, self.bank.add)

    @staticmethod
    def _line(pts, r, put):
        for x, y in pts:
            for i in range(int((x - r) // CELL), int((x + r) // CELL) + 1):
                for j in range(int((y - r) // CELL), int((y + r) // CELL) + 1):
                    put((i, j))

    def inside(self, x, y) -> bool:
        x0, y0, x1, y1 = self.bounds
        return x0 <= x <= x1 and y0 <= y <= y1

    def clear(self, curve, bridge: bool = True) -> bool:
        """A curve that starts on a road and then stays on free ground."""
        x0, y0 = curve[0]
        wet = 0
        for x, y in curve[1:]:
            k = (int(x // CELL), int(y // CELL))
            if k in self.built or k in self.lots or not self.inside(x, y):
                return False
            if k in self.road and math.dist((x, y), (x0, y0)) > 130:
                return False
            wet += k in self.water
            if wet > (5 if bridge else 0):                                   # along the creek, not over it
                return False
        return True

    def points(self):
        """Every place a road can branch off: (road id, "first" / "last" / None, (x, y))."""
        for rid, c in self.curves.items():
            pts = c["points"]
            yield rid, "first", pts[0]
            yield rid, "last", pts[-1]
            for p in pts[3:-3:3]:
                yield rid, None, p

    def width_of(self, rid) -> float:
        return self.curves[rid]["width"]


def _join(rid, end, xy) -> dict:
    return {"join": {"road": rid, "end": end} if end else {"road": rid, "at": {"x": round(xy[0]), "y": round(xy[1])}}}


def _run(ground: _Ground, start, heading: str, want: float, shape: str, rng) -> list[dict] | None:
    """The points of a road from here in this direction, if there is free ground for one."""
    x, y = start
    length_px = min(want, _room(x, y, heading, ground.bounds))
    if length_px < max(250, want * .75):
        return None
    (dx, dy), (px, py) = HEADINGS[heading], (-HEADINGS[heading][1], HEADINGS[heading][0])
    x0, y0, x1, y1 = ground.bounds
    for _ in range(4):                                    # bends that do not fit: other bends
        offs = _bends(shape, rng)
        pts = []
        for k, o in enumerate(offs, 1):
            f = length_px * k / len(offs)
            pts.append({"x": round(max(x0 + 60, min(x1 - 60, x + dx * f + px * o))),
                        "y": round(max(y0 + 60, min(y1 - 60, y + dy * f + py * o)))})
        curve = [xy for _, xy in townmap.smooth([start] + [(p["x"], p["y"]) for p in pts])]
        # a short one must lead away: not a stub lying beside the road it left
        stub = want <= 450 and min(math.dist(curve[-1], p) for c in ground.curves.values() for p in c["points"]) < 170
        if not stub and ground.clear(curve, bridge=want > 450):
            return pts
    return None


def _near(ground: _Ground, xy, within=320) -> list:
    """Places to branch off near a building, the closest first."""
    spots = sorted(ground.points(), key=lambda e: math.dist(e[2], xy))
    return [e for e in spots if math.dist(e[2], xy) <= within] or spots[:3]


def _starts(w: dict, ground: _Ground, side: str | None, heading: str, on: bool = True) -> list:
    """Where a road that way can start, the best first: the end of the newest road you grew that
    can go on that way, then whatever reaches out furthest that way."""
    s = ground.s
    dx, dy = HEADINGS[heading]
    spots = list(ground.points())
    if side:                                              # on that half of the town
        mid = s.get("width", 2400) / 2
        spots = [e for e in spots if (e[2][0] < mid) == (side == "west")] or spots
    out = sorted(spots, key=lambda e: -(e[2][0] * dx + e[2][1] * dy) - (40 if e[1] else 0))
    if on and heading in ("north", "south"):              # on: a turn off the road you just grew
        mine = [r for r in w["roads"] if side in (None, r.get("side"))
                and r.get("heading", r.get("side")) in ("west", "east", heading)]
        if mine:
            out = [e for e in spots if e[0] == mine[-1]["id"] and e[1] == "last"] + out
    return out[:160]


def _add_road(w: dict, v: View, ground: _Ground, points: list, joined: list, **looks) -> dict:
    """Write a new road down in the player's world and on the map being worked on."""
    mine = {r["id"] for r in w["roads"]}
    r = {"id": _next_id(w, "groad"), **looks, "points": points}
    for key, rid in zip(("trim", "trim_end"), joined):    # painted roads: start at their edge, not on top
        if rid and rid not in mine:
            r[key] = round(ground.width_of(rid) / 2 - 3)
    w["roads"].append(r)
    _attach(v.settings, r)
    v.added_roads.add(r["id"])
    return r


def _free_way(s: dict, rng) -> list[str]:
    """The four directions, the one the town reaches out least first: it grows round, not into a strip."""
    ways = list(HEADINGS)
    rng.shuffle(ways)
    W, H = s.get("width", 2400), s.get("height", 1500)
    pts = [p for c in _curves(s).values() for p in c] or [(0, 0)]
    out = {"west": -min(p[0] for p in pts), "east": max(p[0] for p in pts) - W,
           "north": -min(p[1] for p in pts), "south": max(p[1] for p in pts) - H}
    return sorted(ways, key=lambda h: round(max(0, out[h]) / 400))


OUT = {"west": "out to the left (west)", "east": "out to the right (east)",
       "north": "up (north)", "south": "down (south)"}


def _looks_text(length, shape, width, surface) -> str:
    looks = {"straight": "straight", "winding": "winding", "s_curve": "S-shaped", "gentle": ""}[shape]
    size = {"narrow": "narrow", "wide": "wide", "normal": ""}.get(width, "")
    long = {"short": "short", "long": "long"}.get(length, "")
    words = " ".join(x for x in (long, looks, size, "cobbled" if surface == "cobble" else surface) if x)
    return f"{'An' if words[:1] in 'aeiouS' else 'A'} {words} road"


def grow_road(w: dict, v: View, side: str | None, heading: str | None = None, length: str = "normal",
              shape: str = "gentle", width: str = "normal", surface: str = "cobble",
              start: str | None = None, to: str | None = None, spots: list | None = None, on: bool = True) -> str:
    """A new road. heading: which way it runs (west / east / north / south; none = where there are
    the fewest yet). side: which half of town it belongs to. start: a building it sets out from.
    to: a building it leads to (with start: it joins the two, round whatever stands between).
    spots: exact places to branch off (see expand)."""
    shape = shape if shape in ROAD_SHAPES else "gentle"
    surface = surface if surface in ROAD_SURFACES else "cobble"
    wpx, kind = ROAD_WIDTHS.get(width, ROAD_WIDTHS["normal"])
    ground = _Ground(v, wpx / 2)
    if to:
        return _connect(w, v, ground, start, to, dict(kind=kind, width=wpx, surface=surface, shape=shape),
                        _looks_text(length, shape, width, surface))
    rng = random.Random(f"{w['seq']}:{side}:{heading}:{shape}")
    place = v.locations.get(start) if start else None
    if heading in HEADINGS:
        ways = [heading]
    elif side in ("west", "east") and not place:
        ways = [side]
    else:
        ways = _free_way(v.settings, rng)
    half = side if side in ("west", "east") and side not in ways else None
    most = ROAD_LENGTHS.get(length, ROAD_STEP)
    reach = [320, 1400] if place else [None]              # no room right beside it: as near as there is
    if place and heading in HEADINGS:                     # another road in the way there: up to it
        ahead = _near(ground, townmap.door_point(place), 320)
        if not any(_run(ground, xy, heading, want, shape, random.Random(1)) for want in (most, most * .7) for _, _, xy in ahead) \
                and _link(w, v, heading, ahead, wpx, kind=kind, surface=surface, shape=shape):
            return f"{_looks_text(length, shape, width, surface)} grows {OUT[heading]} from {place.name}, up to the next road."
    for far, want in [(far, want) for far in reach for want in dict.fromkeys((most, most * 0.7, 450, 300)) if want <= most]:
        for way in ways:
            for rid, end, xy in (spots or (_near(ground, townmap.door_point(place), far) if place else _starts(w, ground, half, way, on))):
                pts = _run(ground, xy, way, want, shape, rng)
                if pts is None:
                    continue
                mid, xs = v.settings.get("width", 2400) / 2, [xy[0]] + [p["x"] for p in pts]
                _add_road(w, v, ground, [_join(rid, end, xy)] + pts, [rid], kind=kind, width=wpx, surface=surface,
                          shape=shape, heading=way, side="west" if sum(xs) / len(xs) < mid else "east")
                came = (f" from {'the nearest free spot to ' if math.dist(xy, townmap.door_point(place)) > 320 else ''}"
                        f"{place.name}") if place else " of town"
                return f"{_looks_text(length, shape, width, surface)} grows {OUT[way]}{came}."
    raise GodError("There is no more room for roads " + (f"beside {place.name}." if place else "that way."))


def _link(w: dict, v: View, heading: str, spots: list, wpx: int = 0, **looks) -> bool:
    """A side road straight on to the next road that way, when there is one within reach: the two
    roads and the links between them make a block."""
    looks = {"kind": ROAD_WIDTHS["normal"][1], "surface": "cobble", "shape": "gentle", **looks}
    wpx = wpx or ROAD_WIDTHS["normal"][0]
    ground, (dx, dy) = _Ground(v, wpx / 2), HEADINGS[heading]
    for rid, _, (x, y) in spots:
        wet = 0
        for step in range(30, 900, 10):
            p = (x + dx * step, y + dy * step)
            k = (int(p[0] // CELL), int(p[1] // CELL))
            wet += k in ground.water                      # a bridge, but not along the creek
            if k in ground.built or k in ground.lots or wet > 10 or not ground.inside(*p):
                break
            if step < 150:
                if step > 60 and k in ground.paved:       # there is a road that way already
                    break
                continue
            hit = min(((math.dist(p, q), o, q) for o, c in ground.curves.items() if o != rid for q in c["points"]),
                      default=(99, None, None))
            if hit[0] > 14:
                if k in ground.paved:
                    break
                continue
            q, mid = hit[2], v.settings.get("width", 2400) / 2
            bend = [{"x": round(x + (q[0] - x) * f + dy * o), "y": round(y + (q[1] - y) * f + dx * o)}
                    for f, o in ((.35, 14), (.7, -10))]
            _add_road(w, v, ground, [_join(rid, None, (x, y))] + bend + [_join(hit[1], None, q)], [rid, hit[1]],
                      width=wpx, heading=heading, **looks,
                      side="west" if x < mid else "east")
            return True
    return False


def _connect(w: dict, v: View, ground: _Ground, start: str | None, to: str, looks: dict, text: str) -> str:
    """A road from one building to another over free ground (A*): round buildings, over water
    only where it must, along other roads as little as it can."""
    goal = v.locations.get(to)
    here = v.locations.get(start) if start else None
    if goal is None or (start and here is None):
        raise GodError("That place is not standing in this town.")
    if start == to:
        raise GodError("A road needs two different places.")
    b = _near(ground, townmap.door_point(goal))[0]
    if here is None:                                      # "a road to the farm": from the square
        here = next((l for l in v.map_locations if l.type == "plaza" and l.id != to), None)
        if here is None:
            raise GodError("From where should the road go?")
    a = _near(ground, townmap.door_point(here))[0]
    cell = lambda p: (int(p[0] // CELL), int(p[1] // CELL))   # noqa: E731
    src, dst = cell(a[2]), cell(b[2])
    x0, y0, x1, y1 = ground.bounds
    lo, hi = cell((max(x0, min(a[2][0], b[2][0]) - 700), max(y0, min(a[2][1], b[2][1]) - 700))), \
        cell((min(x1, max(a[2][0], b[2][0]) + 700), min(y1, max(a[2][1], b[2][1]) + 700)))
    dist, prev, heap = {src: 0.0}, {}, [(0.0, src)]
    while heap:
        _, c = heapq.heappop(heap)
        if c == dst:
            break
        for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            n = (c[0] + i, c[1] + j)
            if not (lo[0] <= n[0] <= hi[0] and lo[1] <= n[1] <= hi[1]):
                continue
            close = max(abs(n[0] - dst[0]), abs(n[1] - dst[1])) <= 2 or max(abs(n[0] - src[0]), abs(n[1] - src[1])) <= 2
            if n in ground.built and n not in ground.paved and not close:
                continue
            cost = math.hypot(i, j) * (1 + (1.6 if n in ground.road and not close else 0) + (4 if n in ground.water else 0)
                                        + (2 if n in ground.lots or n in ground.bank else 0))
            d = dist[c] + cost
            if d < dist.get(n, math.inf):
                dist[n], prev[n] = d, c
                heapq.heappush(heap, (d + math.dist(n, dst), n))
    nav = townmap.build_nav(v.settings, v.map_locations)
    known = townmap.shortest_path(nav, nav["doors"][here.id], nav["doors"][goal.id])
    if dst not in prev and known:
        raise GodError(f"A road already joins {here.name} and {goal.name}, and there is no room for another.")
    if dst not in prev:
        raise GodError(f"There is no way through for a road from {here.name} to {goal.name}.")
    cells = [dst]
    while cells[-1] != src:
        cells.append(prev[cells[-1]])
    cells.reverse()
    length = lambda pts: sum(math.dist(p, q) for p, q in zip(pts, pts[1:]))    # noqa: E731
    if sum(c in ground.road for c in cells) > 0.6 * len(cells) or (
            known and length(cells) * CELL > .85 * length([nav["nodes"][n] for n in known])):
        raise GodError(f"A road already joins {here.name} and {goal.name}, and there is no shorter way through.")
    line = [a[2]] + [((i + .5) * CELL, (j + .5) * CELL) for i, j in cells[1:-1]] + [b[2]]
    for slack in (34, 20, 10, 4):                         # as few bends as the ground allows
        pts = _simplify(line, slack)
        curve = [xy for _, xy in townmap.smooth(pts)]
        if not any(cell(p) in ground.built and min(math.dist(p, a[2]), math.dist(p, b[2])) > 60 for p in curve):
            break
    mid = v.settings.get("width", 2400) / 2
    dx, dy = b[2][0] - a[2][0], b[2][1] - a[2][1]
    heading = ("east" if dx > 0 else "west") if abs(dx) > abs(dy) else ("south" if dy > 0 else "north")
    _add_road(w, v, ground, [_join(*a)] + [{"x": round(x), "y": round(y)} for x, y in pts[1:-1]] + [_join(*b)],
              [a[0], b[0]], **looks, heading=heading, side="west" if (a[2][0] + b[2][0]) / 2 < mid else "east")
    return f"{text} now joins {here.name} and {goal.name}."


def _simplify(line: list, slack: float) -> list:
    """Fewer points for the same line, none further off than slack px (Douglas-Peucker)."""
    if len(line) < 3:
        return line
    far, k = max((townmap._project(p, line[0], line[-1])[1], i) for i, p in enumerate(line[1:-1], 1))
    if far <= slack:
        return [line[0], line[-1]]
    return _simplify(line[:k + 1], slack)[:-1] + _simplify(line[k:], slack)


# ---------------------------------------------------------------- streets and crossroads
# The land around the old town is laid out in blocks: crossroads about BLOCK apart (each a little
# off, so it does not look ruled), with a street from every one towards its four neighbours. A
# street ends half way; when the neighbour is laid out later, its street joins that end. So the
# town can go on block by block, in every direction, for as long as the player likes.
BLOCK = (800, 700)


def _corner(s: dict, i: int, j: int) -> tuple[float, float]:
    r = random.Random(f"corner:{i}:{j}")
    return (s.get("width", 2400) / 2 + BLOCK[0] * i + r.randint(-45, 45),
            s.get("height", 1500) / 2 + BLOCK[1] * j + r.randint(-40, 40))


def _street(ground: _Ground, rects: list, c, end) -> tuple[dict, str | None] | None:
    """One street from a crossroads: to `end`, or to the first road in its way, which it joins.
    Returns (its last point, the road it joins or None); None = something stands in the way."""
    n, wet = max(1, int(math.dist(c, end) // 10)), 0
    for k in range(1, n + 1):
        x, y = c[0] + (end[0] - c[0]) * k / n, c[1] + (end[1] - c[1]) * k / n
        cell, m = (int(x // CELL), int(y // CELL)), ground.half + 8
        if cell in ground.lots or any(rx - m < x < rx + rw + m and ry - m < y < ry + rh + m for rx, ry, rw, rh in rects):
            return None
        rid = ground.road.get(cell)
        if rid:
            pts = ground.curves[rid]["points"]
            q = min(range(len(pts)), key=lambda a: math.dist(pts[a], (x, y)))
            return _join(rid, "first" if q == 0 else "last" if q == len(pts) - 1 else None, pts[q]), rid
        wet += cell in ground.water
        if wet > 12:                                      # along the creek, not over it
            return None
    if cell in ground.water:
        return None
    return {"x": round(end[0]), "y": round(end[1])}, None


def _across(ground: _Ground, x: float, y: float, near: float = 190) -> tuple | None:
    """The road passing within `near` of a spot: (its id, the point of it closest by, the two headings
    that lead away from it), for a crossroads on that road instead of a street right beside it.
    None = no road that close; the headings are empty where it ends or there is a junction."""
    d, rid, q = min(((math.dist(p, (x, y)), rid, q) for rid, c in ground.curves.items() for q, p in enumerate(c["points"])),
                    default=(near, None, 0))
    if d >= near:
        return None
    pts = ground.curves[rid]["points"]
    if min(math.dist(pts[q], pts[0]), math.dist(pts[q], pts[-1])) < 150:
        return rid, pts[q], ()
    (ax, ay), (bx, by) = pts[max(0, q - 3)], pts[min(len(pts) - 1, q + 3)]
    return rid, pts[q], ("north", "south") if abs(bx - ax) >= abs(by - ay) else ("west", "east")


def _junction(ground: _Ground, x: float, y: float, near: float = 190) -> bool:
    """Do two roads meet within `near` of a spot already?"""
    by = [[p for p in c["points"] if math.dist(p, (x, y)) < near] for c in ground.curves.values()]
    by = [ps for ps in by if ps]
    return any(math.dist(p, q) < 45 for k, ps in enumerate(by) for qs in by[k + 1:] for p in ps for q in qs)


def _dead_end(ground: _Ground, x: float, y: float, near: float = 230) -> tuple | None:
    """A road that stops near a spot, meeting nothing: (its id, which end, where, the heading back along it)."""
    best = None
    for rid, c in ground.curves.items():
        pts = c["points"]
        for end, p, q in (("first", pts[0], pts[min(8, len(pts) - 1)]), ("last", pts[-1], pts[max(0, len(pts) - 9)])):
            d = math.dist(p, (x, y))
            if d < (best[0] if best else near) and all(
                    math.dist(p, o) > 60 for k, other in ground.curves.items() if k != rid for o in other["points"]):
                dx, dy = q[0] - p[0], q[1] - p[1]
                back = ("east" if dx > 0 else "west") if abs(dx) >= abs(dy) else ("south" if dy > 0 else "north")
                best = (d, rid, end, p, back)
    return best and best[1:]


def _crossroads(w: dict, v: View, way: str | None = None, near=None, side: str | None = None,
                quarter: int | None = None) -> tuple[int, int] | None:
    """Lay out the next crossroads, joined to the town: the free one closest to the middle (or to
    `near`, one laid out before), out that way. Returns which one, or None if none can be reached."""
    s = v.settings
    W, H = s.get("width", 2400), s.get("height", 1500)
    half = ROAD_WIDTHS["normal"][0] / 2
    ground = _Ground(v, half)
    rects = [(l.x, l.y, l.width, l.height) for l in v.map_locations]
    spots = {(round((x - W / 2) / BLOCK[0]) + a, round((y - H / 2) / BLOCK[1]) + b)
             for c in ground.curves.values() for x, y in c["points"][::6] + c["points"][-1:] for a in (-1, 0, 1) for b in (-1, 0, 1)}
    order = []
    for i, j in spots:
        x, y = _corner(s, i, j)
        ux, uy = (x - W / 2) / W, (y - H / 2) / H         # how far out, in towns
        if way and {"west": -ux, "east": ux, "north": -uy, "south": uy}[way] < .8 * max(abs(ux), abs(uy)):
            continue
        if side and (x < W / 2) != (side == "west"):
            continue
        if -120 < x < W + 120 and -120 < y < H + 120:     # the old town is full
            continue
        out = math.hypot(ux, uy) + (.5 * (abs(i - near[0]) + abs(j - near[1])) if near else 0)
        order.append((out, i, j, x, y))
    best = None
    for out, i, j, x, y in sorted(order):
        if best and out > best[0]:
            break
        if _junction(ground, x, y):
            continue
        close = _across(ground, x, y)
        if close and close[2]:                            # a road is right there: cross that one
            rid, (cx, cy), ways = close
            off, arms = ground.curves[rid]["width"] / 2 + half + 2 * CELL, {}
            for name in ways:
                a, b = HEADINGS[name]
                start = (cx + a * off, cy + b * off)
                if (int(start[0] // CELL), int(start[1] // CELL)) in ground.road:
                    break                                 # there is a junction already
                nx, ny = _corner(s, i + a, j + b)
                far = max(260, ((nx - cx) * a + (ny - cy) * b) / 2)
                for length in (900, 260) if -120 < nx < W + 120 and -120 < ny < H + 120 else (far, 260):
                    arm = _street(ground, rects, start, (cx + a * length, cy + b * length))
                    if arm and (arm[1] or length < 800):
                        arms[name] = arm
                        break
            if len(arms) == 2:
                if best is None or out < best[0]:
                    best = (out, i, j, cx, cy, arms, rid)
                continue
        stop = _dead_end(ground, x, y)
        if stop:                                          # a road ends right there: it goes on from its end
            rid, end, (cx, cy), back = stop
            arms = {}
            for name, (a, b) in HEADINGS.items():
                if name == back:
                    continue
                nx, ny = _corner(s, i + a, j + b)
                far = max(260, ((nx - cx) * a + (ny - cy) * b) / 2)
                start = (cx + a * 160, cy + b * 160)
                for length in (900, 260) if -120 < nx < W + 120 and -120 < ny < H + 120 else (far, 260):
                    arm = _street(ground, rects, start, (cx + a * length, cy + b * length))
                    if arm and (arm[1] or length < 800):
                        arms[name] = arm
                        break
            if len(arms) >= 2:
                rank = out + (3 - len(arms)) * .3
                if best is None or rank < best[0]:
                    best = (rank, i, j, cx, cy, arms, (rid, end))
                continue
        cell = (int(x // CELL), int(y // CELL))
        if cell in ground.road or cell in ground.bank or cell in ground.lots or \
                any(rx - 80 < x < rx + rw + 80 and ry - 80 < y < ry + rh + 80 for rx, ry, rw, rh in rects):
            continue
        arms = {}
        for name, (a, b) in HEADINGS.items():
            nx, ny = _corner(s, i + a, j + b)
            end = ((x + nx) / 2, (y + ny) / 2)
            if -120 < nx < W + 120 and -120 < ny < H + 120:       # towards the old town: on until it meets a road
                end = (x + a * 900, y + b * 900)
            arm = _street(ground, rects, (x, y), end)
            if arm is None or (arm[1] is None and math.dist((x, y), end) > 800):
                arm = _street(ground, rects, (x, y), (x + a * 260, y + b * 260))
            if arm:
                arms[name] = arm
        if len(arms) < 3 or not any(rid for _, rid in arms.values()):
            continue
        rank = out + (4 - len(arms)) * .3 + (.6 if close else 0)    # rather a real crossroads, and not a street right beside a road
        if best is None or rank < best[0]:
            best = (rank, i, j, x, y, arms, None)
    if best is None:
        return None
    _, i, j, x, y, arms, on = best
    here = {"x": round(x), "y": round(y)}
    looks = dict(kind=ROAD_WIDTHS["normal"][1], width=ROAD_WIDTHS["normal"][0], surface="cobble", shape="straight",
                 side="west" if x < W / 2 else "east", quarter=quarter or len(w["roads"]) + 1)
    if isinstance(on, tuple):                             # out from the end of a road
        mid = {"join": {"road": on[0], "end": on[1]}}
        for a, b in (("west", "east"), ("north", "south")):
            (pa, ra), (pb, rb) = arms.get(a, (None, None)), arms.get(b, (None, None))
            if pa or pb:
                _add_road(w, v, ground, [p for p in (pa, mid, pb) if p], [ra, rb], heading=b if pb else a, **looks)
        return i, j
    first = {"id": on} if on else None
    for a, b in (("west", "east"), ("north", "south")):
        (pa, ra), (pb, rb) = arms.get(a, (None, None)), arms.get(b, (None, None))
        if first and not (pa or pb):
            continue
        mid = {"join": {"road": first["id"], "at": here}} if first else here
        r = _add_road(w, v, ground, [p for p in (pa, mid, pb) if p], [ra, rb], heading=b if pb else a, **looks)
        first = first or r
    return i, j


MAX_CROSSINGS = 9                 # crossroads one command may lay out
COUNTS = ("a", "two", "three", "four", "five", "six", "seven", "eight", "nine")


def expand(w: dict, v: View, heading: str | None = None, count: int = 2) -> str:
    """The town grows by some crossroads (two, unless said) out that way (none given: where it reaches out least), with
    streets that join the ones there are, and land in the blocks between them to build on."""
    way = heading if heading in HEADINGS else _free_way(v.settings, random.Random(w["seq"]))[0]
    q = len(w["roads"]) + 1                               # these streets belong together, see _by_town()
    at = _crossroads(w, v, way, quarter=q)
    if at is None:                                        # nothing within reach that way: a road out first
        grow_road(w, v, None, way, "long", on=False)
        at = _crossroads(w, v, way, quarter=q)
    name = {"west": "left (west)", "east": "right (east)", "north": "north", "south": "south"}[way]
    if at is None:
        return f"The town grows to the {name}: a long new road, and free land beside it to build on."
    made = 1
    while made < min(count, MAX_CROSSINGS):               # a few: one after the other; a whole quarter: a full block of them
        at = _crossroads(w, v, way, near=at if count <= 3 else None, quarter=q)
        if at is None:
            break
        made += 1
    return (f"The town grows to the {name}: {COUNTS[made - 1]} new crossroads with streets on all "
            "sides, and free land along them to build on.")


def _by_town(w: dict, v: View) -> list[str]:
    """God mode's roads in the order people build along them: the newest first; of a quarter laid out
    in one go, the streets by the town first and then further and further out."""
    mid, curves = (v.settings.get("width", 2400) / 2, v.settings.get("height", 1500) / 2), _curves(v.settings)
    far = lambda r: min((math.dist(p, mid) for p in curves.get(r["id"]) or []), default=0)   # noqa: E731
    order = sorted(enumerate(w["roads"], 1), key=lambda k: (-(k[1].get("quarter") or k[0]), far(k[1])))
    return [r["id"] for _, r in order]


def _build_along(w, base, kind, count, name, path, half, s, curves, taken) -> list[dict]:
    """Up to `count` buildings beside one road, on either side, each with its door path to it."""
    made, dist, last = [], 0.0, None
    for i in range(1, len(path)):
        if len(made) >= count:
            break
        (ax, ay), (bx, by) = path[i - 1], path[i]
        dist += math.hypot(bx - ax, by - ay)
        down = abs(bx - ax) < abs(by - ay)               # beside a road running up and down: left and right in turn
        if dist < 90 or (last is not None and dist - last < (100 if down else 175)):
            continue
        art = _art(kind, base, w, also=made)
        dx, dy = townmap.door_point(art)
        off = (dx - art.x, dy - art.y)
        tries = []                       # (door, bends of the path from the door to the road)
        if abs(bx - ax) >= abs(by - ay):  # a road running across
            # above it, door down to the road (a sloping road: step back from it until clear)
            tries += [((bx, by - half - 24 - k * 15), None) for k in range(8)]
            # below it: the door faces away, so its path goes round the side of the building
            for k in range(6):
                top = by + half + 24 + k * 15
                door = (bx, top + art.height - (art.y + art.height - dy))
                for sx in (1, -1):
                    edge = bx + sx * (art.width / 2 + 18)
                    tries.append((door, [[door[0], door[1] + 14], [edge, door[1] + 14], [edge, by + half + 6]]))
        else:                             # a road running up and down: beside it, door at the bottom
            side_x = half + 24 + art.width / 2
            tries += [((bx + side_x, by), None), ((bx - side_x, by), None)][::-1 if len(made) % 2 else 1]
        for door, via in tries:
            rect = (door[0] - off[0], door[1] - off[1], art.width, art.height)
            if not _blocked(rect, s, curves, taken):
                d = _new_building(w, kind, base, name, door, art)
                if via:
                    d["door"]["via"] = [{"x": int(x), "y": int(y)} for x, y in via]
                w["locations"].append(d)
                taken.append(rect)
                made.append(d)
                last = dist
                break
    return made


def build(w: dict, v: View, base: list[Location], kind: str, count: int = 1, side: str | None = None,
          on_ruin: str | None = None, name: str | None = None, fresh: bool = False) -> str:
    if kind not in BUILDABLE:
        raise GodError(f"I can't build a {kind}.")
    count = max(1, min(MAX_BUILD, int(count or 1)))
    if on_ruin:
        return _build_on_ruin(w, v, base, kind, on_ruin, name, fresh)
    taken = [(l.x, l.y, l.width, l.height) for l in v.map_locations]
    made, grown = [], 0

    def along(ids):
        curves = _curves(v.settings)
        for rid in dict.fromkeys(ids):
            road = next((r for r in v.settings["roads"] if r["id"] == rid), None)
            if road is None or len(made) >= count:
                continue
            made.extend(_build_along(w, base, kind, count - len(made), name if count == 1 else None,
                                     curves.get(rid) or [], (road.get("width") or 40) / 2, v.settings, curves, taken))

    # the road asked for (the newest on that side) first; when it is full, the other new roads
    # there, then the town's own outer roads
    W, H = v.settings.get("width", 2400), v.settings.get("height", 1500)
    lies = {"north": lambda x, y: y < 0, "south": lambda x, y: y > H, "west": lambda x, y: x < W / 2, "east": lambda x, y: x > W / 2}
    middle = {k: c[len(c) // 2] for k, c in _curves(v.settings).items()}
    roads = [rid for rid in _by_town(w, v) if side not in lies or lies[side](*middle[rid])]
    if side not in ("north", "south"):
        ends = [side] if side else ["west", "east"]
        roads += [_outer_end(v.settings, sd)[0] for sd in ends]
    along(roads)
    while len(made) < count and grown < 3:                # no land left there: the town grows a new road
        grown += 1
        had = len(w["roads"])
        try:
            if not _crossroads(w, v, side or _free_way(v.settings, random.Random(w["seq"]))[0]):
                grow_road(w, v, None, side, on=False)
        except GodError:
            break
        along([r["id"] for r in w["roads"][had:]])
    if not made:
        raise GodError("There is no free land along that road. Grow a new road first.")
    label = LABELS.get(kind, kind.replace("_", " "))
    what = f"a new {label}" if len(made) == 1 else f"{len(made)} new {label}s"
    short = f" (only {len(made)} fit)" if len(made) < count else ""
    road = "a new road, made for " + ("it" if len(made) == 1 else "them") if grown else "the road"
    from .routine import MANNED
    hint = ""
    if kind in MANNED:
        need = OPENINGS[kind].lower()
        hint = f" Nobody serves there yet: it needs {'an' if need[0] in 'aeiou' else 'a'} {need}."
    return f"Builders put up {what} along {road}{short}.{hint}"


def _build_on_ruin(w, v, base, kind, ruin_id, name, fresh=False):
    if ruin_id not in v.ruins:
        raise GodError("There are no ruins there to build on.")
    ruin = next(l for l in v.map_locations if l.id == ruin_id)
    if kind == ruin.type and not fresh:                   # the same again: the old place comes back
        w["ruins"].remove(ruin_id)
        return f"{ruin.name} is rebuilt, just like before."
    art = _art(kind, base, w)
    for k in range(1, 12):                                # "换成别的房子": not the picture that was there
        if art.image_url.split("?")[0] != ruin.image_url.split("?")[0]:
            break
        art = _art(kind, base, w, skip=k)
    dx, dy = townmap.door_point(art)
    door = (ruin.x + ruin.width // 2 - (art.x + art.width // 2 - dx), ruin.y + ruin.height - (art.y + art.height - dy))
    d = _new_building(w, kind, base, name, door, art)
    w["ruins"].remove(ruin_id)
    w["removed"].append(ruin_id)
    d["was"] = ruin_id                                    # whoever lived there moves into a new house here
    w["locations"].append(d)
    return f"The ruins of {ruin.name} are cleared, and {d['name']} goes up in their place."


def collapse(w: dict, v: View, loc_id: str, player_location: str) -> str:
    loc = v.locations.get(loc_id)
    if loc is None:
        raise GodError("That building is already gone." if loc_id in v.ruins else "There is no such place.")
    if loc_id == "player_home":
        raise GodError("Not your own home: you would have nowhere to live.")
    if loc.type == "plaza":
        raise GodError("The square is open ground: there is nothing to collapse.")
    if loc_id == player_location:
        raise GodError(f"You are in {loc.name} right now. Step out first.")
    w["ruins"].append(loc_id)
    return f"With a great rumble, {loc.name} collapses. Only ruins are left."


def kill(w: dict, v: View, npc_id: str, day: int, hhmm: str) -> str:
    n = v.npcs.get(npc_id)
    if n is None:
        raise GodError("Nobody by that name lives in town." if not any(d["id"] == npc_id for d in w["dead"])
                       else "They have already died.")
    # graves in a row beside the chapel (or the square, if the chapel is gone)
    yard = v.locations.get("chapel") or v.locations.get(FALLBACK) or next(iter(v.locations.values()))
    i = len(w["dead"])
    x, y = yard.x + yard.width + 20 + (i % 6) * 26, yard.y + yard.height - 8 - (i // 6) * 30
    w["dead"].append({"id": n.id, "name": n.name, "x": x, "y": y, "day": day, "time": hhmm})
    where = "in the cemetery" if any(l.type == "cemetery" for l in v.locations.values()) else "by the chapel"
    return f"{n.name} has died. The town mourns, and {n.name} is laid to rest {where}."


def revive(w: dict, npc_id: str) -> str:
    d = next((d for d in w["dead"] if d["id"] == npc_id), None)
    if d is None:
        raise GodError("They are not dead.")
    w["dead"].remove(d)
    return f"{d['name']} comes back to life and walks home as if nothing happened."


# ---------------------------------------------------------------- the cast (data/cast.json)
CAST_FILE = Path(__file__).resolve().parents[1] / "data" / "cast.json"
_cast: list[dict] | None = None


def cast() -> list[dict]:
    """The ready-made characters (scripts/make_cast.py) whose pictures are all drawn."""
    global _cast
    if _cast is None:
        from .repository.seed import ASSET_DIR
        people = json.loads(CAST_FILE.read_text(encoding="utf-8")) if CAST_FILE.exists() else []
        _cast = [c for c in people if all((ASSET_DIR / "npcs" / f).exists()
                                          for f in (f"{c['id']}.png", f"walk/{c['id']}.png", f"rig/{c['id']}.json"))]
    return _cast


WORK_CLOTHES = re.compile(r"\b(suit|blazer|jacket|tie|uniform|scrubs|apron|tool belt|name tag|cross|waistcoat|vest|whistle)\b", re.I)
SERVES_LUNCH = {"cafe", "bakery", "tavern", "tea_house", "ice_cream"}


def pick_cast(w: dict, occupation: str | None, rng: random.Random | None = None, town: set | frozenset = frozenset(),
              name: str | None = None, gender: str | None = None) -> dict | None:
    """Who moves in: a random cast member (with the asked-for job, if any). The cast are only
    templates, a face and a character with no fixed name; but ask for one by the name they have in
    the library ("Caleb moves in") and it is them. Nobody already in this town (alive or dead) comes
    twice."""
    here = {d.get("cast") for d in w["npcs"]} | set(town)      # `town`: ids of those who always lived here
    free = [c for c in cast() if c["id"] not in here]
    if not free:
        return None
    kind = job_type(occupation) if occupation else None
    called = next((c for c in free if name and c["name"].lower() == name.strip().lower()), None)
    if called and kind in (None, job_type(called["occupation"])):
        return called
    # a face that goes with the name first, then one that goes with the job
    fits = [c for c in free if c["gender"] == gender] or free
    same = [c for c in fits if kind and job_type(c["occupation"]) == kind]
    # nobody of that job is left: at least not somebody dressed for another one (a trainer in a suit)
    plain = [c for c in fits if not WORK_CLOTHES.search(c.get("appearance", ""))] if kind else []
    return (rng or _rng(w)).choice(same or plain or fits)


def gender_of(name: str | None) -> str | None:
    """What a name says, where we know it: the names we give out and those of the cast."""
    low = (name or "").strip().lower()
    return next((g for g, ns in NAMES.items() if low in (n.lower() for n in ns)), None) or \
        next((c["gender"] for c in cast() if low and c["name"].lower() == low), None) or \
        ("man" if low in ZH_MEN else "woman" if low in ZH_WOMEN else
         "man" if low[-1:] and low[-1] in ZH_MAN else "woman" if low[-1:] and low[-1] in ZH_WOMAN else None)


def _rng(w: dict) -> random.Random:
    """The dice for one newcomer: random, but the same again if the command is replayed."""
    return random.Random(f"newcomer:{w.get('seq', 0)}:{len(w['npcs'])}")


def new_name(taken: set[str], gender: str | None, rng: random.Random) -> str:
    pool = list(NAMES.get(gender or "", ())) or [n for ns in NAMES.values() for n in ns]
    free = [n for n in pool if n.lower() not in taken]
    if not free:
        free = [n for ns in NAMES.values() for n in ns if n.lower() not in taken]
    return rng.choice(free) if free else f"Newcomer {len(taken) + 1}"


# what someone is like, from the player's words or the cast member's traits -> a temperament
TEMPER_WORDS = {
    "cheerful": ("cheer", "happy", "jolly", "merry", "warm", "friendly", "outgoing", "bubbly", "optimis", "playful",
                 "开朗", "活泼", "乐观", "热情", "外向", "爱笑"),
    "shy": ("shy", "timid", "quiet", "introvert", "nervous", "bashful", "awkward", "害羞", "内向", "腼腆", "胆小", "安静"),
    "grumpy": ("grump", "grouch", "gruff", "cranky", "blunt", "stubborn", "irritab", "sour", "temper", "bad mood", "rude", "angry",
               "暴躁", "脾气", "易怒", "古怪", "毒舌", "倔"),
    "calm": ("calm", "gentle", "patient", "wise", "serene", "thoughtful", "kind", "steady", "meticulous",
             "冷静", "温和", "温柔", "沉稳", "耐心", "稳重"),
    "dramatic": ("dramatic", "theatric", "flamboyant", "passionate", "loud", "emotional", "romantic", "flashy",
                 "夸张", "戏精", "浮夸", "激动", "热血"),
    "lazy": ("lazy", "laid-back", "laid back", "easygoing", "easy-going", "sleepy", "relaxed", "slow", "dreamy",
             "懒", "悠闲", "随性", "散漫", "慢吞吞"),
}


def temper_from(text: str) -> str | None:
    t = re.sub(r"(good|even|mild|sweet)[- ]temper", "calm", (text or "").lower())
    hits = {k: sum(t.count(w) for w in words) for k, words in TEMPER_WORDS.items()}
    best = max(hits, key=hits.get)
    return best if hits[best] else None


def _hm(minutes: int) -> str:
    minutes %= 24 * 60
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _place(v: View, rng: random.Random, *kinds: str) -> str | None:
    """A random open place of one of these kinds (first kind that the town has)."""
    for k in kinds:
        ls = sorted(l.id for l in v.locations.values() if l.type == k)
        if ls:
            return rng.choice(ls)
    return None


# where the evening is the busy time: start, end, bed, up. They eat early, and are there when the others come
LATE_SHIFT = {"tavern": (690, 1410, 1470, 510), "cinema": (750, 1350, 1410, 480), "music_hall": (780, 1320, 1400, 480),
              "bathhouse": (630, 1290, 1380, 450), "ice_cream": (600, 1230, 1350, 450), "tea_house": (570, 1200, 1350, 420),
              "cafe": (510, 1170, 1320, 390)}


def _late_routine(home: str, work: str, kind: str, job: str, rng: random.Random) -> tuple[list[dict], dict]:
    start, end, bed, up = LATE_SHIFT[kind]
    up += rng.choice((0, 10, 20))
    meal = rng.choice((900, 920, 940))
    return [
        {"time": _hm(up), "location": home, "activity": "Waking up and getting ready"},
        {"time": _hm(up + 30), "location": home, "activity": "Having breakfast at home"},
        {"time": _hm(start), "location": work, "activity": job},
        {"time": _hm(meal), "location": home, "activity": "Having an early dinner at home"},
        {"time": _hm(meal + 60), "location": work, "activity": job},
        {"time": _hm(end), "location": home, "activity": "Resting at home"},
    ], {"from": _hm(bed), "to": _hm(up)}


def daily_routine(v: View, home: str, work: str | None, job: str, temper: str,
                  rng: random.Random) -> tuple[list[dict], dict]:
    """A day of their own: when they get up and go to bed, where they eat lunch, where they spend
    the evening, all fitting their temperament and a little random."""
    wake = {"lazy": rng.choice((450, 480, 510)), "cheerful": rng.choice((360, 390)),
            "grumpy": rng.choice((360, 390, 420))}.get(temper, rng.choice((375, 390, 405, 420)))
    bed = {"lazy": rng.choice((1380, 1410)), "dramatic": rng.choice((1350, 1380, 1410)),
           "calm": rng.choice((1290, 1320)), "shy": rng.choice((1290, 1320, 1350))}.get(
        temper, rng.choice((1320, 1350)))
    start = max(wake + 90, rng.choice((480, 510, 540)))
    lunch = rng.choice((720, 750, 780))
    off = rng.choice((1020, 1050, 1080))
    near = v.locations.get(work or home)
    if near and work and near.type in LATE_SHIFT:
        return _late_routine(home, work, near.type, job, rng)
    if near and work and near.type in SERVES_LUNCH:      # who feeds the others eats when they have gone
        lunch = rng.choice((840, 855, 870))
    #                                                      lunch is round the corner, not at the other end of town
    meals = sorted((l for l in v.locations.values() if l.type in ("cafe", "tavern", "bakery") and l.id != work),
                   key=lambda l: (math.hypot(l.x - near.x, l.y - near.y) if near else 0, l.id))[:2]
    eat = rng.choice(meals).id if meals else home
    plaza = FALLBACK if FALLBACK in v.locations else home
    evening = {
        "cheerful": [(_place(v, rng, "tavern") or plaza, "Having a drink with friends"),
                     (plaza, "Chatting with neighbors")],
        "dramatic": [(_place(v, rng, "music_hall", "cinema") or plaza, "Looking for some excitement"),
                     (_place(v, rng, "tavern") or plaza, "Telling stories at the tavern")],
        "shy": [(_place(v, rng, "library") or home, "Reading in a quiet corner"),
                (_place(v, rng, "park") or home, "Taking a quiet walk")],
        "calm": [(_place(v, rng, "park") or home, "Taking an evening walk"),
                 (_place(v, rng, "library", "chapel") or home, "Reading quietly")],
        "grumpy": [(home, "Fixing things around the house"), (_place(v, rng, "tavern") or home, "Grumbling over a drink")],
        "lazy": [(_place(v, rng, "park") or home, "Lazing on the grass"), (home, "Napping on the sofa")],
    }[temper]
    out, what = rng.choice(evening)
    workplace = work or plaza
    schedule = [
        {"time": _hm(wake), "location": home, "activity": "Waking up and getting ready"},
        {"time": _hm(start), "location": workplace, "activity": job},
        {"time": _hm(lunch), "location": eat, "activity": "Having lunch"},
        {"time": _hm(lunch + 60), "location": workplace, "activity": job},
        {"time": _hm(off), "location": out, "activity": what},
        {"time": _hm(off + rng.choice((90, 120))), "location": home, "activity": "Having dinner at home"},
        {"time": _hm(off + 210), "location": home, "activity": "Resting at home"},
    ]
    return schedule, {"from": _hm(bed), "to": _hm(wake)}


def spawn(w: dict, v: View, base: list[Location], base_npcs: list[NPC], name: str | None,
          occupation: str | None, personality: str | None = None, temper: str | None = None,
          gender: str | None = None) -> str:
    """Someone moves in. The cast only lend a face and a character: the name is the player's,
    else a new one. What they are like is the player's words, else the cast member's; their
    temperament follows from that, their day from their job and temperament, and they get a home."""
    taken = {n.name.lower() for n in v.npcs.values()} | {d["name"].lower() for d in w["dead"]}
    name = (name or "").strip()
    if name.lower() in taken:
        raise GodError(f"Someone called {name} already lives here. Pick another name.")
    rng = _rng(w)
    if not occupation:                                    # no job said: a new shop that still needs somebody
        free = unstaffed(v)
        occupation = OPENINGS[free[0].type] if free else None
    who = pick_cast(w, occupation, rng, {n.id for n in base_npcs}, name,
                    gender if gender in ("man", "woman") else gender_of(name)) if base_npcs else None
    if not name:
        name = new_name(taken, who["gender"] if who else None, rng)
    occupation = (occupation or (who["occupation"] if who else "Newcomer")).strip()[:40]
    personality = (personality or "").strip()
    temper = (temper if temper in TEMPER_WORDS else None) or (temper_from(personality) or (temper_from(" ".join(who["traits"] + [who["personality"]])) if who else None)
              or rng.choice(sorted(TEMPER_WORDS)))
    lines = []
    # their work: of the places of that kind the one with the fewest hands, so a new bakery gets its baker
    from . import life
    kind = job_type(occupation)
    staff = [life.workplace(n) for n in v.npcs.values()]
    shops = [l for l in v.locations.values() if l.type == kind] if kind else []
    work = min(shops, key=lambda l: staff.count(l.id)) if shops else None
    # a home: a new house nobody lives in yet (the one closest to their work), else a new one is built for them
    homes_used = {n.home for n in v.npcs.values()}
    empty = [v.locations[d["id"]] for d in w["locations"]
             if d["type"] == "house" and d["id"] in v.locations and d["id"] not in homes_used]
    home = min(empty, key=lambda l: math.hypot(l.x - work.x, l.y - work.y) if work else 0, default=None)
    if home is None:
        try:
            lines.append(build(w, v, base, "house", 1, None))
            d = w["locations"][-1]
            home = Location(**d)
        except GodError:
            home = v.locations.get("apartment") or v.locations.get(FALLBACK)
    home_name = home.name
    for d in w["locations"]:
        if d["id"] == home.id and d["type"] == "house":
            d["name"] = home_name = f"{name}'s House"
    job = JOB_WORDS.get(kind, f"Working as a {occupation.lower()}") if work else "Exploring the town"
    schedule, sleep = daily_routine(v, home.id, work.id if work else None, job, temper, rng)
    # a look: someone who died lends theirs first, else the least used one in town
    looks = [n for n in base_npcs if any(d["id"] == n.id for d in w["dead"])] or list(base_npcs)
    used = {}
    for d in w["npcs"]:
        used[d["avatar_url"]] = used.get(d["avatar_url"], 0) + 1
    look = min(looks, key=lambda n: (used.get(n.avatar_url, 0), n.id))
    nid = _next_id(w, "n_") + "_" + re.sub(r"[^a-z0-9]", "", name.lower())[:12]
    person = dict(
        id=nid, name=name, occupation=occupation, mood=50, current_location=home.id,
        personality=(personality or f"A newcomer who just moved to town to work as a {occupation.lower()}.")[:300],
        avatar_url=look.avatar_url, walk_url=look.walk_url, home=home.id,
        traits=["new in town", "curious"], backstory=f"{name} moved to the edge of town recently.",
        likes=["meeting the neighbors"], dislikes=["being left out"], speech_style="Polite and a little shy.",
        appearance=look.appearance, schedule=schedule, sleep=sleep, temper=temper)
    if who:
        # a cast member brings their own face, character and way of speaking (the god's words on
        # what they are like, if any, still win); the AI uses these whenever they talk
        from .repository.seed import asset_url
        base = look.avatar_url.split("/npcs/")[0]
        rename = lambda t: re.sub(rf"\b{re.escape(who['name'])}\b", name, t)   # the template's name is not theirs
        person.update(
            cast=who["id"], avatar_url=asset_url(base, f"npcs/{who['id']}.png"),
            walk_url=asset_url(base, f"npcs/walk/{who['id']}.png"),
            # the age and gender lead the text: the voice is picked from them (voices.who)
            appearance=f"A {who['age']}-year-old {who['gender']}. {rename(who['appearance'])}",
            personality=(personality or rename(who["personality"]))[:300], traits=who["traits"],
            backstory=rename(who["backstory"]), likes=who["likes"],
            dislikes=who["dislikes"], speech_style=rename(who["speech_style"]))
    w["npcs"].append(person)
    where = f" and works at {work.name}" if work else ""
    lines.append(f"{name} the {occupation.lower()} moves into {home_name}{where}.")
    return " ".join(lines)


def set_plan(w: dict, v: View, npc_id: str, hhmm: str, loc_id: str, activity: str | None = None) -> str:
    """From now on `npc_id` goes to `loc_id` at `hhmm` every day (until their next schedule entry)."""
    n = v.npcs.get(npc_id)
    if n is None:
        raise GodError("Nobody by that name lives in town.")
    loc = v.locations.get(loc_id)
    if loc is None:
        raise GodError("That place is not there (or only ruins).")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", hhmm or ""):
        raise GodError("At what time? For example 7:30 or 19:00.")
    activity = " ".join(str(activity or "").split())[:60] or f"Spending time at {loc.name}"
    w["plans"] = [p for p in w["plans"] if not (p["npc"] == npc_id and p["time"] == hhmm)]
    w["plans"].append({"npc": npc_id, "time": hhmm, "location": loc_id, "activity": activity})
    return f"From now on {n.name} goes to {loc.name} at {hhmm} every day."


def move(w: dict, v: View, loc_id: str, x: int, y: int) -> None:
    """Admins' move: also only in this player's town."""
    if not any(l.id == loc_id for l in v.map_locations):
        raise GodError("There is no such place.")
    w["moved"][loc_id] = {"x": int(x), "y": int(y)}


def hide(w: dict, v: View, loc_id: str, visible: bool) -> None:
    """The show / hide button: only in this player's town."""
    if not any(l.id == loc_id for l in v.map_locations):
        raise GodError("There is no such place.")
    if visible:
        w["hidden"] = [h for h in w["hidden"] if h != loc_id]
    elif loc_id not in w["hidden"]:
        w["hidden"].append(loc_id)
