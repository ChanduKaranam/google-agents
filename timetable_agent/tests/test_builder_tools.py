import copy
import json

import pytest

from builder.builder_tools import (answer_doubt, apply_fix, approve_sections, approve_stage, assign_rooms, auto_fix_all, finish, go_back, list_problems, move_class, redo_sections, show_grid, unapprove_sections,
                                   load_progress, new_state, place_labs, place_theory, read_file, resolve_conflict, save_progress,
                                   show_data, status, suggest_fixes, teacher_table)
from builder.converted_file_writer import write_converted_file
from builder.data_check import check
from test_theory_placer import GRID


def teacher(fid, name, theory, lab=None, **more):
    row = {"faculty_id": fid, "name": name, "department": "CSE", "designation": "Professor", "theory_subjects": theory, "lab_subjects": lab or [],
           "theory_hours": 12, "lab_hours": 4 if lab else 0, "max_hours_per_day": 4}
    return {**row, **more}


def subject(code, short, kind="theory", ppw=4, block=1):
    return {"programme": "CSE", "semester": 1, "subject_code": code, "short_name": short, "name": short, "type": kind, "periods_per_week": ppw, "block_periods": block}


def full_data(sections=2):
    return {
        "faculty": [teacher("T001", "Dr. A. One", ["PH1"]), teacher("T002", "Dr. B. Two", ["PH1"]), teacher("T003", "Dr. C. Three", ["MA1"]),
                    teacher("T004", "Dr. D. Four", ["MA1"]), teacher("T005", "Dr. E. Five", ["EN1"]),
                    teacher("T006", "Dr. F. Six", ["PH1"], ["PL1"], theory_hours=0), teacher("T007", "Dr. G. Seven", ["PH1"], ["PL1"], theory_hours=0)],
        "subjects": [subject("PH1", "PHY"), subject("MA1", "MAT"), subject("EN1", "ENG", ppw=2, block=2), subject("LB1", "LIB", "activity", ppw=1),
                     subject("PL1", "PHYL", "lab", ppw=2, block=2)],
        "sections": [{"section": f"1CSE0{n}", "programme": "CSE", "year": 1, "semester": 1, "students": 60, "lab_batches": 2} for n in range(1, sections + 1)],
        "rooms": [{"room": f"A10{n}", "type": "class", "department": "CSE", "seats": 60} for n in range(1, sections + 1)]
                 + [{"room": "L1", "type": "lab", "department": "CSE", "seats": 30}, {"room": "L2", "type": "lab", "department": "CSE", "seats": 30}],
        "labs": [{"lab_name": "Physics lab", "short_name": "PHYL", "programme": "CSE", "rooms": ["L1", "L2"], "batch_limit": 30}],
        "time_grid": [{"year": 1, "working_days": "Mon-Fri", "period": r["period"], "start": r["start"], "end": r["end"]} for r in GRID],
    }


class NoAI:
    def __call__(self, prompt):
        raise AssertionError("the AI should not be asked")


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


def to_stage(state, stage):
    steps = [lambda: approve_stage(state), lambda: (place_labs(state), place_theory(state), approve_stage(state)),
             lambda: (assign_rooms(state), approve_stage(state)), lambda: (approve_sections(state), approve_stage(state))]
    for step in steps[:stage]:
        step()
    return state


# --- stage 0: collect the data ---------------------------------------------------------------------------------------

def test_a_new_session_starts_at_stage_0_and_says_what_is_missing():
    s = status(new_state())
    assert s["stage"] == 0 and s["name"] == "Collect data" and "faculty" in s["missing"] and s["next"]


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
    assert approve_stage(state)["ok"] is False
    assert resolve_conflict(state, "faculty", conflict["who"], "designation", "Professor")["ok"]
    assert show_data(state)["conflicts"] == []


def test_a_blocking_doubt_can_be_answered_and_then_the_stage_can_be_approved(book):
    data = full_data()
    for row in data["subjects"]:
        row["block_periods"] = None
    state = loaded(book, data)
    shown = show_data(state)
    assert shown["doubts"]["blocks"] == 1 and approve_stage(state)["ok"] is False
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


def test_stage_0_cannot_be_approved_while_a_kind_of_data_is_missing(book):
    data = full_data()
    del data["labs"]
    state = loaded(book, data)
    result = approve_stage(state)
    assert result["ok"] is False and "labs" in result["message"] and status(state)["stage"] == 0


def test_approving_stage_0_opens_stage_1_and_freezes_the_data(book):
    state = loaded(book)
    result = approve_stage(state)
    assert result["ok"] and status(state)["stage"] == 1 and state["data"]["faculty"][0]["name"] == "Dr. A. One"
    assert read_file(state, book(), NoAI())["ok"] is False


# --- stage gating ------------------------------------------------------------------------------------------------------

def test_tools_refuse_to_run_before_their_stage(book):
    state = loaded(book)
    for call in (place_labs, place_theory, assign_rooms, teacher_table, list_problems):
        result = call(state)
        assert result["ok"] is False and "stage" in result["error"], call.__name__


def test_theory_needs_the_labs_first(book):
    state = to_stage(loaded(book), 1)
    assert place_theory(state)["ok"] is False and "labs" in place_theory(state)["error"]


def test_a_stage_cannot_be_approved_before_its_work_is_done(book):
    state = to_stage(loaded(book), 1)
    assert approve_stage(state)["ok"] is False
    place_labs(state)
    assert approve_stage(state)["ok"] is False  # theory still to do


# --- stage 1 and 2: placing ------------------------------------------------------------------------------------------------

def test_labs_are_placed_and_reported(book):
    state = to_stage(loaded(book), 1)
    result = place_labs(state)
    assert result["ok"] and result["placed"]["1CSE01"] == 1 and result["unplaced"] == 0
    assert state["timetable"]["1CSE01"]["classes"][0]["subjectId"] == "PHYL"


def test_theory_is_placed_around_the_labs(book):
    state = to_stage(loaded(book), 1)
    place_labs(state)
    result = place_theory(state)
    assert result["ok"] and result["unplaced"] == 0 and result["problems"] == 0
    assert sum(len(c["periods"]) for c in state["timetable"]["1CSE01"]["classes"]) == 2 + 4 + 4 + 2 + 1


def test_rooms_are_given_and_the_teacher_table_is_shown(book):
    state = to_stage(loaded(book), 1)
    place_labs(state), place_theory(state), approve_stage(state)
    result = assign_rooms(state)
    assert result["ok"] and result["unplaced"] == 0 and result["homes"] == {"1CSE01": "A101", "1CSE02": "A102"}
    table = teacher_table(state)
    assert table["ok"] and len(table["teachers"]) == 7 and table["flagged"] == [] and table["without_teacher"] == []


def test_stages_must_be_approved_in_order_to_reach_stage_3_and_4(book):
    state = to_stage(loaded(book), 3)
    assert status(state)["stage"] == 3
    assert list_problems(state) == {"ok": True, "unplaced": [], "problems": [], "flags": []}
    assert approve_sections(state)["ok"] and approve_stage(state)["ok"] and status(state)["stage"] == 4


# --- stage 3: problems and fixes -------------------------------------------------------------------------------------------

def stuck(book):
    data = full_data(sections=3)
    data["faculty"] = [f for f in data["faculty"] if f["faculty_id"] != "T002"]  # one PHY teacher with 12 hours: 3 sections need 12
    data["faculty"][0]["theory_hours"] = 8
    for f in data["faculty"][-2:]:
        f["lab_hours"] = 8  # three sections need 12 lab hours
    state = to_stage(loaded(book, data), 1)
    place_labs(state), place_theory(state), approve_stage(state), assign_rooms(state), approve_stage(state)
    return state


def test_problems_are_listed_with_numbers(book):
    state = stuck(book)
    problems = list_problems(state)
    assert problems["ok"] and [(p["number"], p["subject"], p["reason_code"]) for p in problems["unplaced"]] == [(1, "PHY", "teacher_limit")]
    assert approve_stage(state)["ok"] is False


def test_fix_options_are_numbered_and_say_whether_they_ask_first(book):
    state = stuck(book)
    options = suggest_fixes(state, 1)["options"]
    assert options and [o["number"] for o in options] == list(range(1, len(options) + 1))
    assert all({"summary", "asks_first", "why_ask", "kind"} <= set(o) for o in options)


def test_a_fix_that_asks_first_is_not_applied_without_a_yes(book):
    state = stuck(book)
    before = copy.deepcopy(state["timetable"])
    option = next(o for o in suggest_fixes(state, 1)["options"] if o["asks_first"])
    refused = apply_fix(state, 1, option["number"])
    assert refused["ok"] is False and "yes" in refused["error"] and state["timetable"] == before
    done = apply_fix(state, 1, option["number"], confirmed=True)
    assert done["ok"] and list_problems(state)["unplaced"] == [] and approve_sections(state)["ok"] and approve_stage(state)["ok"]


def test_applying_a_limit_raise_changes_the_data_the_next_steps_use(book):
    state = stuck(book)
    options = suggest_fixes(state, 1)["options"]
    raise_ = next(o for o in options if o["kind"] == "raise_limit")
    apply_fix(state, 1, raise_["number"], confirmed=True)
    assert state["data"]["faculty"][0]["theory_hours"] == raise_["raise"]["to"]


def test_auto_fix_all_leaves_what_needs_a_yes(book):
    state = stuck(book)
    result = auto_fix_all(state)
    assert result["ok"] and result["fixed"] == 0 and result["left"] == 1


def test_an_unknown_problem_or_option_number_is_an_error(book):
    state = stuck(book)
    assert suggest_fixes(state, 9)["ok"] is False
    assert apply_fix(state, 1, 99)["ok"] is False


# --- going back, finishing and saving ---------------------------------------------------------------------------------------

def test_going_back_clears_the_later_results_but_keeps_the_data(book):
    state = to_stage(loaded(book), 3)
    result = go_back(state, 1)
    assert result["ok"] and status(state)["stage"] == 1 and state["timetable"] == {} and state["data"]["faculty"]
    assert place_labs(state)["ok"]


def test_going_back_to_a_stage_not_yet_reached_is_an_error(book):
    assert go_back(to_stage(loaded(book), 1), 3)["ok"] is False


def test_finish_says_publishing_is_not_built_yet(book):
    state = to_stage(loaded(book), 4)
    assert status(state)["stage"] == 4
    result = finish(state)
    assert result["ok"] is False and "TB-13" in result["error"]


def test_finish_is_refused_before_stage_4(book):
    assert finish(loaded(book))["ok"] is False


def test_progress_is_saved_and_loaded_exactly(book, tmp_path):
    state = to_stage(loaded(book), 3)
    path = str(tmp_path / "progress.json")
    save_progress(state, path)
    json.loads(open(path).read())
    again = load_progress(path)
    assert dict(again) == dict(state)
    assert status(again) == status(state) and place_labs(again)["ok"] is False  # wrong stage, same as before


def test_a_saved_session_carries_on_where_it_stopped(book, tmp_path):
    state = to_stage(loaded(book), 1)
    place_labs(state)
    path = str(tmp_path / "p.json")
    save_progress(state, path)
    again = load_progress(path)
    assert place_theory(again)["ok"] and approve_stage(again)["ok"]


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


def test_placing_again_gives_the_same_timetable_not_a_stack_of_copies(book):
    state = to_stage(loaded(book), 1)
    place_labs(state)
    place_theory(state)
    first = copy.deepcopy(state["timetable"])
    place_theory(state)
    assert state["timetable"] == first
    place_labs(state)
    place_theory(state)
    assert state["timetable"] == first


# --- the grid, approving single sections, changing and redoing (TB-11) ------------------------------------------------

def at_stage_3(book, sections=2):
    data = full_data(sections)
    for f in data["faculty"][-2:]:
        f["lab_hours"] = 4 * sections  # labs need 2 batches x 2 periods for each section
    state = to_stage(loaded(book, data), 3)
    assert status(state)["stage"] == 3
    return state


def test_a_grid_and_its_text_are_shown_for_a_section(book):
    state = at_stage_3(book)
    shown = show_grid(state, "1CSE01")
    assert shown["ok"] and shown["grid"]["section"] == "1CSE01" and shown["text"].startswith("| Period")
    assert show_grid(state, "nope")["ok"] is False


def test_the_grid_is_refused_before_there_is_a_timetable(book):
    assert show_grid(loaded(book), "1CSE01")["ok"] is False


def test_sections_are_approved_one_at_a_time_and_only_at_stage_3(book):
    state = to_stage(loaded(book), 2)
    assert approve_sections(state, ["1CSE01"])["ok"] is False
    state = at_stage_3(book)
    result = approve_sections(state, ["1CSE01"])
    assert result["ok"] and result["approved"] == ["1CSE01"] and state["approved_sections"] == ["1CSE01"]
    assert approve_stage(state)["ok"] is False and "1CSE02" in approve_stage(state)["message"]
    assert approve_sections(state, ["1CSE02"])["ok"] and approve_stage(state)["ok"]


def test_approving_without_a_list_approves_every_section_that_can_be_approved(book):
    state = at_stage_3(book)
    assert approve_sections(state)["approved"] == ["1CSE01", "1CSE02"]


def test_a_section_with_something_unplaced_cannot_be_approved(book):
    state = stuck(book)
    result = approve_sections(state, ["1CSE03"])
    assert result["ok"] is False and "1CSE03" in result["refused"] and state["approved_sections"] == []
    assert approve_sections(state)["approved"] == ["1CSE01", "1CSE02"]


def test_an_unknown_section_is_refused_and_the_rest_are_still_approved(book):
    state = at_stage_3(book)
    result = approve_sections(state, ["1CSE01", "nope"])
    assert result["ok"] and result["approved"] == ["1CSE01"] and "nope" in result["refused"]


def test_a_section_can_be_unapproved(book):
    state = at_stage_3(book)
    approve_sections(state)
    assert unapprove_sections(state, ["1CSE01"])["ok"] and state["approved_sections"] == ["1CSE02"]
    assert approve_stage(state)["ok"] is False


def free_period(state, section):
    busy = {(c["day"], p) for c in state["timetable"][section]["classes"] for p in c["periods"]}
    starts = {1: "08:30", 3: "10:45", 5: "13:45"}
    return next((day, starts[p]) for day in ("Mon", "Tue", "Wed", "Thu", "Fri") for p in (1, 3, 5) if (day, p) not in busy)


def a_mat(state, section):
    return next(c for c in state["timetable"][section]["classes"] if c["subjectId"] == "MAT")


def test_a_class_is_moved_and_the_grid_shows_it(book):
    state = at_stage_3(book)
    c, (day, start) = a_mat(state, "1CSE01"), free_period(state, "1CSE01")
    result = move_class(state, "1CSE01", "MAT", c["day"], c["start"], day, start)
    assert result["ok"] and result["applied"].startswith("move MAT")
    assert any(x["subjectId"] == "MAT" and (x["day"], x["start"]) == (day, start) for x in state["timetable"]["1CSE01"]["classes"])


def test_a_move_that_breaks_a_rule_changes_nothing(book):
    state = at_stage_3(book)
    before = copy.deepcopy(state["timetable"])
    c, other = a_mat(state, "1CSE01"), next(x for x in state["timetable"]["1CSE01"]["classes"] if x["subjectId"] == "PHY")
    result = move_class(state, "1CSE01", "MAT", c["day"], c["start"], other["day"], other["start"])
    assert result["ok"] is False and state["timetable"] == before


def test_moving_a_class_of_an_approved_section_needs_a_yes_and_then_the_section_must_be_approved_again(book):
    state = at_stage_3(book)
    approve_sections(state)
    c, (day, start) = a_mat(state, "1CSE01"), free_period(state, "1CSE01")
    before = copy.deepcopy(state["timetable"])
    refused = move_class(state, "1CSE01", "MAT", c["day"], c["start"], day, start)
    assert refused["ok"] is False and "yes" in refused["error"] and state["timetable"] == before
    done = move_class(state, "1CSE01", "MAT", c["day"], c["start"], day, start, confirmed=True)
    assert done["ok"] and state["approved_sections"] == ["1CSE02"]


def test_moving_and_redoing_belong_to_stage_3(book):
    state = to_stage(loaded(book), 2)
    assert move_class(state, "1CSE01", "MAT", "Mon", "08:30", "Tue", "08:30")["ok"] is False
    assert redo_sections(state, ["1CSE01"])["ok"] is False


def test_a_section_is_redone_and_the_others_stay_as_they_were(book):
    state = at_stage_3(book, sections=3)
    before = copy.deepcopy(state["timetable"])
    result = redo_sections(state, ["1CSE02"])
    assert result["ok"] and result["unplaced"] == 0 and sorted(result["affected"]) == ["1CSE01", "1CSE03"]
    assert state["timetable"]["1CSE01"] == before["1CSE01"] and state["timetable"]["1CSE03"] == before["1CSE03"]


def test_redoing_an_approved_section_needs_a_yes_and_unapproves_it(book):
    state = at_stage_3(book)
    approve_sections(state)
    assert redo_sections(state, ["1CSE01"])["ok"] is False and state["approved_sections"] == ["1CSE01", "1CSE02"]
    assert redo_sections(state, ["1CSE01"], confirmed=True)["ok"] and state["approved_sections"] == ["1CSE02"]


def test_a_redo_that_cannot_place_everything_lists_what_is_unplaced(book):
    state = stuck(book)
    result = redo_sections(state, ["1CSE03"])
    assert result["ok"] and result["unplaced"] >= 1 and len(state["unplaced"]) == result["unplaced"]


def test_going_back_below_stage_3_clears_the_approved_sections(book):
    state = at_stage_3(book)
    approve_sections(state)
    go_back(state, 2)
    assert state["approved_sections"] == []


def test_a_fix_applied_to_an_approved_section_unapproves_it(book):
    state = stuck(book)
    approve_sections(state)
    option = next(o for o in suggest_fixes(state, 1)["options"] if o["kind"] == "raise_limit")
    assert apply_fix(state, 1, option["number"], confirmed=True)["ok"]
    assert "1CSE03" not in state["approved_sections"]


def test_a_section_with_a_clash_cannot_be_approved(book):
    state = at_stage_3(book)
    state["timetable"]["1CSE01"]["classes"].append(dict(state["timetable"]["1CSE01"]["classes"][0]))  # in two places at once
    result = approve_sections(state, ["1CSE01"])
    assert result["ok"] is False and "clash" in result["refused"]["1CSE01"]


def test_a_section_whose_teacher_is_over_a_limit_cannot_be_approved(book):
    state = at_stage_3(book)
    for f in state["data"]["faculty"]:
        f["max_hours_per_day"] = 0
    result = approve_sections(state)
    assert result["ok"] is False and set(result["refused"]) == {"1CSE01", "1CSE02"} and all("limit" in r for r in result["refused"].values())


# --- reports (TB-12) --------------------------------------------------------------------------------------------------

def test_reports_are_written_to_a_file_for_the_chosen_kind(book, tmp_path):
    import openpyxl
    from builder.builder_tools import make_reports
    state = at_stage_3(book)
    out = make_reports(state, "class", ["1CSE01"], {"school": "S"}, str(tmp_path))
    assert out["ok"] and out["file"].endswith(".xlsx") and openpyxl.load_workbook(out["path"]).sheetnames == ["1CSE01"]
    assert out["not_approved"] == ["1CSE01"]
    approve_sections(state, ["1CSE01"])
    assert make_reports(state, "master", None, None, str(tmp_path))["not_approved"] == ["1CSE02"] and make_reports(state, "faculty", ["T001"], None, str(tmp_path))["ok"]


def test_reports_need_a_timetable_and_a_known_kind_and_name(book, tmp_path):
    from builder.builder_tools import make_reports
    assert make_reports(loaded(book), "class", None, None, str(tmp_path))["ok"] is False
    state = at_stage_3(book)
    assert make_reports(state, "weekly", None, None, str(tmp_path))["ok"] is False
    assert make_reports(state, "class", ["zzz"], None, str(tmp_path))["ok"] is False
