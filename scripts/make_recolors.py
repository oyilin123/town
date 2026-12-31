"""More new people for the library, free: someone already drawn in other colours (skin, hair, every
piece of clothing). Unlike make_variants.py nothing is cut or joined, so the outfit at the card table
is the same one they walk about in. Every picture a person needs is made.

Their characters come from data/cast_spare.json, as in make_variants.py.

    python scripts/make_recolors.py                  # make everyone in WHO
    python scripts/make_recolors.py lydia zora       # just these
    python scripts/make_recolors.py --no-library --sheet D:/ai-town-work/recolors.png
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_variants as mv  # noqa: E402
from make_variants import NPCS, H, R, W, Paint, lum, pic, rgb, shades  # noqa: E402

COLOURS = {
    "pale": "f8dcc4", "fair": "f3c49c", "tan": "d29a66", "brown": "9a6240", "dark brown": "6f4632",                 # skin
    "black": "34323a", "raven": "2c2a32", "chestnut": "6e3f28", "auburn": "a0482c", "ginger": "d0682c", "sandy": "b98c58", "blonde": "efd07a",
    "platinum": "f0e2ac", "honey": "c08a50", "silver": "c4c5cc", "grey": "96969e", "white": "f0f0f4", "lavender": "b79be0", "pink": "e070a8", "blue": "3f86d8",
    "teal": "2f9a94", "navy": "34487a", "denim": "4a6a9a", "sky blue": "7ab4dc", "steel blue": "4a7296", "green": "4c8250", "moss green": "6f8a45", "emerald": "2f7d5c", "mint": "8cc4a0",
    "red": "c03a34", "burgundy": "7e2f44", "wine red": "8f3350", "rust": "b2572e", "orange": "e07a30", "mustard": "dba62e", "yellow": "ecc044",
    "cream": "f0e6d0", "khaki": "b09a6a", "coffee": "7c5638", "purple": "7450a0", "plum": "6a3a62", "charcoal": "4c4e5a", "slate": "6a7282", "light grey": "a6a9b2",
}
# who is recoloured from. "neck": the last row of the head on the walk sheet; "long": the hair hangs
# below it; "high": the shoulders reach above that row; every piece: its shades on the walk sheet | at the card table (the first one is what the new
# colour stands for). A piece without a new colour stays as it is ("_...": never recoloured)
SOURCES = {
    "arthur": dict(neck=64, long=True, high=True, style="{hair} hair and a full {hair} beard", hair="e3e6e6 c9cccd acadaf 908e90 | d1cfcf 8e8188 e6e6e6",
                   shirt="b62922 971c1b 831719 6c1016 3b1212 | b52b24 901e1e 6e171b 3e0e11", trousers="57302a 391c1b", _belt="8b4a33 795b5b | 784839 4f2921 ac6848",
                   wears="a {shirt} plaid shirt and a tool belt"),
    "victor": dict(neck=67, long=True, style="slicked-back {hair} hair", hair="42393d 242328 | 493738 242125", jacket="c7181a b0171d 931018 720f17 371216 | bb1e1e a1181e 84131f 671b24 390b0e",
                   trousers="71453b 57281f 321b17", _shirt="e8e4e2 | e5e4e3", wears="a smart {jacket} jacket over a white shirt and {trousers} trousers"),
    "clara": dict(neck=64, style="a neat {hair} bob", hair="4c2a27 3c1d1f 2d1114 74383f | 4a2b28 391c1e 2c1317 74423a", jacket="b82232 931a33 a3183d | aa252d 8e202a 781b28 611a24",
                  trousers="82482e 723f2e 741723 4a211f", _shirt="ece4dd | f3e4d1", wears="a {jacket} blazer and {trousers} trousers"),
    "eleanor": dict(neck=60, style="{hair} hair pinned up", hair="f3e2ca e6cfb7 d0b7a1 a38371 | efddc6 f9e8d3 ceb6a3 ae8d7d", jacket="7d603a 694c2c 523521 96744b | 8e714a 715434 7c643d 60452b 4e301e",
                    trousers="8b603f 754336 61382a 44231d", _gold="e8b840 c08a20 | e0b040", wears="a {jacket} tweed suit jacket, {trousers} trousers and a monocle"),
    "felix": dict(neck=67, long=True, style="shoulder-length {hair} hair", hair="353c40 252f32 171d26 | 2c3439 1c1d24", vest="807675 665c5c | 7e7172 5d4e53",
                  trousers="46302c 311d1d", _shirt="eae0ea b6aab5 | ece1ea cdbec6 ad9ba3", wears="a {vest} waistcoat over a white shirt and {trousers} trousers"),
    "grace": dict(neck=64, long=True, style="long wavy {hair} hair", hair="fab059 e88637 cc622c 9c3b25 fdd08a | fbb45f e0884c c2622f 943b1e", shirt="f9adaf e38c8c b56366 | fbafb0 d67983 e89595 b45b63",
                  skirt="9289c0 8d84be 765b97 682435", _book="903f37 7a2f2a", wears="a {shirt} blouse and a {skirt} skirt"),
    "ivy": dict(neck=62, long=True, style="long {hair} waves with a flower in them", hair="cf602f b54924 963320 751e28 | cf642f ab4423 802820 551314", dress="894c74 783965 622051 854a70 | 945675 804566 6b3459 57254a",
                _frill="f3aaae eaa49c b86881 f8c0c8", wears="a flowery {dress} dress"),
    "jonah": dict(neck=63, style="short {hair} hair", hair="2b292e 241d1f | 2a292e", shirt="5d5758 655c5d 53464e 43373b | 5e585d 4e474c 3f393f", trousers="563a3b 402825 301917",
                  wears="a {shirt} shirt with a small cross and {trousers} trousers"),
    "leo": dict(neck=63, long=True, style="{hair} hair down to the neck", hair="7b452f 663626 50241e 3e1512 | 6c3e29 50251f 3b1613", apron="667f53 425b47 65824d 9dab9f | 586f50 373431 6e8860", _shirt="e0e5c5 e0c040 | f3e7c3 c7ba94 938c7a 5c8ca9",
                trousers="8d523c 652d2e 3d3125", wears="a {apron} work apron over a flowery shirt"),
    "martha": dict(neck=67, long=True, style="{hair} curls and round glasses", hair="eceaed d1cbd1 b1a9b4 948390 | e9e6eb bcb6c0 8e7e8a", shawl="e07031 b5491a | de7b41 bc5729 913922",
                   blouse="8da8ca 6c85a7 | 8faacf 6f87ad 4c5a7d", skirt="46668b 2d496b 1a2c4d", _glasses="904a43 541b18 | 875144 491b15", wears="a knitted {shawl} shawl over a {blouse} top and a {skirt} skirt"),
    "oliver": dict(neck=68, long=True, style="tousled {hair} hair", hair="f6c964 e9b552 c58842 a46231 | ecbb5d c78d4b a56937 7e4221", vest="925f3d 7d4e33 5f3027 | 875a3c 6a3e2e 441e1a",
                   trousers="5b372b 40211f", _shirt="f5e2c8 dab79f | f8e6d0 d4b79f", wears="a {vest} waistcoat over a cream shirt and {trousers} trousers"),
    "vera": dict(neck=67, long=True, waist=106, style="{hair} hair in a braid", hair="abaaa4 989691 7a7875 645957 | a1a19c 85807c 645c5a", dress="78527b 6e457c 5c3172 492f59 7a527a | 795279 5d376b 40274f",
                 _beads="3a9a8a d8a030 c03a30", wears="a long {dress} dress and a string of beads"),
    "sadie": dict(neck=64, long=True, style="shaggy {hair} hair", hair="3d6c8b 2d5674 1d3f5b 17263a | 457288 335871 264059 1f2638", hoodie="303034 2c2b2e 262529 1f1e24 | 3a2e28 282221 221b1e",
                  trousers="333942 2a2b31 202228", wears="a {hoodie} hoodie and {trousers} jeans"),
    "inez": dict(neck=69, style="a sleek {hair} bob", hair="eed7be dbc2a9 c4a590 a68574 | ecd3bc d3baa4 b39784 856459", robe="4c4148 4d4147 43363e 362a34 | 393335 352f33 2c272d 251d25",
                 _brooch="e0602a d25c35 | e0602a", wears="a long {robe} coat with a maple-leaf brooch"),
    "jasper": dict(neck=67, style="a short {hair} crop", hair="882567 a31b6e 723a6b 691b43 b68392 d85aa0 | df5981 bd406b 9a2d52 671e30 f08992 8e3a60", stripes="765176 613f60 4f384c | c9b7c4 f1e6ec a292a0",
                   _dark="3c313d 322d32 292228 | 36282f 2d1e26", wears="a {stripes} striped jumper and black jeans"),
    "toby": dict(neck=66, style="floppy {hair} hair", hair="703e26 52231e 9c5a3c | 703e26 52231e 9c5a3c", cardigan="f6bb3c da8f2d a45825 | f0b030 ffd050 c88420", trousers="815644 66372b",
                 _tie="3f62a8 2a3f78", _shirt="ecf3f1 | f4f6f4 c4ccd4", wears="a {cardigan} cardigan with a bow tie and {trousers} trousers"),
    "henry": dict(neck=65, style="{hair} hair and a full {hair} beard", hair="6c3d26 4c251d 865033", shirt="8f2a22 7a301f 4f2021 a83a30 5e1a1e | 8a2220 a03028 661818", apron="f2e0b4 dbaf82 e3c397 | f2e0c4 d8c0a0 b89c80",
                  wears="a {shirt} shirt and an {apron} apron"),
    "carol": dict(neck=66, style="a straight {hair} bob and glasses", hair="343434 252527 484a4c", cardigan="889871 5d6e52 84946d | 889871 5d6e52 a8b890 465440 333d2e", skirt="2b3030 1f2426", _boots="462e28 5a3828 7a4028", wears="a {cardigan} cardigan and a {skirt} skirt"),
    "eve": dict(neck=66, style="{hair} hair in a bun", hair="7a4636 5c302b 401b20 472022", coat="fffaf0 f4ecdc e8dccb dcc4b0 c8b0a0 b8a8a8 9a8890 | f8f4f0 ffffff ece2d8 d8c8bc cfc4bc a89a98 867a7c", shirt="e88a30 c86a20",
                trousers="34406a 262e50", wears="an open {coat} coat over a {shirt} top and {trousers} trousers"),
    "frank": dict(neck=64, style="thinning {hair} hair", hair="a99786 80665a 6a5048", suit="2e3043 27273a 202132 | 2a3048 1e2438 3a4260", tie="c4271c 8a1a14", _shirt="faf0d7 | f4f0e8 c8c0b8", wears="a {suit} suit with a {tie} tie"),
    "otis": dict(neck=66, style="{hair} hair", hair="e4e7eb cdcbd1 b4b1bd 937784", uniform="2c3a70 222c58 3a4a88", bag="8a4a30 6a3022", _brass="e0b040 b88020", wears="a {uniform} uniform with brass buttons and a shoulder bag"),
    "sasha": dict(neck=66, long=True, style="{hair} hair in a high ponytail", hair="412c29 361c26 4b312e", suit="26948d 14686b 134950 2b7978 | 26948d 14686b 38b0a4", _stripe="d7f4f1 9db6b9", wears="a {suit} tracksuit and a whistle"),
    "naomi": dict(neck=65, long=True, style="{hair} braids", hair="342e35 29272b 3e3c43", coat="edf6fc ffffff dce6f0 c1cada a6abbf 888897 6c6c80", dress="f3d866 e3a41c", wears="an open {coat} coat over a {dress} dress"),
}
# who: the one they are drawn from, skin (None = as it is), hair, clothes
WHO = {
    "lydia": ("grace", "pale", "lavender", dict(shirt="teal", skirt="denim")),
    "phoebe": ("grace", "fair", "platinum", dict(shirt="mint", skirt="mustard")),
    "selene": ("ivy", "tan", "raven", dict(dress="emerald")),
    "fiona": ("ivy", "pale", "chestnut", dict(dress="steel blue")),
    "leona": ("ivy", "dark brown", "black", dict(dress="rust")),
    "maya": ("clara", "fair", "raven", dict(jacket="yellow", trousers="coffee")),
    "rowena": ("clara", "tan", "honey", dict(jacket="teal", trousers="chestnut")),
    "margot": ("clara", "brown", "black", dict(jacket="purple", trousers="coffee")),
    "zora": ("sadie", "dark brown", "blue", dict(hoodie="burgundy", trousers="charcoal")),
    "tess": ("sadie", None, "silver", dict(hoodie="moss green", trousers="denim")),
    "jali": ("sadie", "brown", "pink", dict(hoodie="mustard", trousers="navy")),
    "bria": ("carol", "tan", "chestnut", dict(cardigan="red", skirt="coffee")),
    "elowen": ("carol", "fair", "auburn", dict(cardigan="mustard", skirt="charcoal")),
    "rumi": ("eve", "dark brown", "black", dict(coat="khaki", shirt="burgundy", trousers="coffee")),
    "maren": ("eve", "tan", "honey", dict(coat="moss green", shirt="cream", trousers="coffee")),
    "tamsin": ("sasha", "tan", "chestnut", dict(suit="red")),
    "mabel": ("naomi", None, None, dict(coat="denim", dress="red")),
    "odessa": ("eleanor", "fair", "lavender", dict(jacket="burgundy", trousers="moss green")),
    "ursula": ("eleanor", "pale", "white", dict(jacket="steel blue", trousers="charcoal")),
    "veda": ("vera", "fair", "lavender", dict(dress="denim")),
    "sybil": ("vera", "dark brown", "white", dict(dress="wine red")),
    "imogen": ("martha", "tan", None, dict(shawl="teal", blouse="cream", skirt="plum")),
    "enid": ("martha", "dark brown", "grey", dict(shawl="purple", blouse="khaki", skirt="charcoal")),
    "helena": ("inez", "fair", "grey", dict(robe="navy")),
    "selma": ("inez", "pale", "silver", dict(robe="purple")),
    "hugo": ("jonah", "tan", "black", dict(shirt="sky blue", trousers="denim")),
    "xavier": ("jonah", "dark brown", "grey", dict(shirt="mustard", trousers="charcoal")),
    "dante": ("felix", None, "raven", dict(vest="burgundy", trousers="charcoal")),
    "gideon": ("felix", "fair", "chestnut", dict(vest="green", trousers="navy")),
    "kael": ("victor", "brown", "auburn", dict(jacket="charcoal", trousers="burgundy")),
    "julian": ("victor", "dark brown", None, dict(jacket="burgundy", trousers="khaki")),
    "soren": ("victor", "fair", "chestnut", dict(jacket="slate", trousers="charcoal")),
    "remi": ("oliver", "tan", "platinum", dict(vest="denim", trousers="charcoal")),
    "bodhi": ("oliver", "tan", "sandy", dict(vest="moss green", trousers="khaki")),
    "niall": ("jasper", "fair", "sandy", dict(stripes="steel blue")),
    "jude": ("jasper", None, "chestnut", dict(stripes="green")),
    "kiran": ("leo", None, "raven", dict(apron="coffee", trousers="green")),
    "vaughn": ("leo", "pale", "ginger", dict(apron="denim", trousers="charcoal")),
    "silvan": ("arthur", "dark brown", None, dict(shirt="green", trousers="charcoal")),
    "otto": ("arthur", "fair", "sandy", dict(shirt="denim", trousers="coffee")),
    "barney": ("frank", "dark brown", "white", dict(suit="moss green", tie="mustard")),
    "ewan": ("frank", "pale", "silver", dict(suit="coffee", tie="denim")),
    "barlow": ("otis", "dark brown", None, dict(uniform="burgundy", bag="charcoal")),
    "harlan": ("otis", "fair", "grey", dict(uniform="steel blue", bag="burgundy")),
    "winston": ("toby", "pale", "ginger", dict(cardigan="green", trousers="coffee")),
    "keaton": ("toby", "fair", "black", dict(cardigan="sky blue", trousers="navy")),
    "brooks": ("henry", None, "grey", dict(shirt="denim")),
}
# the town's children (scripts/staff_town.py): recoloured too, and drawn smaller by the page. Not in the
# library, and without pictures for the card table: they never go to the tavern.
KIDS = {
    "finn": ("jasper", "tan", "auburn", dict(stripes="green")),
    "poppy": ("ivy", "tan", "chestnut", dict(dress="yellow")),
    "theo": ("sadie", "dark brown", "black", dict(hoodie="orange", trousers="denim")),
}
LOOKS = {**WHO, **KIDS}
LEGS = ("trousers", "skirt")
DARK = {"carol", "sadie", "felix", "victor", "jonah", "inez", "naomi"}          # nearly black hair or clothes: only true black is the outline
BAND = 6                                                    # rows below the head where both hair and clothes are found


class Dye(Paint):
    """As in make_variants, but dark red is not taken for the outline, a pixel far lighter than a piece
    does not belong to it, and shadows on skin (the first piece) are warm."""

    def __init__(self, pieces: list, black: int = 34):
        super().__init__(pieces)
        self.black = black

    def _piece(self, c) -> int:
        if max(c[:3]) < self.black or (c[1] < 30 and lum(c) < 45 and min(c[0], c[2]) > c[1] + 8 and c[2] > c[0] * .5):
            return -1
        bright = lum(c)
        return min((min(mv.far(c, s) for s in sh) + max(0, bright - 1.3 * max(map(lum, sh)) - 8) ** 2, i) for i, (sh, _) in enumerate(self.pieces))[1]

    def paint(self, c, i: int) -> tuple:
        if i < 0 or self.pieces[i][1] is None:
            return c
        sh, new = self.pieces[i]
        if i:
            k = lum(c) / lum(sh[0])
            return super().paint(c, i) if k <= 1 else (*(round(v + (255 - v) * min(.3, (k - 1) * .6)) for v in new), c[3])
        k = lum(c) / lum(sh[0])
        out = [v * k ** e for v, e in zip(new, (.8, 1.05, 1.15))] if k <= 1 else [v + (255 - v) * min(.6, (k - 1) * .6) for v in new]
        return (*(max(0, min(255, round(v))) for v in out), c[3])


def looks(who: str) -> str:
    """What they look like, in words (data/cast.json)."""
    src, tone, hair, new = LOOKS[who]
    s = SOURCES[src]
    own = {"mabel": "black", "imogen": "white", "julian": "black", "silvan": "white", "barlow": "white"}
    clothes = {"apron": "cream", **new}
    text = f"{s['style'].format(hair=hair or own[who])}, {tone or {'tess': 'pale', 'mabel': 'dark brown', 'dante': 'tan', 'jude': 'pale', 'kiran': 'tan', 'brooks': 'tan'}[who]} skin, {s['wears'].format(**clothes)}."
    text = text.replace(" a emerald", " an emerald").replace(" a orange", " an orange").replace(" an charcoal", " a charcoal").replace(" an khaki", " a khaki").replace(" an moss", " a moss").replace(" an cream", " a cream")
    return text[0].upper() + text[1:]


def pieces(src: str, table: bool) -> dict[str, list]:
    out = {}
    for k, v in SOURCES[src].items():
        if k not in ("neck", "long", "high", "waist", "style", "wears"):
            both = v.split("|")
            out[k] = shades(both[-1 if table else 0])
    return out


@lru_cache(None)
def face(src: str) -> list[tuple]:
    """The shades of their skin at the card table, the commonest first."""
    im = pic(f"cards/{src}.webp")
    cw = im.width // 6
    first = im.crop((0, 0, cw, im.height)).getbbox()[1]
    px = im.load()
    got = sorted((px[x, y][:3] for y in range(first + 55, first + 105) for x in range(int(cw * .42), int(cw * .58))
                  if px[x, y][3] > 200 and px[x, y][0] > px[x, y][1] + 12 > px[x, y][2] + 12 and lum(px[x, y]) > 70), key=lum, reverse=True)
    return [got[int(len(got) * f)] for f in (.4, .1, .7, .9)]


@lru_cache(None)
def painters(who: str, table: bool = False, body_from_table: bool = False) -> tuple:
    """For the head, for the rows where it meets the body, for the body, and which pieces are worn on the legs."""
    src, tone, hair, new = LOOKS[who]
    s, p = SOURCES[src], pieces(src, table)
    own = list(mv.skin(src))
    tones = [] if src == "eleanor" else face(src)[:2 if src == "ivy" else 4]        # (her hair is cream, hers is orange)
    skin = ([*tones, *own] if table else [own[1], own[0], *own[2:]], rgb(COLOURS[tone]) if tone else None)
    crown = (p.pop("hair"), rgb(COLOURS[hair]) if hair else None)
    if body_from_table:
        p = pieces(src, True)
        p.pop("hair")
    if table and src != "carol":                            # what they wear on their legs is under the table
        p = {k: v for k, v in p.items() if k not in LEGS}
    worn = [(sh, rgb(COLOURS[new[k]]) if k in new else None) for k, sh in p.items()]
    legs = [i + 1 for i, k in enumerate(p) if k in LEGS]
    white = [] if max(crown[0][0]) - min(crown[0][0]) < 25 else [([(255, 255, 255)], None)]           # the white of the eyes, teeth
    extra = [(p[k], None) for k in ("_glasses", "_gold", "_belt") if k in p and (table or k != "_belt")]
    black = 20 if src in DARK else 34
    if table and src == "victor":                           # the shadow of his chin is as red as his jacket
        skin = (skin[0] + [tuple(round(v * k) for v, k in zip(skin[0][0], ks)) for ks in ((.62, .5, .45), (.45, .3, .25))], skin[1])
    body = [skin, *worn] + ([crown] if s.get("long") and not table else [])
    upper = [w for w, k in zip(worn, p) if k not in LEGS or table]
    both = Dye([skin, *upper, crown, *white], black)
    return both if s.get("high") else Dye([skin, crown, *white, *extra], black), both, Dye(body, black), legs, Dye([skin, *worn], black)


def dress(im: Image.Image, who: str, neck: int, band: int = BAND, keep=None, how: tuple | None = None, legs: bool = True) -> Image.Image:
    """One picture of them: the head above `neck`, `band` rows of both, the body."""
    top, both, body, on_legs, low = how or painters(who)
    waist = SOURCES[LOOKS[who][0]].get("waist", 92) if legs else im.height       # no hair hangs below that
    out = Image.new("RGBA", im.size)
    for paint, y0, y1 in ((top, 0, neck), (both, neck, neck + band), (body, neck + band, waist), (low, waist, im.height)):
        part = im.copy()
        part.paste((0, 0, 0, 0), (0, 0, im.width, y0))
        part.paste((0, 0, 0, 0), (0, y1, im.width, im.height))
        out.alpha_composite(mv.repaint(part, paint, keep if paint is top else None, on_legs if legs and paint in (body, low) else ()))
    return out


@lru_cache(None)
def eyes(src: str) -> list[tuple]:
    """Where their eyes and mouth are on the puppet's head (the iris is not hair)."""
    import make_sad_faces as sad
    return [b for b in sad.FACES[src] if b]


def drop(src: str) -> tuple[int, int]:
    """From the walk sheet to the puppet: how far right and down."""
    info = json.loads((NPCS / "rig" / f"{src}.json").read_text(encoding="utf-8"))
    b = pic(f"walk/{src}.png").crop((0, 0, W, H)).getbbox()
    return round(-info["offset_x"]), info["joints"]["neck"][1] - round(b[1] + .47 * (b[3] - b[1]))


def keeper(src: str, dx: int, dy: int, im: Image.Image, top: Paint):
    """In the eyes only the skin round them changes."""
    boxes, px = eyes(src)[:3], im.load()
    return lambda x, y: any(x0 - 1 <= x - dx < x1 + 1 and y0 - 1 <= y - dy < y1 + 1 for x0, y0, x1, y1 in boxes) and top.piece(px[x, y]) != 0


def walk(who: str) -> Image.Image:
    src = LOOKS[who][0]
    sheet = pic(f"walk/{src}.png")
    ox, oy = drop(src)
    out = Image.new("RGBA", sheet.size)
    for r in range(4):
        for c in range(4):
            box = (c * W, r * H, c * W + W, r * H + H)
            im = sheet.crop(box)
            keep = keeper(src, -ox, -oy, im, painters(who)[0]) if r == 0 else None
            out.paste(dress(im, who, SOURCES[src]["neck"], keep=keep), box)
    return out


def rig(who: str) -> tuple[Image.Image, dict]:
    src = LOOKS[who][0]
    strip = pic(f"rig/{src}.png")
    info = json.loads((NPCS / "rig" / f"{src}.json").read_text(encoding="utf-8"))
    how = painters(who, False, src == "jasper")             # (his puppet's jumper is the one from the table)
    out = dress(strip, who, 0, 0, how=how)
    i = info["layers"].index("head")
    head = strip.crop((i * R, 0, i * R + R, R))
    out.paste(dress(head, who, SOURCES[src]["neck"] + drop(src)[1], keep=keeper(src, 0, 0, head, how[0]), how=how), (i * R, 0))
    return out, info


def shoulders(im: Image.Image) -> int:
    """The row where the shoulders begin in a picture from the card table."""
    a = im.getchannel("A").point(lambda v: 255 * (v > 60))
    boxes = [a.crop((0, y, im.width, y + 1)).getbbox() for y in range(im.height)]
    wide = [b[2] - b[0] if b else 0 for b in boxes]
    first = next(y for y, w in enumerate(wide) if w > 8)
    head = max(wide[first + 25:first + 85])
    return next((y for y in range(first + 85, first + 150) if wide[y] > head * 1.12), first + 118)


def gold(p: tuple) -> bool:
    r, g, b = (v / max(1, p[0]) for v in p[:3])
    return p[0] > 90 and .55 < g <= 1 and (b < .3 or g > .72 and b < .48 or g > .86 and b < .72)


def cards(who: str) -> Image.Image:
    src = LOOKS[who][0]
    im = pic(f"cards/{src}.webp")
    out, cw, how, long = im.copy(), im.width // 6, painters(who, True), SOURCES[src].get("long")
    for c in range(6):
        was = im.crop((c * cw, 0, c * cw + cw, im.height))
        neck, (_, y0, _, y1) = shoulders(was), was.getbbox()
        now = dress(was, who, neck, 40 if src in ("henry", "arthur") else max(22, round(y1 - (y1 - y0) * (.2 if src == "ivy" else .36)) - neck) if long else 22, how=how, legs=False)
        if c == 4:                                           # the coins they have won stay gold
            box, a, b = was.getbbox(), was.load(), now.load()
            low = box[3] - (box[3] - box[1]) * (.17 if src in ("toby", "eve", "naomi", "eleanor") else .32)
            for y in range(int(low), box[3]):
                for x in range(int(cw * .2), int(cw * .8)):
                    if gold(a[x, y]) and (src != "henry" or a[x, y][2] < .5 * a[x, y][0]) and (src != "toby" or .33 < x / cw < .67):
                        b[x, y] = a[x, y]
        out.paste(now, (c * cw, 0))
    return out


def make(who: str) -> str:
    import make_sad_faces as sad
    import make_sit_frames
    import make_sleep_faces
    import make_stand_frames
    src = LOOKS[who][0]
    sheet = walk(who)
    sheet.save(NPCS / "walk" / f"{who}.png", optimize=True)
    strip, info = rig(who)
    strip.save(NPCS / "rig" / f"{who}.png", optimize=True)
    (NPCS / "rig" / f"{who}.json").write_text(json.dumps(info), encoding="utf-8")
    mv.portrait(strip, info).save(NPCS / f"{who}.png", optimize=True)
    make_stand_frames.stand(sheet, make_stand_frames.HEM.get(src, make_stand_frames.KNEE)).save(NPCS / "stand" / f"{who}.png", optimize=True)
    make_sit_frames.save(who)
    face = strip.crop((R * sad.HEAD, 0, R * (sad.HEAD + 1), R))
    sad.sad(face, *sad.FACES[who]).save(NPCS / "sad" / f"{who}.png", optimize=True)
    make_sleep_faces.asleep(who).save(NPCS / "sleep" / f"{who}.png", optimize=True)
    if who in KIDS:
        return who
    cards(who).save(NPCS / "cards" / f"{who}.webp", quality=90, method=4)
    return who


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("who", nargs="*")
    a.add_argument("--sheet")
    a.add_argument("--kids", action="store_true", help="only the children")
    a.add_argument("--no-library", action="store_true", help="only the pictures")
    a = a.parse_args()
    ids = a.who or list(KIDS if a.kids else WHO)
    with ProcessPoolExecutor(8) as pool:
        for who in pool.map(make, ids):
            print("ok", who, flush=True)
    if not a.no_library and set(ids) - set(KIDS):
        mv.library([i for i in ids if i not in KIDS], looks)
    if a.sheet:
        mv.contact(ids, a.sheet)


if __name__ == "__main__":
    main()
