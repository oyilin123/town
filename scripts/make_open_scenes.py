"""The big open-air places (park, square, fair ground, farm, pool, cemetery), each drawn as one big picture.

You see about a tenth of one at a time (village.js ZOOM); the view keeps you in the middle. Two steps:
the place itself with everything there is to do in it, then a belt of woods and meadow painted on all round
(BELT of its width on each side), so that there is something to see past the edge. People walk only in the
place itself. After a redraw the spots in village.js (ROOM_SPOTS, FEST_PLAN, STONES) must be set again.

    python scripts/make_open_scenes.py park          # draw the place (about $0.13): look at it first
    python scripts/make_open_scenes.py --belt park   # the belt (about $0.13) and the finished picture
    python scripts/make_open_scenes.py --mask park   # where people can walk (about $0.04 to $0.13)
    python scripts/make_open_scenes.py --walk park   # only cut the floor grid again (scripts/walk_fixes.json)

Raw pictures: D:/flow_assets/interiors_raw/<id>_big*.png; the game uses interiors/<id>.jpg and <id>_walk.png.
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageFilter

from make_fronts import opened
from make_interiors_ai import FIXES, OUT, RAW, ROOT, gemini_image

STYLE = ROOT / "app/static/assets/interiors/bakery.jpg"
BELT = 0.2                       # added on each side, in widths (heights) of the place
W, H = 160, 120                  # the floor grid of the finished picture (fine enough for a thin fence)
EMPTY = (255, 0, 255)
SIZE = 2400                      # width of the finished picture

HOW = ("The reference picture shows ONLY the art style, the camera angle and the palette. Do NOT copy its layout. Draw a completely "
       "new, much BIGGER open-air place in that same cozy pixel-art style, as one wide top-down 3/4 view, seen from further away: benches, "
       "lamps and trees are small, about half as big as in the reference, so that the place feels huge. It fills the picture edge to edge. ")
END = (" Every facility is big, complete and has open ground all round it. Benches and lamp posts here and there. Autumn trees in natural loose "
       "groups of different sizes, each tree whole, standing on the grass with its trunk and shadow visible, none cut off, none in straight "
       "rows, none growing on a path or in a wall. The way in is at the middle of the bottom edge. No people, no text, no letters, no "
       "numbers, no frame, no sky.")
SCENES = {
    "park": "A town park. UPPER LEFT: a children's playground on sand: a swing set, a slide, a seesaw, a sandbox, a climbing frame. UPPER RIGHT: "
            "a basketball court with two hoops and white lines. CENTRE: a big open lawn with a wooden bandstand gazebo and picnic blankets. LOWER "
            "LEFT: a natural lake with a wooden fishing pier, two rowing boats, reeds and ducks. LOWER RIGHT: a shady corner with four stone chess "
            "tables with stools, and a small ice-cream cart. Between them wide winding gravel paths that curve softly, flower beds. The outer "
            "edge is a belt of autumn trees. No fences and no walls, except a low one round the playground. No houses, no buildings.",
    "square": "A big cobbled town square. CENTRE: a large round stone fountain with a wide empty ring of open cobbles all round it (people dance and hold "
              "markets there). UPPER LEFT: a merry-go-round with painted horses under a striped round roof. UPPER RIGHT: an open-air cafe terrace with "
              "six round tables, chairs and parasols. LOWER LEFT: three stone chess tables with stools and a notice board. LOWER RIGHT: a low round "
              "wooden bandstand stage with bunting and three rows of benches before it. Four market stalls with striped awnings and crates of apples, two "
              "left and two right of the fountain, well away from it. Round the edges grass with flower beds and trees. Four wide cobbled streets lead "
              "out at the middle of each side. No fences, no walls. No houses, no buildings.",
    "festival_ground": "A fair ground on a trampled meadow. TOP CENTRE: a wide wooden stage with speakers, two guitars and a microphone, steps in front. "
                       "UPPER LEFT: a big ferris wheel with coloured cabins. UPPER RIGHT: a merry-go-round with painted horses. CENTRE: a wide empty "
                       "trampled lawn for dancing. LEFT: a ring-toss stall with bottles and a shooting gallery stall with plush prizes. RIGHT: an archery "
                       "range with three round straw targets. LOWER LEFT: a campfire with four log seats round it. LOWER RIGHT: two long picnic tables "
                       "with benches under string lights, a food cart and hay bales. Strings of bunting and lamps on poles. No fences, no walls. No houses.",
    "farm": "A farm. TOP CENTRE: a red barn with an open yard in front. UPPER LEFT: vegetable beds in rows with wide dirt lanes between them, a scarecrow. "
            "UPPER RIGHT: an apple orchard of eight apple trees far apart, with two ladders and baskets of apples. CENTRE: a wide open dirt yard with a "
            "market stall, a well and a few benches. LOWER LEFT: a petting pen with a low wooden fence and an open gate, a hay rack, a water trough and "
            "a small duck pond. LOWER RIGHT: a pick-your-own pumpkin patch with wide gaps, and a maze of hay bales with wide lanes. A big tree with a "
            "swing hanging from it. Fences only round the petting pen.",
    "pool": "A summer pool park. CENTRE: ONE big rectangular swimming pool with clear turquoise water, lane ropes, a metal ladder at each end and a tall "
            "water slide curving into it at its right end, with a wide light wooden deck all round. UPPER LEFT: a round shallow children's pool "
            "with a mushroom fountain. UPPER RIGHT: a sand volleyball court with a net. LOWER LEFT: a steaming round hot tub in a wooden deck with "
            "stools. LOWER RIGHT: a juice bar hut with bar stools and three small tables with parasols. Sun loungers and parasols along the "
            "deck, a lifeguard chair, a small changing hut at the top, sunbathing lawns with towels. No fences, no walls.",
    "cemetery": "A quiet, gentle cemetery park, calm and not scary, no amusements. TOP CENTRE: a small stone chapel. CENTRE: a wide open lawn with ONE neat row of "
                "eight big plain grey headstones side by side with EMPTY smooth fronts, each with a little earth and flowers before it, and lots of open "
                "grass below the row for people to stand. UPPER LEFT and UPPER RIGHT: a few loose groups of old mossy headstones and stone crosses. "
                "LOWER LEFT: a still pond with water lilies, a weeping willow and a bench. LOWER RIGHT: a memorial garden with a round rose bed, a stone "
                "angel statue and benches. Gravel paths that curve softly, some stone lanterns. No fences and no walls.",
}
MASK = ("This is a top-down 3/4 view of an open-air place in a game. Make a WALKABILITY MASK of it, exactly aligned with "
        "this picture (same size, same framing): paint pure white (#FFFFFF) all open ground where a person could stand and "
        "walk (paving, paths, sand, grass, dirt, wooden deck, piers, steps, sports courts), and pure black (#000000) everything that stands "
        "in the way: every fence and wall as an unbroken line, lamp posts, poles, tree trunks and tree crowns, bushes, flower "
        "beds, vegetable beds, graves, benches, tables, stools, stalls, crates, barrels, hay bales, carts, logs, fires, fountains, statues, "
        "playground equipment, rides, buildings and water. Flat black and white only, no shading, no outlines, no text.")


def draw(pid: str) -> str:
    style = RAW / "style_park.jpg"                                   # the look: the first park
    data = gemini_image(style if style.exists() else STYLE, HOW + SCENES[pid] + END, "4:3", tries=8)
    if not data:
        return f"FAIL {pid}"
    (RAW / f"{pid}_big.png").write_bytes(data)
    return f"ok   {pid}"


def belt(pid: str) -> str:
    im = Image.open(RAW / f"{pid}_big.png").convert("RGB")
    w, h = im.size
    big = Image.new("RGB", (round(w * (1 + 2 * BELT)), round(h * (1 + 2 * BELT))), EMPTY)
    at = ((big.width - w) // 2, (big.height - h) // 2)
    big.paste(im, at)
    big.save(RAW / f"{pid}_big_frame.png")
    data = gemini_image(RAW / f"{pid}_big_frame.png",
                        "This is a top-down 3/4 view of an open-air place in a cozy pixel-art farming game, with an empty flat magenta border "
                        "around it. Paint the border in so that it becomes one bigger seamless picture. Keep the middle part EXACTLY as it is: "
                        "same place, same size, same details. Trees, paths and bushes cut off at its edge continue naturally into the new part and "
                        "are completed. The new part is only a loose autumn wood on grass: whole trees of different sizes, bushes, fallen leaves, "
                        "small clearings, and the paths going on. No buildings, no fences, no benches. Same pixel-art style, same scale, same "
                        "light. No magenta left. No people, no text, no frame, no sky.", "4:3", tries=8)
    if not data:
        return f"FAIL {pid} belt"
    (RAW / f"{pid}_big_belt.png").write_bytes(data)
    join(pid)
    return f"ok   {pid} belt"


def open_gate(im):
    """The gate of the farm's pen was drawn right across its way in: an open gap instead."""
    im = im.copy()
    for x, src, w, y1, y2 in ((889, 936, 23, 1194, 1273), (912, 938, 24, 1194, 1273), (909, 938, 27, 1273, 1311)):
        im.paste(im.crop((src, y1, src + w, y2)), (x, y1))
    im.paste((38, 20, 20), (893, 1193, 907, 1196))       # the end of the fence
    return im


def join(pid: str) -> None:
    """The place as it was drawn, the belt round it, one fading into the other, enlarged and a little sharpened."""
    size = (SIZE, round(SIZE * 3 / 4 * 0.9956))
    out = Image.open(RAW / f"{pid}_big_belt.png").convert("RGB").resize(size, Image.LANCZOS)
    k = 1 + 2 * BELT
    w, h = round(size[0] / k), round(size[1] / k)
    im = Image.open(RAW / f"{pid}_big.png").convert("RGB").resize((w, h), Image.LANCZOS)
    m = Image.new("L", (w, h), 0)
    m.paste(255, (24, 24, w - 24, h - 24))
    out.paste(im, ((size[0] - w) // 2, (size[1] - h) // 2), m.filter(ImageFilter.GaussianBlur(9)))
    if pid == "farm":
        out = open_gate(out)
    out.filter(ImageFilter.UnsharpMask(2, 70, 2)).save(OUT / f"{pid}.jpg", quality=82)


def mask(pid: str) -> str:
    data = gemini_image(OUT / f"{pid}.jpg", MASK, "4:3", tries=8)
    if not data:
        return f"FAIL {pid} mask"
    (RAW / f"{pid}_big_mask.png").write_bytes(data)
    return f"ok   {pid} mask, {walk(pid)} cells"


def walk(pid: str) -> int:
    """The floor grid: cells that are open ground nearly all over, in one piece, not out in the belt
    (but for the path you came by, "_way_out": you leave at its far end, not one step from where you came in).
    walk_fixes.json "_open": {id: [[x1, y1, x2, y2], ...]} opened by hand, "_closed" closed."""
    m = Image.open(RAW / f"{pid}_big_mask.png").convert("L").resize((W, H), Image.BOX).point(lambda v: 255 if v > 175 else 0)
    a, fixes = m.load(), json.loads(FIXES.read_text(encoding="utf-8"))
    for x1, y1, x2, y2 in opened(pid):                   # behind a lamp post, under a string of flags
        for y in range(round(y1 * H), round(y2 * H)):
            for x in range(round(x1 * W), round(x2 * W)):
                a[x, y] = 255
    for what, value in (("_open", 255), ("_closed", 0)):
        for x1, y1, x2, y2 in fixes.get(what, {}).get(pid, []):
            for y in range(round(y1 * H), round(y2 * H)):
                for x in range(round(x1 * W), round(x2 * W)):
                    a[x, y] = value
    e = BELT / (1 + 2 * BELT)
    way = set()                                          # "_way_out": the path that runs on down through the belt
    for x1, y1, x2, y2 in fixes.get("_way_out", {}).get(pid, []):
        way |= {(x, y) for y in range(round(y1 * H), round(y2 * H)) for x in range(round(x1 * W), round(x2 * W))}
    ok = lambda x, y: (x, y) in way or (e * W <= x < W - e * W and e * H <= y < H - e * H and a[x, y] == 255)   # noqa: E731
    seen, best = set(), []
    for start in ((x, y) for y in range(H) for x in range(W)):
        if start in seen or not ok(*start):
            continue
        part = [start]
        seen.add(start)
        for x, y in part:                                                                # (grows while it is walked)
            for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if n not in seen and ok(*n):
                    seen.add(n)
                    part.append(n)
        best = max(best, part, key=len)
    out = Image.new("L", (W, H), 0)
    for xy in best:
        out.putpixel(xy, 255)
    out.save(OUT / f"{pid}_walk.png")
    return len(best)


if __name__ == "__main__":
    ids = [a for a in sys.argv[1:] if not a.startswith("-")]
    do = belt if "--belt" in sys.argv else mask if "--mask" in sys.argv else (lambda p: f"{p} {walk(p)}") if "--walk" in sys.argv else draw
    with ThreadPoolExecutor(2) as pool:                  # (more at once and Vertex AI says 429)
        for line in pool.map(do, ids):
            print(line, flush=True)
