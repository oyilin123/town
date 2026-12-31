"""A stand-in for Firestore without the network: it keeps every document as the encoded bytes Firestore
would be sent, and refuses what Firestore refuses. MemoryRepository keeps the live objects, so it would
never notice a save that cannot be written, or that comes back different."""
from google.cloud.firestore_v1 import _helpers
from google.cloud.firestore_v1.types import Document

from app.models import Relationship
from app.repository.memory_repo import MemoryRepository
from app.repository.packing import pack_user, unpack_user

MAX_BYTES = 1_048_576            # one document
MAX_DEPTH = 20


def check(value, path="", depth=0, in_list=False):
    assert depth <= MAX_DEPTH, f"{path}: nested deeper than {MAX_DEPTH}"
    if isinstance(value, dict):
        for k, v in value.items():
            assert isinstance(k, str) and k, f"{path}: key {k!r} is not a string"
            assert not (k.startswith("__") and k.endswith("__")), f"{path}: key {k!r} is reserved"
            check(v, f"{path}.{k}", depth + 1)
    elif isinstance(value, (list, tuple)):
        assert not in_list, f"{path}: a list right inside a list"
        for i, v in enumerate(value):
            check(v, f"{path}[{i}]", depth + 1, True)
    else:
        assert value is None or isinstance(value, (str, int, float, bool, bytes)), f"{path}: {type(value)}"


def encode(data: dict) -> bytes:
    check(data)
    raw = Document.serialize(Document(name="users/x", fields=_helpers.encode_dict(data)))
    assert len(raw) < MAX_BYTES, f"{len(raw)} bytes: more than one document can hold"
    return raw


def decode(raw: bytes) -> dict:
    return _helpers.decode_dict(Document.deserialize(raw).fields, None)


class StrictRepository(MemoryRepository):
    def get_user(self, username):
        raw = self._users.get(username)
        return unpack_user(decode(raw)) if raw else None

    def create_user(self, user):
        if user.username in self._users:
            raise ValueError("username taken")
        self.save_user(user)

    def save_user(self, user):
        check(user.to_dict())        # also what is inside the packed part: plain values, as in the rest
        self._users[user.username] = encode(pack_user(user))

    def save_relationship(self, rel):
        encode(rel.to_dict())
        self._relationships[rel.id] = Relationship(**rel.to_dict())

    def add_logs(self, username, entries):
        super().add_logs(username, [decode(encode(e)) for e in entries])

    def size(self, username) -> int:
        return len(self._users[username])
