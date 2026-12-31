"""Build the god-mode knowledge index (app/rag.py): embed every entry once and save the vectors.

    .venv/Scripts/python scripts/build_god_index.py            # Vertex AI embeddings (GCP_PROJECT in .env)
    .venv/Scripts/python scripts/build_god_index.py --words    # no model: word overlap only

Run it again after editing app/knowledge/god_kb.json. ~80 short texts, well under one cent.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app, rag  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--words", action="store_true", help="no embeddings (word overlap only)")
    args = ap.parse_args()
    app = create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "index"})
    found = rag.entries(app.extensions["repo"].list_locations())
    index = {"model": None, "dim": None, "entries": found}
    if not args.words:
        embed = rag.vertex_embedder(app.config.get("GCP_PROJECT") or os.environ.get("GCP_PROJECT"),
                                    task="RETRIEVAL_DOCUMENT")
        vectors = []
        for i in range(0, len(found), 50):                 # a few calls, 50 texts each
            vectors += embed([rag.doc_text(e) for e in found[i:i + 50]])
        for e, v in zip(found, vectors):
            e["vector"] = [round(x, 5) for x in rag._unit(v)]
        index.update(model=rag.EMBED_MODEL, dim=rag.EMBED_DIM)
    rag.INDEX_PATH.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    kinds = {}
    for e in found:
        kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
    print(f"{len(found)} entries {kinds} -> {rag.INDEX_PATH.relative_to(ROOT)} (model: {index['model']})")


if __name__ == "__main__":
    main()
