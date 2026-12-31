"""How a player's save becomes one Firestore document, and back.

A document holds at most 1 MiB. A town played for months, with fifty people who each remember sixty
things, comes close to that, so the biggest field (`world`) is stored as compressed JSON. That also keeps
Firestore from indexing thousands of little fields on every save. Older saves, with a plain map in
`world`, still load."""
from __future__ import annotations

import json
import zlib
from dataclasses import fields

from ..models import User

_KNOWN = {f.name for f in fields(User)}


def pack_user(user: User) -> dict:
    d = user.to_dict()
    d["world"] = zlib.compress(json.dumps(d["world"], ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 6)
    return d


def unpack_user(d: dict) -> User:
    d = {k: v for k, v in d.items() if k in _KNOWN}
    if isinstance(d.get("world"), bytes):
        d["world"] = json.loads(zlib.decompress(d["world"]))
    return User(**d)
