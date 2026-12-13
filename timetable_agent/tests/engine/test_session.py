"""The session functions (timetable_builder.engine.session): reading files, doubts, status and reports."""
import json

import pytest

from timetable_builder.engine.data.data_check import check
from timetable_builder.engine.session import answer_doubt, make_reports, new_state, read_file, resolve_conflict, show_data, status

from support.data import NoAI, full_data
from support.fixture_files import write_converted_file


@pytest.fixture
def book(tmp_path):
    def make(data=None, name="data.xlsx"):
        return write_converted_file(str(tmp_path / name), data or full_data())
    return make


def loaded(book, data=None):
    state = new_state()
    result = read_file(state, book(data), NoAI())
    assert result["ok"], result
    return state


# --- stage 0: collect the data ---------------------------------------------------------------------------------------

def test_a_new_session_says_what_is_missing():
    s = status(new_state())
    assert "faculty" in s["missing"] and s["checklist"]


def test_a_file_in_our_layout_is_read_without_asking_the_ai(book):
    state = new_state()
    result = read_file(state, book(), NoAI())
    assert result["ok"] and result["asked"] == 0 and result["added"]["faculty"] == 7 and result["missing"] == []


def test_a_missing_file_is_an_error_not_a_crash():
    result = read_file(new_state(), "/no/such/file.xlsx", NoAI())
    assert result["ok"] is False and "file" in result["error"]


def test_show_data_gives_counts_conflicts_and_the_next_doubts(book):
    shown = show_data(loaded(book))
    assert shown["received"]["faculty"] == 7 and shown["conflicts"] == [] and shown["doubts"]["blocks"] == 0


def test_two_files_that_disagree_give_a_conflict_the_coordinator_settles(book):
    state = loaded(book)
    other = full_data()
    other["faculty"][0]["designation"] = "Lecturer"
    read_file(state, book(other, "second.xlsx"), NoAI())
    [conflict] = show_data(state)["conflicts"]
    assert (conflict["sheet"], conflict["key"]) == ("faculty", "designation")
    assert resolve_conflict(state, "faculty", conflict["who"], "designation", "Professor")["ok"]
    assert show_data(state)["conflicts"] == []


def test_a_blocking_doubt_can_be_answered(book):
    data = full_data()
    for row in data["subjects"]:
        row["block_periods"] = None
    state = loaded(book, data)
    shown = show_data(state)
    assert shown["doubts"]["blocks"] == 1
    [doubt] = shown["next_questions"]
    result = answer_doubt(state, doubt["id"], {"type": "fill_column", "value": 1})
    assert result["ok"] and show_data(state)["doubts"]["blocks"] == 0


def test_a_doubt_can_be_ignored_only_with_a_reason(book):
    data = full_data()
    data["faculty"][0]["theory_hours"] = 0
    state = loaded(book, data)
    doubt = next(d for d in check(state["inputs"]["data"]) if "ignore" in d["accepts"])
    assert answer_doubt(state, doubt["id"], {"type": "ignore"})["ok"] is False
    assert answer_doubt(state, doubt["id"], {"type": "ignore", "reason": "on leave"})["ok"] is True
    assert doubt["id"] not in {d["id"] for d in show_data(state)["next_questions"]}


def test_an_unknown_doubt_is_an_error(book):
    assert answer_doubt(loaded(book), "nope", {"type": "ignore", "reason": "x"})["ok"] is False


# --- stage gating ------------------------------------------------------------------------------------------------------

# --- stage 1 and 2: placing ------------------------------------------------------------------------------------------------

# --- stage 3: problems and fixes -------------------------------------------------------------------------------------------

# --- going back, finishing and saving ---------------------------------------------------------------------------------------

def test_the_ai_function_is_used_only_for_files_the_program_cannot_read(book, tmp_path):
    import openpyxl
    path = tmp_path / "messy.xlsx"
    book_ = openpyxl.Workbook()
    book_.active.append(["Maths list"])
    book_.active.append(["Teacher", "Post", "Theory hrs", "Lab hrs"])
    book_.active.append(["Dr. C. Other", "Professor", 9, 3])
    book_.save(path)
    calls = []

    def ask(prompt):
        calls.append(prompt)
        return json.dumps({"kind": "faculty", "rows": [{"row": 3, "cells": {"name": "A3", "designation": "B3", "theory_hours": "C3", "lab_hours": "D3"}}],
                           "skipped": [{"row": 1, "reason": "title"}, {"row": 2, "reason": "header"}]})
    state = new_state()
    result = read_file(state, str(path), ask)
    assert result["ok"] and result["asked"] == 1 and len(calls) == 1 and result["added"] == {"faculty": 1}


# --- the grid, approving single sections, changing and redoing (TB-11) ------------------------------------------------

def free_period(state, section):
    busy = {(c["day"], p) for c in state["timetable"][section]["classes"] for p in c["periods"]}
    starts = {1: "08:30", 3: "10:45", 5: "13:45"}
    return next((day, starts[p]) for day in ("Mon", "Tue", "Wed", "Thu", "Fri") for p in (1, 3, 5) if (day, p) not in busy)


def a_mat(state, section):
    return next(c for c in state["timetable"][section]["classes"] if c["subjectId"] == "MAT")


# --- reports (TB-12) --------------------------------------------------------------------------------------------------

def test_reports_are_written_to_a_file_for_the_chosen_kind(book, tmp_path):
    import openpyxl
    from support.data import built
    state = loaded(book)
    _, week = built()
    assert not make_reports(state, {}, "class")["ok"]
    out = make_reports(state, week, "class", ["1CSE01"], {"school": "S"}, str(tmp_path))
    assert out["ok"] and out["file"].endswith(".xlsx") and openpyxl.load_workbook(out["path"]).sheetnames == ["1CSE01"]
    assert make_reports(state, week, "master", None, None, str(tmp_path))["ok"] and make_reports(state, week, "faculty", ["T001"], None, str(tmp_path))["ok"]


def test_reports_need_a_timetable_and_a_known_kind_and_name(book, tmp_path):
    from support.data import built
    state, (_, week) = loaded(book), built()
    assert make_reports(state, {}, "class", None, None, str(tmp_path))["ok"] is False
    assert make_reports(state, week, "weekly", None, None, str(tmp_path))["ok"] is False
    assert make_reports(state, week, "class", ["zzz"], None, str(tmp_path))["ok"] is False
