"""In-memory stand-in for google.cloud.firestore.Client: only the calls firestore_store uses.
Every applied write is appended to `log` as (path, data), so tests can check write order."""
import copy


class FakeSnapshot:
    def __init__(self, path, data):
        self.id, self._data = path.rsplit("/", 1)[-1], data
        self.exists = data is not None

    def to_dict(self):
        return copy.deepcopy(self._data)


class FakeDocument:
    def __init__(self, db, path):
        self.db, self.path, self.id = db, path, path.rsplit("/", 1)[-1]

    def set(self, data):
        self.db._apply([(self.path, "set", data)])

    def update(self, data):
        self.db._apply([(self.path, "update", data)])

    def get(self):
        self.db.reads += 1
        return FakeSnapshot(self.path, copy.deepcopy(self.db.docs.get(self.path)))

    def collection(self, name):
        return FakeCollection(self.db, f"{self.path}/{name}")


class FakeCollection:
    def __init__(self, db, path, filters=(), limit=None):
        self.db, self.path, self.filters, self._limit = db, path, filters, limit

    def document(self, doc_id):
        return FakeDocument(self.db, f"{self.path}/{doc_id}")

    def where(self, filter):
        assert filter.op_string == "==", "fake supports == only"
        return FakeCollection(self.db, self.path, (*self.filters, (filter.field_path, filter.value)), self._limit)

    def limit(self, n):
        return FakeCollection(self.db, self.path, self.filters, n)

    def stream(self):
        depth = self.path.count("/") + 1
        found = [FakeSnapshot(p, copy.deepcopy(d)) for p, d in sorted(self.db.docs.items())
                 if p.startswith(self.path + "/") and p.count("/") == depth
                 and all(d.get(f) == v for f, v in self.filters)]
        found = found[:self._limit] if self._limit else found
        self.db.reads += max(1, len(found))
        return iter(found)


class FakeBatch:
    def __init__(self, db):
        self.db, self.ops = db, []

    def set(self, ref, data):
        self.ops.append((ref.path, "set", data))

    def update(self, ref, data):
        self.ops.append((ref.path, "update", data))

    def delete(self, ref):
        self.ops.append((ref.path, "delete", None))

    def commit(self):
        self.db._apply(self.ops)


class FakeFirestore:
    def __init__(self):
        self.docs, self.log, self.reads = {}, [], 0

    def collection(self, name):
        return FakeCollection(self, name)

    def batch(self):
        return FakeBatch(self)

    def _apply(self, ops):
        for path, kind, data in ops:
            if kind == "delete":
                self.docs.pop(path, None)
            elif kind == "update":
                if path not in self.docs:
                    raise KeyError(f"No document to update: {path}")
                self.docs[path] = {**self.docs[path], **copy.deepcopy(data)}
            else:
                self.docs[path] = copy.deepcopy(data)
            self.log.append((path, copy.deepcopy(data)))
