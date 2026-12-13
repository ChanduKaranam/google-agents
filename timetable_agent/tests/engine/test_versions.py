"""The version store on its own (in-memory database): term IDs, finding, publishing rules and reading imported versions."""
from timetable_builder.storage import versions
from timetable_builder.storage.docs import MemoryDocs

SCOPE = {"academic_year": "2026-27", "year": 1, "semester": 1, "branches": ["CSE"]}


def test_the_term_is_the_semester_start():
    assert versions.term_id(SCOPE) == "2026-09"
    assert versions.term_id({**SCOPE, "semester": 2}) == "2027-02"
    assert versions.term_id({**SCOPE, "semester": 3}) == "2026-09"


def test_find_tells_draft_published_and_which_branches_are_in_it():
    docs = MemoryDocs()
    assert versions.find(docs, SCOPE) == {"term": "2026-09", "draft": None, "published": None, "open": None, "branches": [], "others": []}
    docs.set("terms/2026-09/versions/3", {"status": "published"})
    docs.set("terms/2026-09/versions/3/sections/1CSE01", {"programme": "CSE", "year": 1, "semester": 1})
    docs.set("terms/2026-09/versions/3/sections/1ECE01", {"programme": "ECE", "year": 1, "semester": 1})
    docs.set("terms/2026-09/versions/3/sections/3CSE01", {"programme": "CSE", "year": 2, "semester": 3})
    docs.set("meta/published", {"termId": "2026-09", "versionNo": 3})
    found = versions.find(docs, SCOPE)
    assert (found["published"], found["draft"], found["open"], found["branches"], found["others"]) == (3, None, 3, ["CSE"], ["CSE", "ECE"])
    docs.set("terms/2026-09/versions/4", {"status": "draft"})
    assert versions.find(docs, SCOPE)["open"] == 4


def test_a_new_draft_copies_the_published_version_and_replaces_only_the_scope():
    docs = MemoryDocs()
    docs.set("terms/2026-09", {"label": "September 2026", "lastVersionNo": 3})
    docs.set("terms/2026-09/versions/3", {"status": "published"})
    docs.set("terms/2026-09/versions/3/sections/1CSE01", {"programme": "CSE", "year": 1, "semester": 1, "classes": ["old"]})
    docs.set("terms/2026-09/versions/3/sections/1CSE02", {"programme": "CSE", "year": 1, "semester": 1, "classes": ["old"]})
    docs.set("terms/2026-09/versions/3/sections/1ECE01", {"programme": "ECE", "year": 1, "semester": 1, "classes": ["ece"]})
    docs.set("terms/2026-09/versions/3/rooms/A901", {"type": "classroom"})
    docs.set("meta/published", {"termId": "2026-09", "versionNo": 3})
    number = versions.save_draft(docs, SCOPE, {"1CSE01": {"programme": "CSE", "year": 1, "semester": 1, "classes": ["new"]}},
                                 {}, {}, {"blockingIssues": 0})
    assert number == 4 and docs.get("terms/2026-09")["lastVersionNo"] == 4
    assert [n for n, _ in docs.list("terms/2026-09/versions/4/sections")] == ["1CSE01", "1ECE01"]  # 1CSE02 is gone from CSE
    assert docs.get("terms/2026-09/versions/4/sections/1CSE01")["classes"] == ["new"]
    assert docs.get("terms/2026-09/versions/4/sections/1ECE01")["classes"] == ["ece"]
    assert docs.get("terms/2026-09/versions/4/rooms/A901") == {"type": "classroom"}
    assert docs.get("terms/2026-09/versions/3/sections/1CSE01")["classes"] == ["old"]  # the published one never changes


def test_publishing_refuses_an_outdated_draft_or_one_with_blocking_problems():
    docs = MemoryDocs()
    docs.set("terms/2026-09/versions/4", {"status": "draft", "basedOn": {"termId": "2026-09", "versionNo": 2}, "counts": {}})
    docs.set("meta/published", {"termId": "2026-09", "versionNo": 3})
    assert "version 3 is published now" in versions.publish(docs, SCOPE, 4)["error"]
    docs.set("terms/2026-09/versions/5", {"status": "draft", "basedOn": {"termId": "2026-09", "versionNo": 3},
                                          "counts": {"blockingIssues": 2}})
    assert "problems" in versions.publish(docs, SCOPE, 5)["error"]
    assert "not a draft" in versions.publish(docs, SCOPE, 3)["error"]
    assert docs.get("meta/published")["versionNo"] == 3


def test_an_imported_version_is_read_back_into_the_agents_form():
    docs = MemoryDocs()
    base = "terms/2026-09/versions/3"
    docs.set(f"{base}/subjects/MAT", {"name": "Maths", "type": "theory"})
    docs.set(f"{base}/subjects/PSCL", {"name": "C programming", "type": "lab"})
    docs.set(f"{base}/subjects/LIB", {"name": "Library", "type": "activity"})
    docs.set(f"{base}/faculty/F1", {"fullName": "Sample Teacher", "department": "CSE"})
    docs.set(f"{base}/rooms/A901", {"type": "classroom"})
    docs.set(f"{base}/periodGrids/first-year", {"years": [1], "days": ["MON", "TUE", "WED", "THU", "FRI"],
                                                "periods": [{"no": 1, "start": "08:30", "end": "09:30"}, {"no": 2, "start": "09:30", "end": "10:30"}]})
    docs.set(f"{base}/sections/1CSE01", {
        "programme": "CSE", "year": 1, "semester": 1, "batches": ["B1", "B2"],
        "teaching": [{"subjectId": "MAT", "batch": "", "facultyId": "F1"}],
        "classes": [{"day": "MON", "periods": [1], "start": "08:30", "end": "09:30", "subjectId": "MAT", "rooms": [{"batch": "", "roomId": "A901"}]},
                    {"day": "WED", "periods": [1], "start": "08:30", "end": "09:30", "subjectId": "LIB", "rooms": []},
                    {"day": "TUE", "periods": [1, 2], "start": "08:30", "end": "10:30", "subjectId": "PSCL",
                     "rooms": [{"batch": "B1", "roomId": "L1"}, {"batch": "B2", "roomId": "L2"}]}]})
    loaded = versions.load(docs, SCOPE, 3)
    assert loaded["agent"] == {} and loaded["branches"] == ["CSE"]
    inputs, week = loaded["imported"]["inputs"], loaded["imported"]["timetable"]["1CSE01"]
    assert [(s["name"], s["periods_per_week"], s["type"]) for s in inputs["subjects"]] == [("Library", 1, "activity"), ("Maths", 1, "theory"), ("C programming lab", 2, "lab")]
    assert inputs["faculty"][0]["faculty_id"] == "F1" and inputs["faculty"][0]["theory_subjects"] == ["MAT"]
    assert [t["period"] for t in inputs["time_grid"]] == ["P1", "P2"] and inputs["time_grid"][0]["working_days"] == "Mon-Fri"
    assert inputs["labs"] == [{"lab_name": "C programming lab", "short_name": "C programming lab", "programme": "CSE",
                               "rooms": ["L1", "L2"], "source": {"file": "database", "sheet": None, "row": None}}]
    assert inputs["sections"][0]["lab_batches"] == 2  # its lab had a room for each of 2 batches
    assert week["classes"][1]["type"] == "activity" and week["classes"][2]["day"] == "Tue" and week["classes"][2]["rooms"] == [{"roomId": "L1", "batch": "B1"}, {"roomId": "L2", "batch": "B2"}]


def test_an_imported_lab_in_one_room_is_one_batch():
    docs = MemoryDocs()
    base = "terms/2026-09/versions/3"
    docs.set(f"{base}/subjects/GL", {"name": "Graphics", "type": "lab"})
    docs.set(f"{base}/sections/1CSE01", {"programme": "CSE", "year": 1, "semester": 1, "batches": ["B1", "B2"], "classes": [
        {"day": "FRI", "periods": [3, 4], "start": "10:45", "end": "12:45", "subjectId": "GL", "rooms": [{"batch": "", "roomId": "A1207"}]}]})
    docs.set(f"{base}/subjects/CL", {"name": "C", "type": "lab"})
    section = docs.get(f"{base}/sections/1CSE01")
    section["classes"].append({"day": "MON", "periods": [1, 2], "start": "08:30", "end": "10:30", "subjectId": "CL",
                               "rooms": [{"batch": "B1", "roomId": "L1"}, {"batch": "B2", "roomId": "L2"}]})
    docs.set(f"{base}/sections/1CSE01", section)
    row = versions.load(docs, SCOPE, 3)["imported"]["inputs"]["sections"][0]
    assert row["lab_batches_of"] == {"graphics lab": 1, "c lab": 2}
    from timetable_builder.engine.scheduling.lab_room_placer import LabRooms
    rooms = LabRooms({"rooms": [], "labs": []}, {})
    assert (rooms.need(row, "Graphics lab"), rooms.need(row, "C lab")) == (1, 2)
