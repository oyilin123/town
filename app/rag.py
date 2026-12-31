"""Retrieval for god mode (RAG): find the few pieces of knowledge a command needs and put them
in the model's prompt, so the model picks from what the game really has instead of guessing.

The knowledge (app/knowledge/god_kb.json, written by hand, plus one entry per building type):
  * rule      how words map to fields ("S形" = shape s_curve, "镇长" = the mayor, "7pm" = 19:00)
  * building  each building type the god box can build, with its other names (EN / ZH)
  * missing   things the town does not have (airport, castle...) and the closest it does have
  * example   a command and the actions it should give (few-shot)

scripts/build_god_index.py embeds every entry once (Vertex AI, gemini-embedding-001) and writes
app/knowledge/god_index.json. At run time a command is embedded (one small call) and compared
with those vectors; a word-overlap score is added, so an exact name ("伐木厂") always counts and the
index still works with no embedding model (tests, rule brain, no network).

The index is ~80 entries, so it lives in memory; a vector database is not needed at this size.
"""
from __future__ import annotations

import json
import logging
import math
import re
from functools import lru_cache
from pathlib import Path

log = logging.getLogger(__name__)
HERE = Path(__file__).parent / "knowledge"
KB_PATH, INDEX_PATH = HERE / "god_kb.json", HERE / "god_index.json"
EMBED_MODEL, EMBED_DIM = "gemini-embedding-001", 256
TOP = {"example": 5, "rule": 5, "building": 3, "missing": 2}     # how many of each kind go in the prompt
MIN = {"building": 0.75, "missing": 0.75}     # with embeddings: below this a building / missing entry is noise


# ---------------------------------------------------------------- the knowledge entries
def entries(seed_locations=()) -> list[dict]:
    """All entries: [{"id", "kind", "text", "data"?}]. seed_locations give each type's description."""
    from . import godworld
    kb = json.loads(KB_PATH.read_text(encoding="utf-8"))
    out = [{"id": r["id"], "kind": "rule", "text": r["text"]} for r in kb["rules"]]
    about = {}
    for loc in seed_locations:
        if not loc.id.startswith("player"):            # not "Your New Home"
            about.setdefault(loc.type, f"{loc.name}: {loc.description}")
    for kind in godworld.BUILDABLE:
        names = list(dict.fromkeys(list(godworld.TYPE_WORDS[kind]) + kb["aliases"].get(kind, [])))
        out.append({"id": f"type-{kind}", "kind": "building", "data": kind,
                    "text": f"building_type \"{kind}\" ({about.get(kind, kind)}). Also called: {', '.join(names)}."})
    out += [{"id": m["id"], "kind": "missing", "text": m["text"]} for m in kb["unavailable"]]
    for i, e in enumerate(kb["examples"]):
        answer = {"flag": e.get("flag", "ok"), "actions": e["actions"]}
        if e.get("unavailable"):
            answer["unavailable"] = e["unavailable"]
        when = f" ({e['note']})" if e.get("note") else ""
        out.append({"id": f"ex-{i}", "kind": "example", "query": e["text"],
                    "text": f"Command: {e['text']}{when}\nAnswer: {json.dumps(answer, ensure_ascii=False)}"})
    return out


def doc_text(e: dict) -> str:
    """What gets embedded: for an example, only the command (a command is compared with commands)."""
    return e.get("query") or e["text"]


# ---------------------------------------------------------------- word overlap (no model needed)
def _grams(text: str) -> set[str]:
    t = text.lower()
    words = set(re.findall(r"[a-z]{3,}", t))
    han = "".join(re.findall(r"[\u4e00-\u9fff]", t))
    return words | {han[i:i + 2] for i in range(len(han) - 1)}


def _overlap(q: set[str], d: set[str]) -> float:
    return len(q & d) / math.sqrt(len(q) * len(d)) if q and d else 0.0


def _cos(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))                # vectors are stored unit length


def _unit(v) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


# ---------------------------------------------------------------- the retriever
class Retriever:
    """index: {"model", "dim", "entries": [{"id", "kind", "text", "vector"?}]}; embed(texts) -> vectors."""

    def __init__(self, index: dict, embed=None):
        self.entries = index["entries"]
        self.embed = embed if index.get("model") else None
        for e in self.entries:
            e["_grams"] = _grams(doc_text(e))

    @lru_cache(maxsize=512)
    def _query_vector(self, text: str):
        return tuple(_unit(self.embed([text])[0]))

    def search(self, text: str, top: dict | None = None) -> list[dict]:
        """The best entries of each kind for this command, best first within a kind."""
        top = top or TOP
        qv = None
        if self.embed:
            try:
                qv = self._query_vector(text)
            except Exception as e:                       # no network / quota: words only
                log.warning("embedding failed, using word overlap only: %s", e)
        q, low = _grams(text), text.lower()
        scored = []
        for e in self.entries:
            s = _overlap(q, e["_grams"])
            if qv is not None and e.get("vector"):
                s = _cos(qv, e["vector"]) + 0.3 * s
            if e["kind"] in ("building", "missing") and _names_hit(low, e["text"]):
                s += 1.0                                  # the exact name is there: always take it
            scored.append((s, e))
        scored.sort(key=lambda p: -p[0])
        picked, room = [], dict(top)
        for s, e in scored:
            if qv is not None and s < MIN.get(e["kind"], 0):
                continue
            if room.get(e["kind"], 0) > 0:
                room[e["kind"]] -= 1
                picked.append({"id": e["id"], "kind": e["kind"], "text": e["text"], "score": round(s, 3)})
        return picked


def _names_hit(low: str, text: str) -> bool:
    """Does the command contain one of the names an entry lists (after "Also called:" or before ':')?"""
    names = text.split("Also called:")[-1] if "Also called:" in text else text.split(":")[0]
    for n in re.split(r"[,/]", names):
        n = n.strip(" .").lower()
        if len(n) >= 2 and (n in low if re.search(r"[\u4e00-\u9fff]", n) else re.search(rf"\b{re.escape(n)}\b", low)):
            return True
    return False


def prompt_block(found: list[dict]) -> str:
    """The retrieved knowledge as a prompt section."""
    if not found:
        return ""
    head = {"rule": "How words map to fields", "building": "Building types that match",
            "missing": "Things this town does NOT have", "example": "Worked examples (ids are from the starting town)"}
    parts = []
    for kind in ("rule", "building", "missing", "example"):
        got = [f["text"] for f in found if f["kind"] == kind]
        if got:
            parts.append(f"## {head[kind]}\n" + "\n".join(f"- {t}" if kind != "example" else t for t in got))
    return "# Retrieved knowledge (use it; it overrides guesses)\n" + "\n\n".join(parts)


# ---------------------------------------------------------------- making one for the app
def vertex_embedder(project: str | None, region: str = "us-central1", task: str = "RETRIEVAL_QUERY"):
    from google import genai
    from google.genai import types
    client = genai.Client(vertexai=True, project=project, location=region)

    def embed(texts: list[str]) -> list[list[float]]:
        r = client.models.embed_content(model=EMBED_MODEL, contents=texts, config=types.EmbedContentConfig(
            task_type=task, output_dimensionality=EMBED_DIM))
        return [e.values for e in r.embeddings]
    return embed


def make_retriever(config: dict, seed_locations=()) -> Retriever | None:
    """GOD_RAG on: the saved index (with vectors) and a query embedder; no index file: words only."""
    if not config.get("GOD_RAG") or (config.get("LLM_PROVIDER") or "rule").lower() == "rule":
        return None                                    # the keyword rules need no prompt
    if INDEX_PATH.exists():
        index = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    else:
        index = {"model": None, "entries": entries(seed_locations)}
    embed = None
    if index.get("model") and config.get("LLM_PROVIDER") in ("gemini", "claude-vertex") and not config.get("RAG_NO_EMBED"):
        import os
        embed = vertex_embedder(config.get("GCP_PROJECT") or os.environ.get("GCP_PROJECT"),
                                config.get("RAG_REGION") or "us-central1")
    return Retriever(index, embed)
