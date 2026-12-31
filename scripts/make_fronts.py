"""What stands up in an open-air place (trees, lamps, posts, strings of flags), cut out of its picture.

The place is one picture; whoever walks by behind a tree must go behind its crown, and under a string of flags, not
over it. Each thing below is cut out by the place's hi-res mask (D:/flow_assets/interiors_raw/<id>_big_mask.png,
scripts/make_open_scenes.py --mask) into interiors/front/<id>.webp, one sheet, and front/fronts.json says where each
piece goes, where its foot is and if it is a tree: village.js (drawFronts) puts it in one depth order with the people.

    .venv/Scripts/python scripts/make_fronts.py [id ...]

Numbers are pixels of the middle of the picture (240, 179 in from its corner, 2400 x 1792).
  trees: middle x, top, half as wide as the crown, bottom of the crown, foot of the trunk
  posts: middle x, top, half width, foot       (lamps and posts: only the foot is in anybody's way)
  fixed: the same, in the way from top to foot (stone lanterns, gate pillars)
  strings: left, top, right, bottom, foot      (flags and lights between posts: you walk under them)
  boxes: the same, in the way as the mask says (a scarecrow, a basketball hoop)
scripts/make_open_scenes.py --walk opens the floor behind posts and under strings (opened).
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
RAW, OUT = Path("D:/flow_assets/interiors_raw"), ROOT / "app/static/assets/interiors"
DX, DY, W, H = 240, 179, 2400, 1792

THINGS = {
    "festival_ground": {
        "trees": [(586, 60, 72, 180, 250), (691, 5, 68, 130, 200), (1245, 0, 70, 120, 180), (1340, 93, 73, 220, 285), (1545, 0, 75, 120, 175),
                  (1682, 40, 70, 165, 235), (1788, 140, 75, 265, 340), (258, 800, 76, 935, 1003), (741, 930, 70, 1045, 1060), (735, 1015, 74, 1145, 1200),
                  (843, 970, 58, 1085, 1138), (1083, 918, 74, 1060, 1100), (1210, 975, 70, 1110, 1167), (1132, 1045, 64, 1165, 1222), (110, 717, 84, 870, 930),
                  (110, 915, 70, 1030, 1090), (100, 1085, 70, 1210, 1270), (1815, 715, 85, 865, 930), (1812, 925, 72, 1050, 1110), (1830, 1080, 78, 1210, 1270)],
        "posts": [(391, 475, 14, 662), (675, 358, 14, 550), (1244, 358, 14, 550), (675, 747, 14, 933), (1244, 747, 14, 933), (357, 797, 14, 980),
                  (542, 797, 14, 980), (583, 253, 8, 365), (726, 218, 8, 322), (1192, 218, 8, 322), (1333, 252, 8, 362), (1407, 487, 8, 645),
                  (1740, 543, 8, 700), (852, 790, 8, 930), (1067, 790, 8, 925), (1362, 860, 8, 998), (1594, 860, 8, 998), (1311, 1113, 8, 1250),
                  (1640, 1113, 8, 1250), (881, 1211, 8, 1347), (1039, 1211, 8, 1347)],
        "strings": [(591, 225, 718, 290, 340), (1200, 225, 1325, 290, 340), (405, 500, 500, 545, 600), (500, 470, 570, 522, 600), (570, 430, 625, 490, 600), (625, 398, 661, 455, 600), (1258, 395, 1399, 510, 600), (1415, 492, 1450, 530, 670), (1450, 512, 1732, 580, 670),
                  (371, 830, 528, 885, 980), (556, 785, 661, 870, 955), (689, 785, 844, 840, 931), (860, 785, 1059, 845, 930), (1075, 785, 1230, 840, 931),
                  (1258, 795, 1354, 885, 965), (1370, 865, 1586, 915, 998), (1319, 1118, 1375, 1168, 1250), (1557, 1118, 1632, 1168, 1250),
                  (889, 1215, 1031, 1262, 1347)]},
    "park": {
        "trees": [(855, 240, 62, 350, 385), (1072, 235, 58, 350, 385), (1083, 50, 57, 140, 150), (1216, 20, 62, 130, 178), (1325, 28, 58, 135, 180),
                  (1437, 10, 52, 110, 155), (1526, 28, 54, 130, 178), (1680, -30, 90, 110, 190), (1780, 50, 65, 165, 185), (493, 507, 62, 640, 660),
                  (422, 588, 62, 700, 757), (540, 592, 64, 700, 760), (1415, 538, 54, 660, 690), (1358, 593, 65, 710, 765), (1488, 578, 64, 690, 745),
                  (232, 665, 66, 780, 835), (105, 715, 85, 870, 930), (1375, 803, 72, 940, 995), (1490, 765, 70, 885, 945), (1622, 783, 66, 905, 965),
                  (1270, 870, 74, 1000, 1068), (1160, 950, 74, 1090, 1145), (1797, 350, 66, 465, 520), (1700, 405, 64, 520, 575), (1815, 720, 85, 865, 920),
                  (1813, 925, 75, 1050, 1110), (245, 425, 62, 535, 580)],
        "posts": [(911, 88, 14, 188), (1010, 88, 14, 188), (911, 396, 14, 492), (1009, 396, 14, 492), (289, 478, 14, 570), (1631, 478, 14, 570),
                  (910, 980, 14, 1070), (1011, 980, 14, 1070), (909, 1232, 14, 1325), (1011, 1232, 14, 1325)],
        "boxes": [(1160, 218, 1242, 345, 345), (1628, 218, 1712, 345, 345)]},
    "farm": {
        "trees": [(721, 15, 66, 140, 193), (1210, -5, 67, 110, 165), (130, 448, 68, 580, 635), (227, 490, 72, 620, 678), (485, 515, 68, 640, 700),
                  (579, 582, 70, 710, 768), (420, 617, 72, 745, 804), (1373, 552, 70, 690, 710), (1458, 615, 66, 750, 803), (1363, 675, 70, 800, 857),
                  (1668, 535, 148, 770, 830), (1345, 92, 68, 212, 270), (1525, 92, 68, 212, 270), (1707, 92, 68, 212, 270), (1345, 307, 68, 430, 487),
                  (1525, 307, 68, 430, 487), (1707, 307, 68, 430, 487), (110, 715, 86, 870, 930), (1815, 10, 65, 130, 185)],
        "posts": [(699, 385, 14, 500), (1220, 385, 14, 500), (881, 903, 15, 1032), (1038, 903, 15, 1032), (881, 1190, 15, 1322), (1038, 1190, 15, 1322)],
        "boxes": [(385, 232, 421, 318, 318), (370, 258, 385, 284, 318), (421, 258, 437, 284, 318)]},
    "pool": {
        "trees": [(250, 0, 74, 125, 188), (358, 0, 62, 110, 172), (590, 5, 74, 140, 205), (858, 5, 74, 145, 208), (1055, 0, 74, 140, 208),
                  (759, 70, 74, 200, 275), (1153, 75, 76, 210, 270), (1250, 22, 64, 145, 208), (1652, -20, 112, 120, 205), (150, 355, 80, 490, 550),
                  (180, 575, 82, 720, 785), (1770, 345, 77, 475, 545), (1740, 575, 84, 725, 790), (1815, 718, 85, 865, 925), (722, 925, 74, 1055, 1112),
                  (1185, 920, 106, 1080, 1145), (817, 1157, 84, 1310, 1382), (1113, 1157, 86, 1310, 1385)],
        "fixed": [(358, 395, 15, 525)],
        "posts": [(628, 277, 14, 408), (1563, 368, 15, 500), (358, 875, 14, 997), (1562, 875, 14, 980), (882, 1200, 14, 1335), (1038, 1200, 14, 1335)],
        "boxes": []},
    "square": {
        "trees": [(250, 0, 74, 125, 188), (357, 0, 62, 115, 172), (478, 10, 76, 145, 200), (602, 28, 60, 140, 200), (706, 0, 57, 95, 142),
                  (836, 0, 76, 110, 160), (1130, 0, 77, 130, 185), (1357, 10, 72, 145, 198), (1655, -30, 117, 120, 205), (180, 320, 77, 455, 515),
                  (1744, 308, 74, 440, 502), (280, 1010, 86, 1165, 1240), (1642, 1012, 86, 1165, 1240)],
        "posts": [(879, 157, 13, 247), (1041, 157, 13, 247), (291, 567, 14, 657), (1629, 567, 14, 657), (291, 690, 14, 787), (1629, 690, 14, 787),
                  (881, 1100, 14, 1200), (1037, 1100, 14, 1200)],
        "fixed": [(881, 1201, 14, 1322), (1037, 1201, 14, 1322)],
        "boxes": []},
    "cemetery": {
        "trees": [(250, 0, 74, 125, 185), (357, 0, 62, 110, 178), (462, -30, 62, 85, 118), (565, 0, 72, 105, 175), (645, 55, 74, 180, 250),
                  (750, 68, 76, 200, 265), (1180, 55, 78, 190, 262), (1318, 62, 64, 185, 250), (1652, -20, 117, 120, 205), (1815, 160, 80, 305, 372),
                  (113, 165, 80, 310, 372), (108, 390, 74, 530, 595), (215, 490, 88, 650, 718), (278, 592, 47, 675, 719), (1690, 485, 118, 665, 738),
                  (1812, 390, 74, 530, 597), (828, 682, 86, 840, 908), (1070, 682, 86, 840, 908), (470, 712, 110, 890, 922), (280, 1010, 86, 1165, 1240),
                  (1642, 1012, 88, 1165, 1242)],
        "fixed": [(611, 270, 21, 368), (810, 270, 21, 368), (1109, 270, 21, 368), (1308, 270, 21, 368), (551, 642, 21, 738), (1368, 642, 21, 738),
                  (281, 752, 21, 846), (1640, 752, 21, 846), (865, 1033, 21, 1128), (1055, 1033, 21, 1128), (880, 1252, 26, 1368), (1042, 1252, 26, 1368)],
        "boxes": []},
}


def shape(kind, t):
    """Where the thing is, a little generous (the mask does the exact edge), and its foot."""
    m = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(m)
    if kind == "trees":
        x, top, half, low, foot = t
        d.rounded_rectangle([x - half - 1 + DX, top - 6 + DY, x + half + 1 + DX, low + 8 + DY], radius=round(half * .75), fill=255)
        trunk = 45 if half > 100 else 24
        d.rectangle([x - trunk + DX, low - 20 + DY, x + trunk + DX, foot + 5 + DY], fill=255)
    elif kind in ("posts", "fixed"):
        x, top, half, foot = t
        d.rectangle([x - half + DX, top - 6 + DY, x + half + DX, foot + 4 + DY], fill=255)
    else:
        x1, y1, x2, y2, foot = t
        d.rectangle([x1 + DX, y1 + DY, x2 + DX, y2 + DY], fill=255)
    return m, foot + DY, (t[0] + DX, (t[1] + t[3]) // 2 + DY)


def opened(pid):
    """Boxes (0..1) of the picture that are floor though something hangs or stands over them."""
    t = THINGS.get(pid, {})
    boxes = [(x - half - 8, top - 8, x + half + 8, foot - 24) for x, top, half, foot in t.get("posts", [])] + \
            [(x1 - 8, y1 - 8, x2 + 8, y2 + 8) for x1, y1, x2, y2, _ in t.get("strings", [])]
    return [((x1 + DX) / W, (y1 + DY) / H, (x2 + DX) / W, (y2 + DY) / H) for x1, y1, x2, y2 in boxes]


def cut(pid):
    im = Image.open(OUT / f"{pid}.jpg").convert("RGB")
    solid = Image.open(RAW / f"{pid}_big_mask.png").convert("L").resize((W, H), Image.LANCZOS)
    solid = solid.point(lambda v: 255 - v if 40 < v < 215 else 255 if v <= 40 else 0)
    things = [(*shape(k, t), k) for k, ts in THINGS[pid].items() for t in ts]
    things.sort(key=lambda t: -t[1])                     # the front ones first: what they cover is theirs
    taken, pieces = Image.new("L", (W, H), 0), []
    for m, foot, middle, kind in things:
        a = ImageChops.multiply(ImageChops.subtract(m, taken), solid)
        if kind == "trees":                              # the tree alone: in one piece with the middle of its crown
            whole = a.point(lambda v: 255 if v > 127 else 0)
            ImageDraw.floodfill(whole, middle, 128)
            if whole.getpixel(middle) == 128:
                a = ImageChops.multiply(a, whole.point(lambda v: 255 if v == 128 else 0).filter(ImageFilter.MaxFilter(3)))
        box = a.getbbox()
        if not box:
            print("  nothing at", pid, kind, foot)
            continue
        if kind == "trees":                              # (a string of flags has gaps: what hangs behind shows)
            taken = ImageChops.lighter(taken, ImageChops.multiply(m, solid))
        piece = im.crop(box).convert("RGBA")
        piece.putalpha(a.crop(box).filter(ImageFilter.GaussianBlur(.5)))
        pieces.append((piece, box, foot, int(kind == "trees")))
    pieces.sort(key=lambda p: -p[0].height)
    x = y = row = 0
    at, width = [], 1600
    for p, *_ in pieces:
        if x + p.width > width:
            x, y, row = 0, y + row + 2, 0
        at.append((x, y))
        x, row = x + p.width + 2, max(row, p.height)
    sheet = Image.new("RGBA", (width, y + row), (0, 0, 0, 0))
    for (p, *_), xy in zip(pieces, at):
        sheet.paste(p, xy)
    (OUT / "front").mkdir(exist_ok=True)
    sheet.save(OUT / "front" / f"{pid}.webp", quality=88, method=6)
    return {"sheet": list(sheet.size), "of": [W, H],
            "pieces": [[*box[:2], p.width, p.height, *xy, foot, tree] for (p, box, foot, tree), xy in zip(pieces, at)]}


if __name__ == "__main__":
    f = OUT / "front" / "fronts.json"
    all_ = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    ids = sys.argv[1:] or list(THINGS)
    with ProcessPoolExecutor(6) as pool:
        all_.update(zip(ids, pool.map(cut, ids)))
    for pid in ids:
        print(pid, len(all_[pid]["pieces"]), "pieces", (OUT / "front" / f"{pid}.webp").stat().st_size // 1024, "KB")
    f.write_text("{\n" + ",\n".join(f'  "{k}": {json.dumps(v)}' for k, v in all_.items()) + "\n}\n", encoding="utf-8")
