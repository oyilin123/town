"""FirestoreRepository against a stand-in client: the starting town is read once, not on every request."""
from app.models import Relationship, User
from app.repository import firestore_repo as fr
from tests.strict_repo import decode, encode


class Doc:
    def __init__(self, key, raw): self.id, self.exists, self._raw = key, raw is not None, raw
    def to_dict(self): return decode(self._raw) if self.exists else None


class Ref:
    def __init__(self, rows, key, db): self.rows, self.key, self.db = rows, key, db
    def set(self, data): self.rows[self.key] = encode(data); self.db.writes += 1
    def get(self, transaction=None): self.db.reads += 1; return Doc(self.key, self.rows.get(self.key))


class Collection:
    def __init__(self, rows, db): self.rows, self.db = rows, db
    def document(self, key): return Ref(self.rows, key, self.db)
    def stream(self): self.db.reads += len(self.rows); return [Doc(k, v) for k, v in self.rows.items()]


class DB:
    def __init__(self): self.data, self.reads, self.writes = {}, 0, 0
    def collection(self, name): return Collection(self.data.setdefault(name, {}), self)


def test_the_town_is_kept_in_memory_and_writes_go_through(monkeypatch):
    db = DB()
    monkeypatch.setattr(fr, "get_client", lambda *a: db)
    r = fr.FirestoreRepository("p")
    db.collection(fr.SETTINGS).document("map").set({"width": 5, "height": 6})
    r.save_relationship(Relationship("alice", "bob", 3))
    for _ in range(5):
        assert [x.affinity for x in r.list_relationships()] == [3] and r.get_map_settings()["width"] == 5
    assert db.reads == 2                             # one document each, once
    r.save_relationship(Relationship("alice", "player:amy", 7))
    assert sorted(x.affinity for x in r.list_relationships()) == [3, 7] and db.reads == 2
    assert len(db.data[fr.RELATIONSHIPS]) == 2
    monkeypatch.setattr(r, "KEEP", -1)               # too old: read again
    r.list_relationships()
    assert db.reads == 4
    u = User("amy", "x", "Amy", world={"rev": 2, "roads": [{"path": [[1, 2], [3, 4]]}]})
    r.save_user(u)
    assert r.get_user("amy") == u and r.get_user("ben") is None
