"""Where enrollments live: Firestore on Cloud Run, memory for tests and local runs.

Collections (see the schema in docs/certification-agent):
- paths        one document per certification, id = the Google Skills path number
- enrollments  one per user and path, id = `<user>__<path>`; status `active` or `removed`
- progress     one per user and path, same id; created empty when the user enrolls

`users` (the roster) is not read yet: until identity is settled the user id is whatever
Gemini Enterprise sends, which is per conversation in practice.
"""

import copy
import os
import time

from . import progress as progress_rules


def _key(user_id: str, path_id: str) -> str:
    return f"{str(user_id).replace('/', '_')}__{path_id}"


def _first_progress(user_id: str, path_id: str, path: dict | None) -> dict:
    """The empty record made when a student enrolls: every course of the path not started."""
    if path:
        return progress_rules.new_record(user_id, path)
    return {"user_id": user_id, "path_id": path_id, "status": "not_started", "overall_percent": 0,
            "completed_count": 0, "total": 0, "last_source": "none", "updated_at": time.time(), "courses": {}}


class MemoryStore:
    def __init__(self):
        self._paths: dict[str, dict] = {}
        self._enrollments: dict[str, dict] = {}
        self._progress: dict[str, dict] = {}

    def save_path(self, path: dict) -> None:
        self._paths[str(path["id"])] = copy.deepcopy({**path, "id": str(path["id"])})

    def get_path(self, path_id: str) -> dict | None:
        found = self._paths.get(str(path_id))
        return copy.deepcopy(found) if found else None

    def list_paths(self) -> list[dict]:
        return [copy.deepcopy(p) for p in sorted(self._paths.values(), key=lambda p: p["name"].lower())]

    def enrolled_ids(self, user_id: str) -> set[str]:
        return {e["path_id"] for e in self._enrollments.values()
                if e["user_id"] == user_id and e["status"] == "active"}

    def enroll(self, user_id: str, path_id: str) -> bool:
        """True when newly enrolled, False when it was already active."""
        path_id = str(path_id)
        key = _key(user_id, path_id)
        if self._enrollments.get(key, {}).get("status") == "active":
            return False
        self._enrollments[key] = {"user_id": user_id, "path_id": path_id, "status": "active",
                                  "updated_at": time.time()}
        self._progress.setdefault(key, _first_progress(user_id, path_id, self.get_path(path_id)))
        return True

    def unenroll(self, user_id: str, path_id: str) -> bool:
        """Marks it removed (history is kept). True when it was active."""
        key = _key(user_id, str(path_id))
        if self._enrollments.get(key, {}).get("status") != "active":
            return False
        self._enrollments[key] = {**self._enrollments[key], "status": "removed", "updated_at": time.time()}
        return True

    def get_progress(self, user_id: str, path_id: str) -> dict | None:
        found = self._progress.get(_key(user_id, str(path_id)))
        return copy.deepcopy(found) if found else None

    def save_progress(self, record: dict) -> None:
        self._progress[_key(record["user_id"], record["path_id"])] = copy.deepcopy(record)


class FirestoreStore:
    """Same methods as MemoryStore, backed by Firestore."""

    def __init__(self, project: str, database: str = "(default)"):
        from google.cloud import firestore  # imported here so tests need no GCP

        self._db = firestore.Client(project=project, database=database)

    def save_path(self, path: dict) -> None:
        self._db.collection("paths").document(str(path["id"])).set({**path, "id": str(path["id"])})

    def get_path(self, path_id: str) -> dict | None:
        doc = self._db.collection("paths").document(str(path_id)).get()
        return doc.to_dict() if doc.exists else None

    def list_paths(self) -> list[dict]:
        return sorted((d.to_dict() for d in self._db.collection("paths").stream()),
                      key=lambda p: p["name"].lower())

    def enrolled_ids(self, user_id: str) -> set[str]:
        query = (self._db.collection("enrollments")
                 .where("user_id", "==", user_id).where("status", "==", "active"))
        return {d.to_dict()["path_id"] for d in query.stream()}

    def enroll(self, user_id: str, path_id: str) -> bool:
        path_id = str(path_id)
        key = _key(user_id, path_id)
        ref = self._db.collection("enrollments").document(key)
        current = ref.get()
        if current.exists and current.to_dict().get("status") == "active":
            return False
        ref.set({"user_id": user_id, "path_id": path_id, "status": "active", "updated_at": time.time()})
        progress = self._db.collection("progress").document(key)
        if not progress.get().exists:  # a returning user keeps the progress they had
            progress.set(_first_progress(user_id, path_id, self.get_path(path_id)))
        return True

    def unenroll(self, user_id: str, path_id: str) -> bool:
        ref = self._db.collection("enrollments").document(_key(user_id, str(path_id)))
        current = ref.get()
        if not current.exists or current.to_dict().get("status") != "active":
            return False
        ref.update({"status": "removed", "updated_at": time.time()})
        return True

    def get_progress(self, user_id: str, path_id: str) -> dict | None:
        doc = self._db.collection("progress").document(_key(user_id, str(path_id))).get()
        return doc.to_dict() if doc.exists else None

    def save_progress(self, record: dict) -> None:
        self._db.collection("progress").document(_key(record["user_id"], record["path_id"])).set(record)


_store = None


def get_store():
    """The process-wide store: Firestore when configured, else memory seeded with the catalogue."""
    global _store
    if _store is None:
        project = os.environ.get("CERT_FIRESTORE_PROJECT")
        if project:
            _store = FirestoreStore(project, os.environ.get("CERT_FIRESTORE_DATABASE", "(default)"))
        else:
            from .seed import seed

            _store = MemoryStore()
            seed(_store)
    return _store
