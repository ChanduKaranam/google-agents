"""The Firestore adapter, against an in-memory stand-in. No cloud, no network, made-up data.
Document shapes follow ../../docs/firestore_schema.md."""
import copy
import json

import anyio
import pytest
from mcp import Client

from saptagiri_mcp.config import Settings
from saptagiri_mcp.repository.firestore import FirestoreRepository
from saptagiri_mcp.server import create_server


class Snap:
    def __init__(self, doc_id, data):
        self.id, self.exists, self._data = doc_id, data is not None, data

    def to_dict(self):
        return copy.deepcopy(self._data)


class Ref:
    def __init__(self, db, path):
        self.db, self.path = db, path

    def get(self):
        self.db.reads.append(self.path)
        return Snap(self.path.rsplit("/", 1)[-1], self.db.docs.get(self.path))

    def stream(self):
        self.db.reads.append(self.path)
        prefix = self.path + "/"
        return [Snap(p[len(prefix):], d) for p, d in sorted(self.db.docs.items())
                if p.startswith(prefix) and "/" not in p[len(prefix):]]


class FakeDb:
    def __init__(self, docs):
        self.docs, self.reads = docs, []

    def document(self, path):
        return Ref(self, path)

    def collection(self, path):
        return Ref(self, path)


def cls(day, periods, subject, *rooms):
    return {"day": day, "periods": periods, "subjectId": subject,
            "rooms": [{"batch": b, "roomId": r} for b, r in rooms]}


def teach(subject, faculty, batch=""):
    return {"subjectId": subject, "facultyId": faculty, "batch": batch}


def version(number):
    v = f"terms/2026-09/versions/{number}"
    person = {"kind": "person", "active": True}
    return {
        v: {"effectiveFrom": "2026-09-07", "sourceFiles": ["a.xlsx", "b.xlsx"], "status": "published"},
        f"{v}/periodGrids/first-year": {"periods": [
            {"no": 1, "start": "08:30", "end": "09:30"}, {"no": 2, "start": "09:30", "end": "10:30"},
            {"no": 3, "start": "10:45", "end": "11:45"}]},
        f"{v}/subjects/MAT": {"name": "Mathematics I"},
        f"{v}/subjects/PSCL": {"name": "C Lab"},
        f"{v}/subjects/ENG": {"name": "English"},
        f"{v}/faculty/F001": {**person, "fullName": "Dr. Asha Rao", "aliases": ["A. Raao"]},
        f"{v}/faculty/F002": {**person, "fullName": "Mr. Binu Das"},
        f"{v}/faculty/F003": {**person, "fullName": "Mrs. Asha Nair"},
        f"{v}/faculty/F004": {"kind": "group", "active": True, "fullName": "HRD Trainer"},
        f"{v}/sections/1CSE01": {
            "programme": "CSE", "cycle": "physics", "classAdvisorId": "F001", "periodGridId": "first-year",
            "teaching": [teach("PSCL", "F002", "B2"), teach("PSCL", "F001", "B1"), teach("MAT", "F001"),
                         teach("ENG", "F004")],
            # Deliberately out of order.
            "classes": [cls("TUE", [3], "ENG"),
                        cls("MON", [3], "MAT", ("", "A901")),
                        cls("MON", [1, 2], "PSCL", ("B1", "A922"), ("B2", "A905")),
                        cls("TUE", [1], "MAT", ("", "A901"), ("", "A902"))]},
        f"{v}/sections/1ECE01": {
            "programme": "ECE", "cycle": "electronics", "periodGridId": "first-year", "teaching": [],
            "classes": [cls("MON", [1], "LIB")]},
    }


def database():
    return FakeDb({"meta/published": {"termId": "2026-09", "versionNo": 1, "publishedAt": "t1"},
                   "terms/2026-09": {"label": "September 2026", "academicYear": "2026-27"},
                   **version(1)})


@pytest.fixture
def db():
    return database()


@pytest.fixture
def repo(db):
    return FirestoreRepository(db)


def test_version_describes_the_published_term(repo):
    assert repo.version() == {"semester": "September 2026", "effective_from": "2026-09-07",
                              "source": "a.xlsx, b.xlsx"}


def test_nothing_published_is_an_error():
    with pytest.raises(LookupError):
        FirestoreRepository(FakeDb({})).version()


def test_sections_with_programme_filter_and_advisor_name(repo):
    assert [s["code"] for s in repo.sections()] == ["1CSE01", "1ECE01"]
    assert repo.sections("cse") == [{"code": "1CSE01", "programme": "CSE", "cycle": "Physics",
                                     "class_advisor": "Dr. Asha Rao"}]
    assert repo.sections("ECE")[0]["class_advisor"] is None


def test_blocks_become_one_slot_per_period_in_day_and_time_order(repo):
    slots = repo.section_slots("1cse01")
    assert [(s["day"], s["start_time"], s["end_time"], s["subject"]) for s in slots] == [
        ("Monday", "08:30", "09:30", "PSCL"), ("Monday", "09:30", "10:30", "PSCL"),
        ("Monday", "10:45", "11:45", "MAT"), ("Tuesday", "08:30", "09:30", "MAT"),
        ("Tuesday", "10:45", "11:45", "ENG")]
    assert [s["day"] for s in repo.section_slots("1CSE01", "Tuesday")] == ["Tuesday", "Tuesday"]
    assert repo.section_slots("9XYZ99") == []


def test_rooms_and_faculty_follow_the_batches(repo):
    lab, _, theory, two_rooms, no_room = repo.section_slots("1CSE01")
    assert (lab["room"], lab["room_b1"], lab["room_b2"]) == (None, "A922", "A905")
    assert lab["faculty"] == [{"batch": "B1", "faculty_id": "F001", "name": "Dr. Asha Rao"},
                              {"batch": "B2", "faculty_id": "F002", "name": "Mr. Binu Das"}]
    assert (theory["room"], theory["room_b1"], theory["room_b2"]) == ("A901", None, None)
    assert theory["subject_name"] == "Mathematics I" and theory["section"] == "1CSE01"
    assert two_rooms["room"] == "A901/A902"
    assert no_room["room"] is None


def test_unknown_subject_and_no_teacher(repo):
    slot, = repo.section_slots("1ECE01")
    assert slot["subject"] == "LIB" and slot["subject_name"] is None and slot["faculty"] == []


def test_find_faculty_by_words_exact_name_or_confirmed_spelling(repo):
    assert [f["faculty_id"] for f in repo.find_faculty("asha")] == ["F001", "F003"]
    assert repo.find_faculty("dr asha rao") == [{"faculty_id": "F001", "name": "Dr. Asha Rao"}]
    assert [f["faculty_id"] for f in repo.find_faculty("raao")] == ["F001"]
    assert repo.find_faculty("  ") == [] and repo.find_faculty("zzz") == []


def test_groups_can_be_searched_and_have_a_timetable(repo):
    assert repo.find_faculty("hrd trainer") == [{"faculty_id": "F004", "name": "HRD Trainer"}]
    assert [s["subject"] for s in repo.faculty_slots("F004")] == ["ENG"]
    assert repo.sections_taught("F004") == {"1CSE01"}
    assert repo.section_slots("1CSE01", "Tuesday")[1]["faculty"][0]["name"] == "HRD Trainer"


def test_faculty_slots_and_sections_taught(repo):
    assert [(s["day"], s["subject"]) for s in repo.faculty_slots("F002")] == [("Monday", "PSCL")] * 2
    assert [s["subject"] for s in repo.faculty_slots("F001", "Monday")] == ["PSCL", "PSCL", "MAT"]
    assert repo.sections_taught("F001") == {"1CSE01"}
    assert repo.faculty_slots("F999") == []


def test_there_are_no_accounts_yet(repo):
    assert repo.user("someone@example.edu") is None


def test_reads_the_version_once_and_only_published_paths(db, repo):
    repo.section_slots("1CSE01")
    repo.find_faculty("asha")
    db.reads.clear()
    repo.section_slots("1ECE01")
    repo.sections()
    assert set(db.reads) == {"meta/published"}


def test_never_reads_drafts_or_shared_master_data(db, repo):
    db.docs.update(version(2))
    repo.sections()
    repo.faculty_slots("F001")
    allowed = ("meta/published", "terms/2026-09")
    assert all(p in allowed or p.startswith("terms/2026-09/versions/1") for p in db.reads), db.reads


def test_a_new_publish_and_a_rollback_show_up_without_restart(db, repo):
    assert repo.section_slots("1CSE01")[2]["room"] == "A901"
    newer = version(2)
    newer["terms/2026-09/versions/2/sections/1CSE01"]["classes"] = [cls("MON", [3], "MAT", ("", "B100"))]
    db.docs.update(newer)
    db.docs["meta/published"] = {"termId": "2026-09", "versionNo": 2, "publishedAt": "t2"}
    assert [s["room"] for s in repo.section_slots("1CSE01")] == ["B100"]
    db.docs["meta/published"] = {"termId": "2026-09", "versionNo": 1, "publishedAt": "t3"}
    assert len(repo.section_slots("1CSE01")) == 5


def test_tools_answer_from_firestore(tmp_path, repo):
    settings = Settings(auth_mode="none", data_backend="firestore", log_path=str(tmp_path / "log.jsonl"))

    async def go():
        async with Client(create_server(settings, repository=repo)) as client:
            return await client.call_tool("get_class_details",
                                          {"subject": "PSCL", "section": "1cse01", "batch": "B2"})

    result = anyio.run(go)
    assert not result.is_error
    data = json.loads(result.content[0].text)
    assert data["semester"] == "September 2026"
    assert [c["room"] for c in data["classes"]] == ["A905", "A905"]
    assert data["classes"][0]["faculty"] == [{"name": "Mr. Binu Das", "batch": "B2"}]


def test_backend_is_selectable_and_sqlite_stays_default():
    from saptagiri_mcp.repository import BACKENDS
    assert "firestore" in BACKENDS and Settings().data_backend == "sqlite"
    s = Settings.from_env({"DATA_BACKEND": "firestore", "FIRESTORE_PROJECT": "p"})
    assert (s.firestore_project, s.firestore_database) == ("p", "timetable-agent")
