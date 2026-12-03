import threading
import time
from pathlib import Path

from .. import firestore_store as store
from ..loader import write_sqlite
from .base import TimetableRepository
from .sqlite import SqliteRepository


class FirestoreRepository(TimetableRepository):
    """Reads the published version from Firestore into a local SQLite copy and answers from that,
    so the query code is the same, already-tested SqliteRepository. Users are looked up directly.

    The published version id is checked at most once per `snapshot_seconds`; the copy is rebuilt
    only when that id changes.
    """

    def __init__(self, client, snapshot_dir: str, snapshot_seconds: int = 300, clock=time.monotonic):
        self.client, self.dir, self.seconds, self.clock = client, Path(snapshot_dir), snapshot_seconds, clock
        self._lock = threading.Lock()
        self._checked = None
        self._id, self._sqlite, self._faculty = None, None, {}

    def _current(self) -> SqliteRepository:
        with self._lock:
            now = self.clock()
            if self._checked is None or now - self._checked >= self.seconds:
                version_id = store.published_id(self.client)
                if version_id is None:
                    self._id, self._sqlite, self._faculty = None, None, {}
                elif version_id != self._id:
                    tables = store.read_tables(self.client, version_id)
                    path = self.dir / f"timetable-{version_id}.db"
                    write_sqlite(path, tables, users=[])
                    old = self._sqlite.path if self._sqlite else None
                    self._id, self._sqlite = version_id, SqliteRepository(str(path))
                    if old and old != path.resolve():
                        old.unlink(missing_ok=True)  # /tmp on Cloud Run is memory
                    self._faculty = dict(tables["faculty"])
                self._checked = now
            if self._sqlite is None:
                raise LookupError("No published timetable.")
            return self._sqlite

    def version(self):
        return self._current().version()

    def user(self, email):
        doc = self.client.collection(store.USERS).document(email.lower()).get()
        if not doc.exists:
            return None
        u = doc.to_dict()
        name = None
        if u.get("faculty_id"):
            self._current()
            name = self._faculty.get(u["faculty_id"])
        return {"email": email.lower(), "role": u["role"], "section": u.get("section"), "batch": u.get("batch"),
                "faculty_id": u.get("faculty_id"), "faculty_name": name}

    def sections(self, programme=None):
        return self._current().sections(programme)

    def section_slots(self, section, day=None):
        return self._current().section_slots(section, day)

    def faculty_slots(self, faculty_id, day=None):
        return self._current().faculty_slots(faculty_id, day)

    def find_faculty(self, text):
        return self._current().find_faculty(text)

    def sections_taught(self, faculty_id):
        return self._current().sections_taught(faculty_id)
