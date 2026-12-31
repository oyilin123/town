"""Families among the townspeople, and what goes for the children.

NPC.family = {"spouse": id, "children": [ids], "parents": [ids]} (data/world_seed.json; any part may be
missing). NPC.child = True: a child. Nobody gets older and no children are born: these are simply the
people who live here. What a child never does: go into a tavern, work, take part in anything romantic,
go out late, die of poor health. Rules only; no Flask in this file.
"""
from __future__ import annotations

NOT_FOR_CHILDREN = {"tavern"}      # kinds of places
HOME_BY = "19:00"                  # a child goes nowhere with the player after this
TRUSTED = 20                       # how much a child must like the player to come along


def child(npc) -> bool:
    return bool(getattr(npc, "child", False))


def allowed(npc, loc) -> bool:
    """May they go in there?"""
    return not (child(npc) and getattr(loc, "type", "") in NOT_FOR_CHILDREN)


def spouse(npc, npcs) -> str | None:
    """Their husband or wife, if still alive."""
    s = (getattr(npc, "family", None) or {}).get("spouse")
    return s if s in npcs else None


def children(npc, npcs) -> list[str]:
    return [c for c in (getattr(npc, "family", None) or {}).get("children", []) if c in npcs]


def parents(npc, npcs) -> list[str]:
    return [p for p in (getattr(npc, "family", None) or {}).get("parents", []) if p in npcs]


def related(a, b) -> bool:
    """Husband and wife, or parent and child."""
    f = getattr(a, "family", None) or {}
    return b.id == f.get("spouse") or b.id in f.get("children", []) or b.id in f.get("parents", [])


def lines(npc, npcs) -> list[str]:
    """Said about them, to the model."""
    out, name = [], lambda ids: " and ".join(npcs[i].name for i in ids)          # noqa: E731
    if child(npc):
        out.append("A CHILD: talks and thinks like one, short simple words, curious, playful; never anything romantic, no alcohol, never in the tavern")
        if parents(npc, npcs):
            out.append(f"lives with {'their parents' if len(parents(npc, npcs)) > 1 else 'their only parent'} {name(parents(npc, npcs))}")
    if spouse(npc, npcs):
        out.append(f"MARRIED to {npcs[spouse(npc, npcs)].name}, happily: turns down any romance")
    if children(npc, npcs):
        out.append(f"{'raises' if spouse(npc, npcs) else 'a single parent, raises'} {name(children(npc, npcs))}")
    return out


def view(npc, npcs) -> list[dict]:
    """For the person's card on the page."""
    rows = [(spouse(npc, npcs), "Married to")] + [(c, "Child") for c in children(npc, npcs)] + [(p, "Parent") for p in parents(npc, npcs)]
    return [{"id": i, "name": npcs[i].name, "label": label} for i, label in rows if i]
