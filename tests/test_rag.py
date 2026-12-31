"""God-mode retrieval (app/rag.py) and the grounded prompt (app/god.py). No network: the
retriever runs on word overlap and the model is a stand-in."""
import json

import pytest

from app import brain, create_app, god, rag


@pytest.fixture()
def seed():
    app = create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "t"})
    r = app.extensions["repo"]
    return r.list_npcs(), r.list_locations()


@pytest.fixture()
def words(seed):
    return rag.Retriever({"model": None, "entries": rag.entries(seed[1])})


def facts(seed, about=True):
    npcs, locs = seed
    return god.Facts(npcs={n.id: n.name for n in npcs}, dead={}, places={l.id: l.name for l in locs}, ruins={},
                     types={l.id: l.type for l in locs}, about=god.describe(npcs, locs) if about else {})


def ids(found, kind):
    return [f["id"] for f in found if f["kind"] == kind]


def test_the_knowledge_has_every_kind_and_every_building_type(seed):
    found = rag.entries(seed[1])
    assert {e["kind"] for e in found} == {"rule", "building", "missing", "example"}
    assert len([e for e in found if e["kind"] == "building"]) == len(god.godworld.BUILDABLE)
    for e in found:                                   # every example answer is valid JSON the checker keeps
        if e["kind"] == "example":
            answer = json.loads(e["text"].split("Answer: ", 1)[1])
            assert answer["flag"] in brain.FLAGS


def test_examples_are_not_the_test_cases():
    kb = json.loads(rag.KB_PATH.read_text(encoding="utf-8"))
    cases = json.loads((rag.HERE.parents[1] / "evals/god/cases.json").read_text(encoding="utf-8"))["cases"]
    assert not {e["text"] for e in kb["examples"]} & {c["text"] for c in cases}


@pytest.mark.parametrize("text, kind, want", [
    ("盖一个伐木厂", "building", "type-workshop"),
    ("put up a sawmill", "building", "type-workshop"),
    ("盖一个机场", "missing", "no-airport"),
    ("build a castle by the lake", "missing", "no-castle"),
])
def test_an_exact_name_is_always_found(words, text, kind, want):
    assert ids(words.search(text), kind)[0] == want


def test_search_keeps_to_the_quota_and_the_prompt_lists_it(words, seed):
    found = words.search("往右修一条S形的土路")
    for kind, n in rag.TOP.items():
        assert len(ids(found, kind)) <= n
    p = god.prompt("往右修一条S形的土路", facts(seed), found)
    assert "# Retrieved knowledge" in p and "Command:" in p and "unavailable" in p
    assert god.prompt("x", facts(seed, about=False)).startswith(god.SYSTEM)     # no RAG: the old prompt


def test_people_and_places_are_described_by_job_and_owner(seed):
    about = god.describe(*seed)
    assert about["henry"].startswith("Tavern Owner") and "works at tavern" in about["henry"]
    assert "where Henry and Felix work" in about["tavern"]
    assert "works at clinic" in about["eve"] and "home of Eve" in about["eve_home"]


class Stand:
    """A stand-in model: answers with what it is given."""
    name = "gemini"

    def __init__(self, answer):
        self.answer = answer


@pytest.fixture()
def model(monkeypatch):
    seen = {}

    def ask(thinker, text, f, found=None):
        seen["found"] = found
        return thinker.answer
    monkeypatch.setattr(god, "_ask", ask)
    return seen


def test_a_missing_thing_builds_nothing_and_says_why(model, words, seed):
    t = Stand({"flag": "ok", "actions": [], "unavailable": "Maple Creek has no airport."})
    plan = god.decide("盖一个机场", facts(seed), t, words)
    assert plan.actions == [] and plan.note == "Maple Creek has no airport." and plan.source == "gemini"
    assert "no-airport" in ids(model["found"], "missing")
    plan = god.decide("盖一个机场", facts(seed, about=False), t)          # without RAG: the keyword rules
    assert plan.actions[0]["building_type"] == "house" and plan.note is None


def test_made_up_answers_are_still_checked(model, words, seed):
    t = Stand({"flag": "ok", "actions": [{"type": "kill", "npc_id": "zed"},
                                         {"type": "road", "side": "east", "shape": "loop"}]})
    plan = god.decide("往右修路", facts(seed), t, words)
    assert plan.actions == [{"type": "road", "side": "east", "heading": None, "length": None, "shape": None,
                             "width": None, "surface": None}]


def test_the_app_makes_a_retriever_only_for_a_model(seed):
    assert rag.make_retriever({"GOD_RAG": True, "LLM_PROVIDER": "rule"}) is None
    assert rag.make_retriever({"GOD_RAG": False, "LLM_PROVIDER": "gemini"}) is None
    r = rag.make_retriever({"GOD_RAG": True, "LLM_PROVIDER": "gemini", "RAG_NO_EMBED": True}, seed[1])
    assert r is not None and r.embed is None and ids(r.search("盖一个伐木厂"), "building")[0] == "type-workshop"
