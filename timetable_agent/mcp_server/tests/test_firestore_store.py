"""Timetable versions in Firestore: round trip, and publishing last (TICKET-001)."""
import os

import pytest

from fake_firestore import FakeFirestore
from saptagiri_mcp.firestore_store import VERSIONS, publish, published_id, read_tables, write_version
from saptagiri_mcp.loader import tables_from_workbook

XLSX = os.environ.get("SOET_XLSX", "")
needs_xlsx = pytest.mark.skipif(not os.path.exists(XLSX), reason="set SOET_XLSX to the timetable workbook")

TINY = {
    "version": {"semester": "S", "effective_from": "2026-09-07", "source": "tiny.xlsx"},
    "sections": [("1CSE01", "CSE", "Physics", "Advisor A")],
    "subjects": [("1CSE01", "PSC", "Problem Solving", "C1")],
    "faculty": [("facultyaaa", "Faculty AAA")],
    "teaching": [("1CSE01", "PSC", "", "facultyaaa")],
    "slots": [("1CSE01", "Monday", 1, "08:30", "09:30", "PSC", "A101", None, None)],
    "notes": ["a note"],
}


def same(a, b):
    return {k: (sorted(v) if isinstance(v, list) else v) for k, v in a.items()} == \
           {k: (sorted(v) if isinstance(v, list) else v) for k, v in b.items()}


@needs_xlsx
def test_firestore_round_trip_keeps_every_table():
    db, tables = FakeFirestore(), tables_from_workbook(XLSX)
    write_version(db, "v1", tables)
    assert same(read_tables(db, "v1"), tables)


def test_publish_switches_exactly_one_version_last():
    db = FakeFirestore()
    write_version(db, "v1", TINY)
    assert published_id(db) is None
    assert db.log[-1][0] == f"{VERSIONS}/v1", "the version document is written after its sections"
    publish(db, "v1")
    write_version(db, "v2", {**TINY, "version": {**TINY["version"], "source": "v2.xlsx"}})
    assert published_id(db) == "v1", "a draft is never visible"
    before = len(db.log)
    publish(db, "v2")
    assert published_id(db) == "v2"
    assert db.docs[f"{VERSIONS}/v1"]["status"] == "archived"
    assert [p for p, _ in db.log[before:]] == [f"{VERSIONS}/v1", f"{VERSIONS}/v2"]


def test_bad_roster_writes_nothing():
    from saptagiri_mcp.loader import validate_users
    rows = [{"email": "a@example.edu", "role": "student", "section": "1CSE01", "batch": "B1", "faculty_name": ""},
            {"email": "b@example.edu", "role": "student", "section": "9XYZ99", "batch": "", "faculty_name": ""}]
    with pytest.raises(ValueError, match="unknown section"):
        validate_users(rows, {"1CSE01"}, {"facultyaaa"})
    ok = validate_users(rows[:1] + [{"email": "t@example.edu", "role": "faculty", "section": "", "batch": "",
                                     "faculty_name": "Dr. Faculty AAA"}], {"1CSE01"}, {"facultyaaa"})
    assert ok == [("a@example.edu", "student", "1CSE01", "B1", None),
                  ("t@example.edu", "faculty", None, None, "facultyaaa")]


@needs_xlsx
def test_loader_cli_publishes_and_loads_roster(tmp_path):
    from saptagiri_mcp import loader
    users = tmp_path / "users.csv"
    users.write_text("email,role,section,batch,faculty_name\nA@example.edu,student,1CSE01,B1,\n")
    db = FakeFirestore()
    loader.main([XLSX, "--firestore", "--version-id", "v1", "--publish", "--users", str(users)], client=db)
    assert published_id(db) == "v1"
    assert db.docs["timetable_users/a@example.edu"]["section"] == "1CSE01"
    users.write_text("email,role,section,batch,faculty_name\nz@example.edu,student,9XYZ99,,\n")
    with pytest.raises(ValueError):
        loader.main([XLSX, "--firestore", "--version-id", "v2", "--users", str(users)], client=db)
    assert f"{VERSIONS}/v2" not in db.docs, "a bad roster stops the load before anything is written"


def test_two_published_versions_is_an_error():
    db = FakeFirestore()
    for v in ("v1", "v2"):
        write_version(db, v, TINY)
        db.docs[f"{VERSIONS}/{v}"]["status"] = "published"
    with pytest.raises(LookupError):
        published_id(db)
