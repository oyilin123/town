"""The cast: a library of ready-made characters for people who move to town later (god mode's
"add a baker", or scripts/add_npc.py). Each one has a personality and a way of speaking, which
the town's AI uses when they talk, and, once drawn, the same three pictures as everyone else.

    python scripts/make_cast.py --text            # write data/cast.json (cheap, text only)
    python scripts/make_cast.py --art 3           # draw the first 3 without pictures (~$0.08 each)
    python scripts/make_cast.py --art mira tobias # draw these
    python scripts/make_cast.py --sheet           # contact sheet of the drawn ones

Text: Gemini (Vertex AI) fills in a roster this script fixes in advance, so the cast is spread
evenly over the town's jobs, both genders and all ages: every occupation names a job the town
has (godworld.job_type finds a workplace for it).

Pictures, per character: two, with gemini-3-pro-image (about $0.13 each; the cheaper
gemini-2.5-flash-image can be passed to draw(), but its walk sheets copied the template's person):
  1. the character in the puppet's A-pose, drawn from the appearance text (two existing
     portraits for the style, data/templates/rig_template.png for the pose), cut into parts;
  2. the portrait is free: the puppet with its arms hanging -> app/static/assets/npcs/<id>.png;
  3. the walk sheet, drawn from that portrait with the shared template -> npcs/walk/<id>.png;
  4. the puppet is cut again with the walk frame's head -> npcs/rig/<id>.png/.json.
"""
from __future__ import annotations

import json
import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from app import _load_dotenv  # noqa: E402
from app.godworld import job_type  # noqa: E402

CAST = ROOT / "data" / "cast.json"
NPCS = ROOT / "app" / "static" / "assets" / "npcs"
RAW = Path("D:/flow_assets/cast_raw")
STYLE_REFS = ["alice", "henry"]          # portraits whose style a new one copies
TEXT_MODEL = "gemini-3-flash-preview"

# one job title per kind of workplace (each is found again by godworld.job_type)
JOBS = {
    "bakery": ["Baker", "Pastry baker"], "cafe": ["Barista", "Coffee roaster"],
    "library": ["Librarian", "Library assistant"], "school": ["Teacher", "Music teacher"],
    "clinic": ["Doctor", "Nurse"], "salon": ["Hairdresser", "Barber"], "farm": ["Farmer", "Farmhand"],
    "flower": ["Florist", "Flower grower"], "post": ["Mail carrier", "Postmaster"],
    "tavern": ["Bartender", "Innkeeper"], "town_hall": ["Town clerk", "Deputy mayor"],
    "workshop": ["Carpenter", "Blacksmith"], "music_hall": ["Musician", "Singer"],
    "store": ["Shopkeeper", "Store assistant"], "gym": ["Fitness trainer", "Boxing coach"],
    "chapel": ["Pastor", "Chapel priest"], "museum": ["Museum curator", "Assistant curator"],
    "hotel": ["Hotel receptionist", "Front desk receptionist"], "cinema": ["Projectionist", "Cinema projectionist"],
}
AGES = ["young adult (19-25)", "adult (26-39)", "middle-aged (40-59)", "older (60-78)"]


def roster(n: int = 100, seed: int = 7) -> list[dict]:
    """Who the cast should be, before any names: jobs round-robin, genders alternating, ages mixed."""
    rnd = random.Random(seed)
    kinds = list(JOBS)
    out = []
    for i in range(n):
        kind = kinds[i % len(kinds)]
        out.append({"slot": i, "occupation": JOBS[kind][(i // len(kinds)) % 2],
                    "gender": "woman" if i % 2 == 0 else "man", "age": rnd.choice(AGES)})
    return out


SCHEMA = {
    "type": "object",
    "properties": {"people": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "slot": {"type": "integer"}, "name": {"type": "string"},
            "age": {"type": "integer"},
            "appearance": {"type": "string"}, "personality": {"type": "string"},
            "traits": {"type": "array", "items": {"type": "string"}},
            "backstory": {"type": "string"},
            "likes": {"type": "array", "items": {"type": "string"}},
            "dislikes": {"type": "array", "items": {"type": "string"}},
            "speech_style": {"type": "string"},
            "sample_line": {"type": "string"},
        },
        "required": ["slot", "name", "age", "appearance", "personality", "traits", "backstory",
                     "likes", "dislikes", "speech_style", "sample_line"],
    }}},
    "required": ["people"],
}

TEXT_PROMPT = """You are writing characters for Maple Creek, a cosy autumn village in a life-sim game
(pixel art, warm, family friendly). Each line below is one person to invent: their job, gender and
age group are fixed. For each, write:
- name: a first name only, easy to read, unique, and NOT one of these: {taken}
- age: a number in their age group
- appearance: one sentence for an artist drawing a full-body pixel-art sprite: hair (colour and
  style), skin tone, build, clothes and their colours, one distinctive accessory. Clothes fit the job.
  Vary skin tones, hair and colours across the people; no two should look alike.
- personality: two or three sentences, specific and a little quirky, not generic praise.
- traits: three single words.
- backstory: two sentences, tied to Maple Creek and their job.
- likes, dislikes: three short items each.
- speech_style: one sentence on HOW they talk (rhythm, word choice, catchphrase, formality),
  different from everyone else's, so you could tell them apart by their lines alone.
- sample_line: one thing they might say to a neighbour, in that style.

People:
{people}
"""


def _client():
    from google import genai
    _load_dotenv(ROOT / ".env")
    return genai.Client(vertexai=True, project=os.environ.get("GCP_PROJECT"), location="global")


def _slug(name: str) -> str:
    return "".join(c for c in name.lower() if c.isalnum())


def write_text(n: int = 100, batch: int = 20) -> list[dict]:
    from google.genai import types
    client = _client()
    seed = json.loads((ROOT / "data" / "world_seed.json").read_text(encoding="utf-8"))
    taken = {x["name"].lower() for x in seed["npcs"]} | {"player", "admin"}
    cast = json.loads(CAST.read_text(encoding="utf-8")) if CAST.exists() else []
    taken |= {c["name"].lower() for c in cast}
    spare = ROOT / "data" / "cast_spare.json"          # written but set aside: not drawn, not used
    have = {c["slot"] for c in cast} | ({c["slot"] for c in json.loads(spare.read_text(encoding="utf-8"))}
                                        if spare.exists() else set())
    slots = [p for p in roster(n) if p["slot"] not in have]     # a second run fills the gaps
    for start in range(0, len(slots), batch):
        part = slots[start:start + batch]
        people = "\n".join(f"{p['slot']}: {p['occupation']}, {p['gender']}, {p['age']}" for p in part)
        for _ in range(3):
            r = client.models.generate_content(
                model=TEXT_MODEL,
                contents=TEXT_PROMPT.format(taken=", ".join(sorted(taken)), people=people),
                config=types.GenerateContentConfig(response_mime_type="application/json",
                                                   response_json_schema=SCHEMA, max_output_tokens=30000,
                                                   thinking_config=types.ThinkingConfig(thinking_level="low")))
            got = {p["slot"]: p for p in json.loads(r.text)["people"]}
            if all(p["slot"] in got for p in part):
                break
        for p in part:
            g = got.get(p["slot"])
            if not g or g["name"].lower() in taken or not _slug(g["name"]):
                print("skipped slot", p["slot"])
                continue
            taken.add(g["name"].lower())
            cast.append({"slot": p["slot"], "id": _slug(g["name"]), "name": g["name"].strip(), "gender": p["gender"],
                         "age": int(g["age"]), "occupation": p["occupation"],
                         "appearance": g["appearance"], "personality": g["personality"],
                         "traits": g["traits"][:3], "backstory": g["backstory"],
                         "likes": g["likes"][:3], "dislikes": g["dislikes"][:3],
                         "speech_style": g["speech_style"], "sample_line": g["sample_line"]})
        print(f"{len(cast)} characters so far")
    cast.sort(key=lambda c: c["slot"])
    assert all(job_type(c["occupation"]) for c in cast)
    CAST.write_text(json.dumps(cast, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return cast


RIG_PROMPT = (
    "Pictures 1 and 2 show the art style of a pixel-art life-sim game: chibi proportions (large head), "
    "clean dark outlines, soft shading. Picture 3 is a TEMPLATE: a character standing in a puppet A-pose "
    "(arms straight and spread out, each arm about 60 degrees out from hanging straight down: halfway "
    "between hanging and level with the shoulders, NOT level, NOT hanging; the hands far from the hips "
    "with a wide empty gap between each arm and the body from the armpit to the fingertips, "
    "body, legs straight, feet a little apart, facing the viewer). Draw ONE NEW character in that style, in "
    "EXACTLY the template's pose, body size, head size, arm length and position, on the same plain flat "
    "magenta #FF00FF background with nothing else in the picture and no white outline or sticker border. "
    "Empty open hands: they hold and carry NOTHING (no staff, cane, tool, cup, book or bag in the "
    "hands, even if the description mentions one). Long hair falls behind the shoulders and never touches or covers the arms; bags and "
    "straps stay on the body, not on the arms. Fully clothed, family friendly: a shirt or top under any "
    "apron or vest. The character: {who}. They look like this: {appearance}")


def portrait(cid: str) -> None:
    """The portrait, free: the A-pose drawing at its full size, cut along the puppet's lines and
    put together with the arms hanging, then made small like the other portraits (smooth, not
    blown up from the small puppet)."""
    from PIL import Image
    from import_flow_images import SPRITE_SIZE
    import make_rigs
    info = {}
    layers, j = make_rigs.cut(make_rigs.figure(cid, info))
    for name, im in layers.items():
        make_rigs.despeckle(im, 6 if name.startswith(("arm", "hand")) else 14)
    k, ox, oy, big = info["k"], info["ox"], info["oy"], info["big"]
    # every big pixel takes the part of the small pixel it shrinks to (or one next to it)
    owner = {}
    for name, im in layers.items():
        px = im.load()
        for y in range(im.height):
            for x in range(im.width):
                if px[x, y][3]:
                    owner.setdefault((x, y), []).append(name)
    big_layers = {n: Image.new("RGBA", big.size) for n in layers}
    bp, lp = big.load(), {n: im.load() for n, im in big_layers.items()}
    for y in range(big.height):
        for x in range(big.width):
            c = bp[x, y]
            if not c[3]:
                continue
            sx, sy = ox + x * k, oy + y * k
            names = None
            for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)):
                names = owner.get((int(sx) + dx, int(sy) + dy))
                if names:
                    break
            for n in names or ():
                # the flap rule of the puppet's cut, for pixels that came in from a neighbour
                if n == "torso" and any(sy <= j[s]["armpit"] and (sx - j[s]["shoulder"][0]) * d > 2
                                        for s, d in (("l", -1), ("r", 1))):
                    continue
                lp[n][x, y] = c
    def up(v):                                   # small-puppet coordinates -> big drawing
        return [(v[0] - ox) / k, (v[1] - oy) / k]
    bj = {key: (up(v) if key in ("neck", "hip", "knee") else v) for key, v in j.items() if key not in ("l", "r")}
    for s in ("l", "r"):
        bj[s] = {key: (up(v) if isinstance(v, list) else v) for key, v in j[s].items()}
    img = make_rigs.pose(big_layers, bj, {}, resample=Image.BICUBIC)
    img = img.crop(img.getbbox())
    tw, th = SPRITE_SIZE
    f = min(tw / img.width, th / img.height)
    img = img.resize((round(img.width * f), round(img.height * f)), Image.LANCZOS)
    out = Image.new("RGBA", SPRITE_SIZE)
    out.alpha_composite(img, ((tw - img.width) // 2, th - img.height))
    out.save(NPCS / f"{cid}.png")


def has_art(cid: str) -> bool:
    return all((NPCS / p).exists() for p in (f"{cid}.png", f"walk/{cid}.png", f"rig/{cid}.json"))


def spread_ok(cid: str) -> bool:
    """The A-pose can be cut: both arms clearly away from the body (the rest turn is the angle
    the arm is held out, less a little), like the template's."""
    import make_rigs
    try:
        _, j = make_rigs.cut(make_rigs.figure(cid))
    except ValueError:
        return False
    return all(35 <= abs(j[s]["rest"]) <= 72 for s in ("l", "r"))


def draw(c: dict, model: str | None = None, walk_model: str | None = None) -> str:
    """Two pictures: the A-pose (cut into the puppet), then the walk sheet drawn from the
    portrait that the puppet gives for free."""
    from make_interiors_ai import gemini_image
    from make_sprites_ai import generate
    import make_rigs
    from make_interiors_ai import MODEL
    model = model or MODEL                 # the cheap model is a parameter away, but draws worse
    walk_model = walk_model or MODEL       # the cheap model copies the template's own person into the sheet
    cid = c["id"]
    raw = make_rigs.RAW / f"{cid}.png"
    for _ in range(3):                       # arms too close to the body cut badly: draw it again
        if raw.exists() and spread_ok(cid):
            break
        raw.unlink(missing_ok=True)
        who = f"{c['name']}, a {c['age']}-year-old {c['gender']} who works as a {c['occupation'].lower()}"
        data = gemini_image([NPCS / f"{r}.png" for r in STYLE_REFS] + [make_rigs.POSE_TEMPLATE],
                            RIG_PROMPT.format(who=who, appearance=c["appearance"]), "3:4", model=model)
        if not data:
            return f"FAIL {cid}: no A-pose picture"
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_bytes(data)
    if not spread_ok(cid):
        return f"FAIL {cid}: the arms stay too close to the body after 3 drawings"
    if not (NPCS / f"{cid}.png").exists():
        try:
            portrait(cid)
        except ValueError as e:
            return f"FAIL {cid}: the A-pose could not be cut ({e}); delete {raw} to draw it again"
    if not (NPCS / "walk" / f"{cid}.png").exists():
        line = generate(cid, model=walk_model)
        if line.startswith("FAIL"):
            return line
    try:
        make_rigs.build(cid)                     # cut again, now with the walk frame's head
    except ValueError as e:
        return f"FAIL {cid} puppet: {e}"
    return f"ok   {cid}"


def sheet(ids: list[str]) -> Path:
    from PIL import Image
    out = Image.new("RGBA", (128 * min(8, len(ids)), 192 * ((len(ids) + 7) // 8)), (205, 222, 205, 255))
    for i, cid in enumerate(ids):
        out.alpha_composite(Image.open(NPCS / f"{cid}.png").convert("RGBA"), ((i % 8) * 128, (i // 8) * 192))
    path = Path("D:/ai-town-work/cast_sheet.png")
    path.parent.mkdir(parents=True, exist_ok=True)
    out.resize((out.width * 2, out.height * 2), Image.NEAREST).save(path)
    return path


def main(args: list[str]) -> None:
    if args[:1] == ["--text"]:
        print(f"wrote {len(write_text())} characters to {CAST}")
        return
    cast = json.loads(CAST.read_text(encoding="utf-8"))
    if args[:1] == ["--sheet"]:
        print("sheet:", sheet([c["id"] for c in cast if (NPCS / f"{c['id']}.png").exists()]))
        return
    if args[:1] == ["--art"]:
        rest = args[1:]
        if len(rest) == 1 and rest[0].isdigit():
            todo = [c for c in cast if not has_art(c["id"])][:int(rest[0])]
        else:
            todo = [c for c in cast if c["id"] in rest]
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(2) as pool:              # two at a time (Vertex AI limits bursts)
            for line in pool.map(draw, todo):
                print(line, flush=True)
        return
    print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
