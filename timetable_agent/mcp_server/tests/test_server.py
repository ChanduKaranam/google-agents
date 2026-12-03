"""Runs against the temporary database. A new adapter should pass the same tests
(point BACKEND settings at a copy of the same data)."""
import json
import time

import anyio
import pytest
from mcp import Client

from saptagiri_mcp.auth import GoogleTokenVerifier
from saptagiri_mcp.config import ROOT, Settings
from saptagiri_mcp.loader import split_faculty, split_rooms
from saptagiri_mcp.repository import create_repository
from saptagiri_mcp.server import create_server

STUDENT, FACULTY, COORD = "student.cse@example.edu", "faculty.demo@example.edu", "coordinator.demo@example.edu"
pytestmark = pytest.mark.skipif(not (ROOT / "data" / "timetable.db").exists(), reason="build the database first")


def call(email, tool, tmp_path, args=None, **extra):
    settings = Settings(dev_user_email=email, log_path=str(tmp_path / "log.jsonl"), **extra)

    async def go():
        async with Client(create_server(settings)) as client:
            return await client.call_tool(tool, args or {})

    result = anyio.run(go)
    text = result.content[0].text
    return result.is_error, (text if result.is_error else json.loads(text))


def test_whole_dataset_loaded():
    repo = create_repository(Settings())
    sections = repo.sections()
    assert len(sections) == 75
    assert sum(len(repo.section_slots(s["code"])) for s in sections) == 2176
    assert {s["programme"] for s in sections} == {"CSE", "ECE", "EEE", "AIML", "AIDS", "DAS"}


def test_student_sees_own_week_with_own_batch(tmp_path):
    error, data = call(STUDENT, "get_my_timetable", tmp_path)
    assert not error and data["section"] == "1CSE01" and len(data["classes"]) == 30
    labs = [c for c in data["classes"] if c["subject"] == "PHYL"]
    assert labs and all(c["room"] == "A1008" for c in labs)
    assert all(f.get("batch") == "B1" for c in labs for f in c["faculty"])


def test_day_filter(tmp_path):
    error, data = call(STUDENT, "get_my_timetable", tmp_path, {"day": "mon"})
    assert not error and {c["day"] for c in data["classes"]} == {"Monday"} and len(data["classes"]) == 7


def test_student_cannot_see_other_section_or_faculty(tmp_path):
    assert call(STUDENT, "get_section_timetable", tmp_path, {"section": "1CSE05"})[0]
    assert call(STUDENT, "get_faculty_timetable", tmp_path, {"faculty_name": "kumar"})[0]
    assert call(STUDENT, "get_class_details", tmp_path, {"subject": "MAT", "section": "1CSE05"})[0]
    assert not call(STUDENT, "get_section_timetable", tmp_path, {"section": "1CSE05"}, student_scope="all")[0]


def test_unregistered_user_sees_sections_not_faculty(tmp_path):
    # Signed in but not on the roster (TICKET-001): ask by section, never see faculty timetables.
    stranger = "stranger@example.edu"
    error, data = call(stranger, "whoami", tmp_path)
    assert not error and data["role"] == "unregistered"
    assert not call(stranger, "get_section_timetable", tmp_path, {"section": "1CSE05"})[0]
    assert not call(stranger, "get_class_details", tmp_path, {"subject": "MAT", "section": "1CSE05"})[0]
    error, text = call(stranger, "get_faculty_timetable", tmp_path, {"faculty_name": "kumar"})
    assert error and "registered accounts" in text
    error, text = call(stranger, "get_my_timetable", tmp_path)
    assert error and "section and lab batch" in text


def test_empty_email_is_still_refused(tmp_path):
    assert call("", "whoami", tmp_path)[0]


def test_faculty_own_timetable_and_scope(tmp_path):
    error, data = call(FACULTY, "get_my_timetable", tmp_path)
    assert not error and data["classes"]
    own = {c["section"] for c in data["classes"]}
    assert "1CSE01" in own
    other = next(s["code"] for s in create_repository(Settings()).sections() if s["code"] not in own)
    assert call(FACULTY, "get_section_timetable", tmp_path, {"section": other})[0]


def test_coordinator_ambiguous_name_and_bad_input(tmp_path):
    error, data = call(COORD, "get_faculty_timetable", tmp_path, {"faculty_name": "kumar"})
    assert not error and data["ambiguous"]
    assert call(COORD, "get_section_timetable", tmp_path, {"section": "9XYZ99"})[0]
    assert call(COORD, "get_section_timetable", tmp_path, {"section": "1CSE01", "day": "Sunday"})[0]


def test_limited_users_never_get_a_list_of_names(tmp_path):
    for email in (STUDENT, FACULTY):
        error, text = call(email, "get_faculty_timetable", tmp_path, {"faculty_name": "kumar"})
        assert error and "Dr" not in text and "Mr" not in text
    own = create_repository(Settings()).user(FACULTY)["faculty_name"]
    assert not call(FACULTY, "get_faculty_timetable", tmp_path, {"faculty_name": own})[0]


def test_every_call_is_logged(tmp_path):
    call(STUDENT, "get_section_timetable", tmp_path, {"section": "1CSE05"})
    entry = json.loads((tmp_path / "log.jsonl").read_text().splitlines()[-1])
    assert entry["outcome"] == "denied" and entry["user"] == STUDENT


def test_tools_are_read_only_and_take_no_identity():
    async def go():
        async with Client(create_server(Settings())) as client:
            return (await client.list_tools()).tools

    tools = anyio.run(go)
    assert len(tools) == 6
    for t in tools:
        assert t.annotations.read_only_hint
        assert not {"email", "user", "role"} & set(t.input_schema.get("properties", {}))


def test_google_token_checks():
    good = {"aud": "client-1", "email": "a@example.edu", "email_verified": "true", "exp": time.time() + 600}
    verify = lambda info: anyio.run(GoogleTokenVerifier("client-1", fetch=lambda _: info).verify_token, "t")
    assert verify(good).subject == "a@example.edu"
    assert verify({**good, "aud": "someone-else"}) is None
    assert verify({**good, "email_verified": "false"}) is None
    assert verify({**good, "exp": time.time() - 5}) is None


def test_dev_mode_refuses_public_address():
    with pytest.raises(ValueError):
        Settings.from_env({"HOST": "0.0.0.0"})


def test_text_parsing():
    assert split_faculty("B1- Ms.Asha K / B2 - Dr. Ravi M")[0] == [("B1", "Ms. Asha K"), ("B2", "Dr. Ravi M")]
    assert split_rooms("R.No:A-1008/B1 &A-1020 B2", True) == (None, "A1008", "A1020")
