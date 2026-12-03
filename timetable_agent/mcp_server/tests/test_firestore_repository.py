"""The Firestore backend gives the same answers as SQLite and refreshes sensibly (TICKET-001)."""
import json
import os

import anyio
import pytest
from mcp import Client

from fake_firestore import FakeFirestore
from saptagiri_mcp import firestore_store as store
from saptagiri_mcp.config import ROOT, Settings
from saptagiri_mcp.loader import tables_from_workbook, write_sqlite
from saptagiri_mcp.repository.firestore import FirestoreRepository
from saptagiri_mcp.repository.sqlite import SqliteRepository
from saptagiri_mcp.server import create_server

XLSX = os.environ.get("SOET_XLSX", "")
DB = ROOT / "data" / "timetable.db"
needs_data = pytest.mark.skipif(not os.path.exists(XLSX), reason="set SOET_XLSX to the timetable workbook")
TINY = {
    "version": {"semester": "S", "effective_from": "2026-09-07", "source": "v1.xlsx"},
    "sections": [("1CSE01", "CSE", "Physics", "Advisor A")],
    "subjects": [("1CSE01", "PSC", "Problem Solving", "C1")],
    "faculty": [("facultyaaa", "Faculty AAA")],
    "teaching": [("1CSE01", "PSC", "", "facultyaaa")],
    "slots": [("1CSE01", "Monday", 1, "08:30", "09:30", "PSC", "A101", None, None)],
    "notes": ["second note", "first note"],
}


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def norm(slots):
    return [{**s, "faculty": sorted(s["faculty"], key=lambda f: (f["batch"], f["faculty_id"]))} for s in slots]


def compare(tables, tmp_path):
    """Same tables through SQLite directly and through Firestore: every method must agree."""
    db = FakeFirestore()
    store.write_version(db, "v1", tables)
    store.publish(db, "v1")
    write_sqlite(tmp_path / "direct.db", tables, users=[])
    fs, sq = FirestoreRepository(db, str(tmp_path / "fs")), SqliteRepository(str(tmp_path / "direct.db"))
    assert fs.version() == sq.version()
    assert fs.sections() == sq.sections() and fs.sections("ECE") == sq.sections("ECE")
    for s in sq.sections():
        assert norm(fs.section_slots(s["code"])) == norm(sq.section_slots(s["code"]))
        assert norm(fs.section_slots(s["code"], "Monday")) == norm(sq.section_slots(s["code"], "Monday"))
    for faculty_id, _ in tables["faculty"]:
        assert norm(fs.faculty_slots(faculty_id)) == norm(sq.faculty_slots(faculty_id))
        assert fs.sections_taught(faculty_id) == sq.sections_taught(faculty_id)
    assert fs.find_faculty("kumar") == sq.find_faculty("kumar")
    assert fs.find_faculty("faculty") == sq.find_faculty("faculty")
    assert store.read_tables(db, "v1")["notes"] == tables["notes"], "notes keep their order"


def test_firestore_repository_matches_sqlite_on_a_small_timetable(tmp_path):
    compare(TINY, tmp_path)


@needs_data
def test_firestore_repository_matches_sqlite(tmp_path):
    compare(tables_from_workbook(XLSX), tmp_path)


def test_snapshot_refreshes_only_after_interval_and_new_version(tmp_path, monkeypatch):
    db, clock = FakeFirestore(), Clock()
    store.write_version(db, "v1", TINY)
    store.publish(db, "v1")
    checks, loads = [], []
    real_id, real_read = store.published_id, store.read_tables
    monkeypatch.setattr(store, "published_id", lambda c: checks.append(1) or real_id(c))
    monkeypatch.setattr(store, "read_tables", lambda c, v: loads.append(v) or real_read(c, v))
    repo = FirestoreRepository(db, str(tmp_path), snapshot_seconds=300, clock=clock)

    assert repo.version()["source"] == "v1.xlsx" and (len(checks), loads) == (1, ["v1"])
    clock.now += 10
    repo.sections()
    assert len(checks) == 1, "no Firestore query inside the interval"
    clock.now += 300
    repo.sections()
    assert (len(checks), loads) == (2, ["v1"]), "checked again, but the same version is not reloaded"

    store.write_version(db, "v2", {**TINY, "version": {**TINY["version"], "source": "v2.xlsx"}})
    store.publish(db, "v2")
    assert repo.version()["source"] == "v1.xlsx", "a new version waits for the interval"
    clock.now += 301
    assert repo.version()["source"] == "v2.xlsx" and loads == ["v1", "v2"]


def test_user_lookup_reads_timetable_users(tmp_path):
    db = FakeFirestore()
    store.write_version(db, "v1", TINY)
    store.publish(db, "v1")
    store.write_users(db, [("Student.CSE@example.edu", "student", "1CSE01", "B1", None),
                           ("teacher@example.edu", "faculty", None, None, "facultyaaa")])
    repo = FirestoreRepository(db, str(tmp_path))
    student = repo.user("STUDENT.cse@example.edu")
    assert (student["role"], student["section"], student["batch"]) == ("student", "1CSE01", "B1")
    assert repo.user("teacher@example.edu")["faculty_name"] == "Faculty AAA"
    assert repo.user("stranger@example.edu") is None


def test_nothing_published_is_unavailable(tmp_path):
    settings = Settings(dev_user_email="student.cse@example.edu", log_path=str(tmp_path / "log.jsonl"))
    server = create_server(settings, repository=FirestoreRepository(FakeFirestore(), str(tmp_path)))

    async def go():
        async with Client(server) as client:
            return await client.call_tool("whoami", {})

    result = anyio.run(go)
    assert result.is_error and result.content[0].text.endswith("The timetable data is unavailable right now.")
    assert json.loads((tmp_path / "log.jsonl").read_text())["outcome"] == "error"
