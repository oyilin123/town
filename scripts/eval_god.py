"""How well the god box understands commands: run evals/god/cases.json through app/god.py.

    python scripts/eval_god.py                         # keyword rules only (free)
    python scripts/eval_god.py --brain gemini -n 3     # Gemini, every case 3 times (costs a little)
    python scripts/eval_god.py --brain gemini -n 3 --rag   # with retrieval (app/rag.py)

Every case starts from the same town: the seed, with Carol dead and the Cafe in ruins.
Scores:
  correct      runs whose actions match what the case expects (same number, same order, the
               fields the case names have the expected values)
  consistent   cases where every run gave exactly the same actions
  fallback     runs where the model failed and the keyword rules answered
Results go to evals/god/results/<name>.json, so two runs can be compared.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import create_app, god  # noqa: E402

CASES = ROOT / "evals/god/cases.json"
RESULTS = ROOT / "evals/god/results"
DEAD, RUIN = "carol", "cafe"


def facts(app) -> god.Facts:
    r = app.extensions["repo"]
    locs, npcs = r.list_locations(), r.list_npcs()
    return god.Facts(npcs={n.id: n.name for n in npcs if n.id != DEAD},
                     dead={n.id: n.name for n in npcs if n.id == DEAD},
                     places={l.id: l.name for l in locs if l.id != RUIN},
                     ruins={l.id: l.name for l in locs if l.id == RUIN},
                     types={l.id: l.type for l in locs},
                     about=god.describe([n for n in npcs], locs) if app.extensions.get("god_rag") else {})


def matches(got: list[dict], want: list[dict]) -> bool:
    if len(got) != len(want):
        return False
    return all(all(g.get(k) == v for k, v in w.items()) for g, w in zip(got, want))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--brain", default="rule", choices=["rule", "gemini", "claude-vertex"])
    ap.add_argument("-n", "--repeats", type=int, default=1)
    ap.add_argument("--rag", action="store_true", help="add retrieved knowledge to the prompt (app/rag.py)")
    ap.add_argument("--no-knowledge", action="store_true",
                    help="with --rag: the grounded prompt and schema but nothing retrieved (to see what retrieval adds)")
    ap.add_argument("--name", help="results file name (default: brain + rag)")
    ap.add_argument("--only", help="only cases whose text contains this")
    ap.add_argument("--cases", default=str(CASES), help="the test set (default evals/god/cases.json; "
                                                        "evals/god/holdout.json was never used for tuning)")
    args = ap.parse_args()

    app = create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "eval",
                      "LLM_PROVIDER": args.brain, "GOD_RAG": args.rag})
    brain = app.extensions["brain"]
    if args.no_knowledge and app.extensions.get("god_rag"):
        app.extensions["god_rag"].search = lambda text, top=None: []
    f = facts(app)
    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))["cases"]
    if args.only:
        cases = [c for c in cases if args.only in c["text"]]

    def run(case):
        t0 = time.time()
        with app.app_context():
            plan = god.decide(case["text"], f, brain, app.extensions.get("god_rag"))
        return {"actions": plan.actions, "source": plan.source, "flag": plan.flag, "s": round(time.time() - t0, 2)}

    jobs = [(i, c) for i, c in enumerate(cases) for _ in range(args.repeats)]
    with ThreadPoolExecutor(6) as pool:
        outs = list(pool.map(lambda ic: run(ic[1]), jobs))
    per_case = {}
    for (i, c), o in zip(jobs, outs):
        per_case.setdefault(i, []).append(o)

    rows, ok_runs, same, fell = [], 0, 0, 0
    for i, c in enumerate(cases):
        runs = per_case[i]
        good = [matches(r["actions"], c["expect"]) for r in runs]
        ok_runs += sum(good)
        fell += sum(r["source"] == "fallback" for r in runs)
        stable = len({json.dumps(r["actions"], sort_keys=True) for r in runs}) == 1
        same += stable
        rows.append({"text": c["text"], "expect": c["expect"], "correct": sum(good), "runs": len(runs),
                     "consistent": stable, "got": [r["actions"] for r in runs],
                     "source": [r["source"] for r in runs], "seconds": [r["s"] for r in runs]})
    total = len(jobs)
    summary = {"brain": args.brain, "rag": args.rag, "repeats": args.repeats, "cases": len(cases),
               "correct": round(ok_runs / total, 3), "consistent": round(same / len(cases), 3),
               "fallback": fell, "avg_seconds": round(sum(o["s"] for o in outs) / total, 2)}
    RESULTS.mkdir(parents=True, exist_ok=True)
    name = args.name or f"{args.brain}{'-rag' if args.rag else ''}"
    (RESULTS / f"{name}.json").write_text(json.dumps({"summary": summary, "cases": rows}, ensure_ascii=False, indent=1),
                                          encoding="utf-8")
    for r in rows:
        if r["correct"] < r["runs"]:
            print(f"  {r['correct']}/{r['runs']}  {r['text']}\n        want {r['expect']}\n        got  {r['got'][0]}")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
