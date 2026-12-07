"""2nd year: labs that differ by batch, a third batch, Saturday. Made-up data."""
import json

import anyio
import pytest
from mcp import Client

from saptagiri_mcp.config import Settings
from saptagiri_mcp.repository.firestore import FirestoreRepository
from saptagiri_mcp.server import create_server
from test_firestore import cls, database, teach


def lab(day, subject, batch, room):
    """A session that only one batch attends."""
    return {**cls(day, [1], subject, ("", room)), "batch": batch}


def ask(tmp_path, tool, **args):
    db = database()
    db.docs["terms/2026-09/versions/1/sections/3ECE01"] = {
        "programme": "ECE", "periodGridId": "first-year",
        "teaching": [teach("AECL", "F001", "B1"), teach("AECL", "F002", "B2"),
                     teach("DECL", "F003", "B2"), teach("MPCL", "F004", "B3")],
        "classes": [lab("TUE", "AECL", "B1", "A1110"), lab("TUE", "DECL", "B2", "A1105"),
                    lab("TUE", "MPCL", "B3", "A705"), lab("WED", "AECL", "B2", "A1110"),
                    cls("THU", [1], "LIB"), cls("SAT", [1], "MAT", ("", "A803"))]}
    settings = Settings(auth_mode="none", data_backend="firestore", log_path=str(tmp_path / "log.jsonl"))

    async def go():
        async with Client(create_server(settings, repository=FirestoreRepository(db))) as client:
            return await client.call_tool(tool, args)

    result = anyio.run(go)
    assert not result.is_error, result.content[0].text
    return json.loads(result.content[0].text)["classes"]


def brief(classes):
    return [(c["subject"], c.get("room"), [f["name"] for f in c["faculty"]]) for c in classes]


@pytest.mark.parametrize("batch, subject, room, teacher", [
    ("B1", "AECL", "A1110", "Dr. Asha Rao"),
    ("B2", "DECL", "A1105", "Mrs. Asha Nair"),
    ("B3", "MPCL", "A705", "HRD Trainer")])
def test_each_batch_sees_only_its_own_lab(tmp_path, batch, subject, room, teacher):
    classes = ask(tmp_path, "get_section_timetable", section="3ECE01", day="Tuesday", batch=batch)
    assert brief(classes) == [(subject, room, [teacher])]


def test_without_a_batch_every_lab_is_listed_with_its_batch(tmp_path):
    classes = ask(tmp_path, "get_section_timetable", section="3ECE01", day="Tuesday")
    assert [(c["batch"], c["subject"], len(c["faculty"])) for c in classes] == [
        ("B1", "AECL", 1), ("B2", "DECL", 1), ("B3", "MPCL", 1)]


def test_a_class_with_no_batch_is_for_everyone(tmp_path):
    classes = ask(tmp_path, "get_section_timetable", section="3ECE01", day="Thursday", batch="B3")
    assert brief(classes) == [("LIB", None, [])]


def test_a_teacher_gets_only_the_sessions_of_their_batch(tmp_path):
    classes = ask(tmp_path, "get_faculty_timetable", faculty_name="Dr. Asha Rao")
    assert [c["day"] for c in classes if c["section"] == "3ECE01"] == ["Tuesday"]


def test_saturday_classes_can_be_asked_for(tmp_path):
    classes = ask(tmp_path, "get_section_timetable", section="3ECE01", day="sat")
    assert brief(classes) == [("MAT", "A803", [])]


def test_b3_is_never_given_another_batchs_room(tmp_path):
    classes = ask(tmp_path, "get_class_details", section="1CSE01", subject="PSCL", batch="B3")
    assert classes and all("room" not in c for c in classes)
