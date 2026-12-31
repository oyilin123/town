"""The cut-out puppets (scripts/make_rigs.py): every walking character has one, and each is sane."""
import json
from pathlib import Path

import pytest
from PIL import Image

ASSETS = Path(__file__).resolve().parents[1] / "app" / "static" / "assets" / "npcs"
LAYERS = ["legs_upper", "legs_lower", "torso", "head", "arm_l_upper", "arm_l_lower", "hand_l",
          "arm_r_upper", "arm_r_lower", "hand_r"]
WALKERS = sorted(p.stem for p in (ASSETS / "walk").glob("*.png"))


def test_every_walker_has_a_puppet():
    missing = [c for c in WALKERS if not (ASSETS / "rig" / f"{c}.json").exists()]
    assert not missing, f"run scripts/make_rigs.py for {missing}"


@pytest.mark.parametrize("cid", WALKERS)
def test_puppet_is_sane(cid):
    meta = ASSETS / "rig" / f"{cid}.json"
    if not meta.exists():
        pytest.skip("no puppet yet")
    rig = json.loads(meta.read_text(encoding="utf-8"))
    W, H = rig["cell"]
    assert rig["layers"] == LAYERS
    strip = Image.open(ASSETS / "rig" / f"{cid}.png").convert("RGBA")
    assert strip.size == (W * len(LAYERS), H)
    for i, name in enumerate(LAYERS):                     # no part came out empty
        assert strip.crop((i * W, 0, (i + 1) * W, H)).getbbox(), f"{cid}: empty {name}"
    j = rig["joints"]
    assert j["top"] < j["neck"][1] < j["hip"][1] < j["knee"][1] < j["bottom"] <= H
    for s, d in (("l", -1), ("r", 1)):
        arm = j[s]
        # the arm runs outwards from the shoulder through elbow and wrist to the fingertips
        xs = [arm[k][0] for k in ("shoulder", "elbow", "wrist", "tip")]
        assert xs == sorted(xs, reverse=d < 0), f"{cid}: {s} arm points the wrong way"
        assert 30 <= d * arm["rest"] <= 75, f"{cid}: {s} arm rest turn {arm['rest']}"
    assert abs(rig["offset_x"]) < 30
