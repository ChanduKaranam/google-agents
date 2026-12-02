import re
import sqlite3
from contextlib import closing
from pathlib import Path

from ..names import faculty_key
from .base import TimetableRepository

PUBLISHED = "(SELECT id FROM timetable_version WHERE status='published')"


class SqliteRepository(TimetableRepository):
    """Temporary database. Opened read-only for every query."""

    def __init__(self, path: str):
        self.path = Path(path).resolve()
        if not self.path.exists():
            raise FileNotFoundError(f"{self.path} not found. Build it: python -m saptagiri_mcp.loader <xlsx>")

    def _rows(self, sql, args=()):
        with closing(sqlite3.connect(f"{self.path.as_uri()}?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute(sql, args)]

    def version(self):
        rows = self._rows("SELECT semester, effective_from, source FROM timetable_version WHERE status='published'")
        if not rows:
            raise LookupError("No published timetable.")
        return rows[0]

    def user(self, email):
        rows = self._rows(
            "SELECT u.email,u.role,u.section,u.batch,u.faculty_id,f.name AS faculty_name FROM app_user u "
            "LEFT JOIN faculty f ON f.id=u.faculty_id WHERE lower(u.email)=lower(?)", (email,))
        return rows[0] if rows else None

    def sections(self, programme=None):
        return self._rows(
            f"SELECT code,programme,cycle,class_advisor FROM section WHERE version_id={PUBLISHED} "
            "AND (?1 IS NULL OR upper(programme)=upper(?1)) ORDER BY code", (programme,))

    def _slots(self, where, args, day):
        slots = self._rows(
            "SELECT c.section,c.day,c.start_time,c.end_time,c.subject,s.name AS subject_name,"
            "c.room,c.room_b1,c.room_b2 FROM class_slot c "
            "LEFT JOIN subject s ON s.version_id=c.version_id AND s.section=c.section AND s.code=c.subject "
            f"WHERE c.version_id={PUBLISHED} AND {where} AND (? IS NULL OR c.day=?) "
            "ORDER BY c.day_order,c.start_time,c.section", (*args, day, day))
        wanted = sorted({s["section"] for s in slots})
        people = {}
        if wanted:
            marks = ",".join("?" * len(wanted))
            for t in self._rows(
                    "SELECT t.section,t.subject,t.batch,t.faculty_id,f.name FROM teaching t "
                    f"JOIN faculty f ON f.id=t.faculty_id WHERE t.version_id={PUBLISHED} "
                    f"AND t.section IN ({marks}) ORDER BY t.batch", wanted):
                people.setdefault((t.pop("section"), t.pop("subject")), []).append(t)
        for s in slots:
            s["faculty"] = people.get((s["section"], s["subject"]), [])
        return slots

    def section_slots(self, section, day=None):
        return self._slots("c.section=upper(?)", (section,), day)

    def faculty_slots(self, faculty_id, day=None):
        return self._slots(
            "EXISTS (SELECT 1 FROM teaching t WHERE t.version_id=c.version_id AND t.section=c.section "
            "AND t.subject=c.subject AND t.faculty_id=?)", (faculty_id,), day)

    def find_faculty(self, text):
        words = [faculty_key(w) for w in re.split(r"[\s.]+", text) if faculty_key(w)]
        if not words:
            return []
        rows = self._rows("SELECT id AS faculty_id,name FROM faculty ORDER BY name")
        exact = [r for r in rows if r["faculty_id"] == faculty_key(text)]
        return exact or [r for r in rows if all(w in r["faculty_id"] for w in words)]

    def sections_taught(self, faculty_id):
        return {r["section"] for r in self._rows(
            f"SELECT DISTINCT section FROM teaching WHERE version_id={PUBLISHED} AND faculty_id=?", (faculty_id,))}
