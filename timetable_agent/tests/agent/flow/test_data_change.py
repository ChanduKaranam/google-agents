"""Changes asked for in words (the AI reads them, the program checks them, the coordinator saves them) and questions."""
import json

import pytest

pytest.importorskip("google.adk")

from timetable_builder.agent import callbacks  # noqa: E402
from timetable_builder.agent import models  # noqa: E402
from timetable_builder.agent import state as agent_state  # noqa: E402
from timetable_builder.agent import tools as agent_tools  # noqa: E402
from timetable_builder.agent.data_change import look_up, read_changes  # noqa: E402
from timetable_builder.engine.data import combine_inputs  # noqa: E402

from support.agent import a2ui_messages  # noqa: E402
from support.flow import comps_of, ready, turn  # noqa: E402

DATA = {"rooms": [{"room": "A101", "type": "classroom", "seats": 60}, {"room": "L1", "type": "lab"}, {"room": "L2", "type": "Lab", "seats": 20}],
        "sections": [{"section": "1CSE01", "programme": "CSE", "students": 60}]}


def test_the_program_checks_each_change_the_ai_gives():
    shown, sheets, problems = read_changes(DATA, {"changes": [
        {"sheet": "rooms", "where": {"type": "lab"}, "set": {"seats": 30}},
        {"sheet": "sections", "where": {"section": "1cse01"}, "set": {"students": "72"}},
        {"sheet": "rooms", "where": {"room": "Z9"}, "set": {"seats": 10}},       # no such room
        {"sheet": "rooms", "where": {"room": "A101"}, "set": {"colour": "red"}},  # no such column
        {"sheet": "rooms", "where": {"room": "A101"}, "set": {"seats": "many"}},  # not a number
        {"sheet": "rooms", "add": {"room": "L3", "type": "lab", "seats": 30}},
        {"sheet": "timetable", "set": {"x": 1}}]})
    assert [(r["row"], r["column"], r["now"], r["new"]) for r in shown] == [
        ("L1", "seats", "(blank)", "30"), ("L2", "seats", "20", "30"), ("1CSE01", "students", "60", "72"), ("L3", "new row", "", "added")]
    assert [r.get("seats") for r in sheets["rooms"]] == [60, 30, 30, 30] and sheets["sections"][0]["students"] == 72
    assert len(problems) == 4 and "no rooms row has room Z9" in problems and "rooms has no colour column" in problems
    assert DATA["rooms"][1].get("seats") is None  # the data itself is not touched


LABS = [{"programme": "CSE", "lab_name": "C lab", "rooms": ["L1"]}, {"programme": "ECE", "lab_name": "C lab", "rooms": ["L1", "L2"]}]


def test_each_room_change_says_which_labs_the_room_is_for():
    data = {**DATA, "rooms": DATA["rooms"] + [{"room": "L9", "type": "lab"}], "labs": LABS + [{"programme": "CSE", "lab_name": "C lab", "rooms": ["L1", "L1"]}]}  # the same lab twice is said once
    shown, _, _ = read_changes(data, {"changes": [
        {"sheet": "rooms", "where": {"room": "A101"}, "set": {"seats": 70}},
        {"sheet": "rooms", "where": {"room": "L1"}, "set": {"seats": 30}},
        {"sheet": "rooms", "where": {"room": "L2"}, "set": {"seats": 30}},
        {"sheet": "rooms", "where": {"room": "L9"}, "set": {"seats": 30}},
        {"sheet": "rooms", "add": {"room": "L5", "type": "lab", "seats": 30}},
        {"sheet": "sections", "where": {"section": "1CSE01"}, "set": {"students": 72}}]})
    used = {r["row"]: r["for"] for r in shown}
    assert used["A101"] == "Classroom" and used["L1"] == "CSE · C lab, ECE · C lab" and used["L2"] == "ECE · C lab"
    assert used["L9"] == "No lab uses it" and used["L5"] == "No lab uses it" and used["1CSE01"] == ""


def test_the_change_screen_has_a_for_column_with_the_labs(screen_on, monkeypatch):
    context = ready(count="1")
    context.state["inputs"] = combine_inputs.replace_kinds(context.state["inputs"], {"rooms": DATA["rooms"], "labs": LABS}, "file")
    agent_state.save_all(context.state)
    monkeypatch.setattr(models, "understand", lambda prompt: json.dumps(
        {"changes": [{"sheet": "rooms", "where": {"type": "lab"}, "set": {"seats": 30}}], "unclear": ""}))
    agent_tools.change_data("keep 30 seats for all labs", context)
    table = next(c for c in comps_of(a2ui_messages(callbacks.draw_screen(context))) if c["component"] == "DataTable")
    assert [c["header"] for c in table["columns"]] == ["Sheet", "Row", "For", "Column", "Now", "New"]
    assert [(r["row"], r["for"]) for r in table["rows"]] == [("L1", "CSE · C lab, ECE · C lab"), ("L2", "ECE · C lab")]


def test_a_change_in_words_is_shown_and_saved_only_on_save(screen_on, monkeypatch):
    context = ready(count="1")
    data = agent_state.data_of(context.state)
    context.state["inputs"] = combine_inputs.replace_kinds(context.state["inputs"], {"rooms": DATA["rooms"]}, "file")
    agent_state.save_all(context.state)
    asked = []
    monkeypatch.setattr(models, "understand", lambda prompt: asked.append(prompt) or json.dumps(
        {"changes": [{"sheet": "rooms", "where": {"type": "lab"}, "set": {"seats": 30}}], "unclear": ""}))
    result = agent_tools.change_data("keep 30 seats for all labs", context)
    assert result == {"ok": True, "changes": 2, "problems": [], "unclear": ""} and "{room=L1, type=lab" in asked[0]
    panel = callbacks.draw_screen(context)
    table = next(c for c in comps_of(a2ui_messages(panel)) if c["component"] == "DataTable")
    assert [(r["row"], r["new"]) for r in table["rows"]] == [("L1", "30"), ("L2", "30")]
    assert [r.get("seats") for r in agent_state.data_of(context.state)["rooms"]] == [60, None, 20]  # not yet
    turn(context, "change_save", {})
    assert [r.get("seats") for r in agent_state.data_of(context.state)["rooms"]] == [60, 30, 30]
    agent_tools.change_data("keep 30 seats for all labs", context)
    turn(context, "change_cancel", {})
    assert context.state["pending_change"] is None and data is not None


def test_a_request_that_is_not_a_change_saves_nothing_and_says_why(screen_on, monkeypatch):
    context = ready(count="1")
    monkeypatch.setattr(models, "understand", lambda prompt: '{"changes": [], "unclear": "Two teachers for one lab is not in the data."}')
    result = agent_tools.change_data("give each lab batch its own teacher", context)
    assert result["ok"] is False and "not in the data" in result["unclear"] and not context.state.get("pending_change")
    monkeypatch.setattr(models, "understand", lambda prompt: "not json")
    assert agent_tools.change_data("x", context)["ok"] is False


def test_look_up_finds_the_section_room_and_problems_a_question_names(screen_on):
    context = ready(count="1")
    lab = {"subjectId": "C lab", "type": "lab", "day": "Mon", "start": "08:30", "end": "10:30", "periods": [1, 2],
           "rooms": [{"roomId": "L1", "batch": "B1"}, {"roomId": "L2", "batch": "B2"}]}
    context.state["flow_timetable"] = {"1CSE01": {"classes": [lab], "teaching": []}}
    context.state["inputs"] = combine_inputs.replace_kinds(context.state["inputs"], {"rooms": DATA["rooms"]}, "file")
    agent_state.save_all(context.state)
    facts = look_up(context.state, "where is L1 used, and what does 1cse01 have on monday?")
    assert facts["rooms"]["L1"]["used"] == ["Mon P1–P2 1CSE01 C lab (B1)"]
    assert "C lab" in facts["sections"]["1CSE01"]["week"] and "L1" not in facts.get("sections", {})
    assert "names you can ask about" in look_up(context.state, "hello")


def test_a_new_row_may_leave_out_what_was_not_said():
    """The AI writes the columns nobody mentioned as null (seen live on 13 Dec 2026)."""
    shown, sheets, problems = read_changes({"subjects": []}, {"changes": [{"sheet": "subjects", "add": {
        "programme": "EEE", "name": "Yoga", "type": "theory", "periods_per_week": 1, "subject_code": "YOG", "short_name": None, "block_periods": None}}]})
    assert not problems and shown[0]["new"] == "added" and "block_periods" not in sheets["subjects"][0]


def test_a_change_that_is_already_so_is_said(screen_on, monkeypatch):
    context = ready(count="1")
    monkeypatch.setattr(models, "understand", lambda prompt: json.dumps({"changes": [
        {"sheet": "sections", "where": {"section": "1CSE01"}, "set": {"students": 60}}], "unclear": ""}))
    result = agent_tools.change_data("1CSE01 has 60 students", context)
    assert not result["ok"] and "already like that" in result["unclear"]
