"""Documents by path: the real Firestore database, or an in-memory copy for tests. The version store (versions.py) only
uses these few calls, so it never depends on which one it has.

  get(path) -> dict | None          set(path, dict)          delete(path)
  list(collection path) -> [(id, dict)]                     write(batch: [(path, dict | None)])  (None deletes)

Only the `timetable-agent` database is ever opened (DATABASE); never `(default)` or `exammitra`.
"""
import copy
import os

DATABASE = "timetable-agent"


class MemoryDocs:
    """Documents in a dict, for tests: {path: dict}."""

    def __init__(self):
        self.docs = {}

    def get(self, path):
        found = self.docs.get(path)
        return copy.deepcopy(found) if found is not None else None

    def set(self, path, value):
        self.docs[path] = copy.deepcopy(value)

    def delete(self, path):
        self.docs.pop(path, None)

    def list(self, collection):
        depth = collection.count("/") + 1
        return sorted((p.rsplit("/", 1)[1], copy.deepcopy(v)) for p, v in self.docs.items()
                      if p.startswith(collection + "/") and p.count("/") == depth)

    def write(self, batch):
        for path, value in batch:
            if value is None:
                self.delete(path)
            else:
                self.set(path, value)


class FirestoreDocs:
    """The `timetable-agent` Firestore database."""
    KEEP = 10  # seconds term_use may use what it read before asking again whether a version changed

    def __init__(self, project=None):
        from google.cloud import firestore
        self.db = firestore.Client(project=project or os.environ.get("GOOGLE_CLOUD_PROJECT"), database=DATABASE)

    def get(self, path):
        snap = self.db.document(path).get()
        return snap.to_dict() if snap.exists else None

    def set(self, path, value):
        self.db.document(path).set(value)

    def delete(self, path):
        self.db.document(path).delete()

    def list(self, collection):
        return sorted((d.id, d.to_dict()) for d in self.db.collection(collection).stream())

    def write(self, batch):
        """All at once (Firestore batches hold 500 writes; bigger ones go in parts, each part all at once)."""
        for start in range(0, len(batch), 450):
            part = self.db.batch()
            for path, value in batch[start:start + 450]:
                if value is None:
                    part.delete(self.db.document(path))
                else:
                    part.set(self.db.document(path), value)
            part.commit()


_OPEN = None


def open_docs():
    """The database for the running agent (one client, reused). Tests replace this with a MemoryDocs."""
    global _OPEN
    if _OPEN is None:
        _OPEN = FirestoreDocs()
    return _OPEN
