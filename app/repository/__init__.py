"""Storage layer. Game/web code only talks to the Repository interface,
so switching from in-memory data to Firestore changes no game code."""
from .base import Repository


def make_repository(config) -> Repository:
    backend = config.get("REPO_BACKEND", "memory")
    if backend == "firestore":
        from .firestore_repo import FirestoreRepository

        return FirestoreRepository(project=config.get("GCP_PROJECT"),
                                   database=config.get("FIRESTORE_DATABASE"))
    if backend == "memory":
        if config.get("LOCAL_SAVE"):
            from .local_repo import LocalRepository

            return LocalRepository.from_seed_file(asset_base="/static/assets").open(config["LOCAL_SAVE"])
        from .memory_repo import MemoryRepository

        return MemoryRepository.from_seed_file(asset_base="/static/assets")
    raise ValueError(f"Unknown REPO_BACKEND: {backend!r} (use 'memory' or 'firestore')")


__all__ = ["Repository", "make_repository"]
