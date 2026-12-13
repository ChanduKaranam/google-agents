"""Tests for engine/reading/row_verifier.py."""
import pytest

from timetable_builder.engine.reading.row_verifier import verify

GOOD = {"faculty_id": "T001", "name": "Dr. A. Example", "department": "Mathematics",
        "designation": "Assistant Professor", "theory_subjects": ["26BEPHY101"],
        "theory_hours": 9, "lab_hours": 6}


def kinds(problems):
    return [(p["kind"], p["key"]) for p in problems]


def test_clean_row_has_no_problems():
    assert verify("faculty", [GOOD]) == []


def test_missing_needed_value_is_reported():
    row = {**GOOD, "department": None}
    assert kinds(verify("faculty", [row])) == [("missing", "department")]


def test_text_in_a_number_column_is_reported():
    row = {**GOOD, "theory_hours": "9hours"}
    assert kinds(verify("faculty", [row])) == [("bad_number", "theory_hours")]


def test_negative_number_is_reported():
    row = {**GOOD, "lab_hours": -2}
    assert kinds(verify("faculty", [row])) == [("bad_number", "lab_hours")]


def test_zero_hours_is_fine():
    row = {**GOOD, "lab_hours": 0, "theory_hours": 0}
    assert verify("faculty", [row]) == []


def test_untidy_subject_code_is_reported():
    row = {**GOOD, "theory_subjects": ["26BEELY105/25BELY105(L"]}
    assert kinds(verify("faculty", [row])) == [("bad_code", "theory_subjects")]


def test_blank_lab_subjects_is_fine():
    assert verify("faculty", [{**GOOD, "lab_subjects": None}]) == []


def test_total_that_does_not_add_up_is_reported():
    row = {**GOOD, "total_hours": 16}
    problems = verify("faculty", [row])
    assert kinds(problems) == [("total_mismatch", "total_hours")]
    assert "9" in problems[0]["reason"] and "6" in problems[0]["reason"]


def test_total_that_adds_up_is_fine():
    assert verify("faculty", [{**GOOD, "total_hours": 15}]) == []


def test_repeated_faculty_id_is_reported_on_the_later_row():
    problems = verify("faculty", [GOOD, {**GOOD, "name": "Someone Else"}])
    assert [(p["row"], p["kind"]) for p in problems] == [(2, "duplicate_id")]
    assert "row 1" in problems[0]["reason"]


def test_same_name_with_different_ids_is_not_judged_here():
    assert verify("faculty", [GOOD, {**GOOD, "faculty_id": "T002"}]) == []


def test_problem_says_sheet_row_and_passes_the_source_through():
    src = {"file": "faculty.xlsx", "sheet": "MATH", "row": 7}
    problems = verify("faculty", [GOOD, {**GOOD, "faculty_id": "T002", "department": "", "source": src}])
    assert problems[0]["sheet"] == "faculty" and problems[0]["row"] == 2
    assert problems[0]["source"] == src


def test_other_sheets_are_checked_too():
    assert kinds(verify("rooms", [{"room": "A101", "type": "Class", "department": "CSE", "seats": "sixty"}])) \
        == [("bad_number", "seats")]
    lab = {"lab_name": "Maths lab", "short_name": "MATL", "programme": "CSE", "rooms": "A201"}
    assert kinds(verify("labs", [lab])) == [("missing", "batch_limit")]


def test_problems_come_in_row_order():
    rows = [GOOD, {**GOOD, "faculty_id": "T002", "name": ""}, {**GOOD, "faculty_id": "T003", "lab_hours": "x"}]
    assert [p["row"] for p in verify("faculty", rows)] == [2, 3]


def test_unknown_sheet_is_an_error():
    with pytest.raises(KeyError):
        verify("canteen", [])


def _teacher(**more):
    return {"faculty_id": "T001", "name": "Dr. A", "department": "Civil", "designation": "Professor",
            "theory_subjects": ["26BEPHY103"], "theory_hours": 13, "lab_hours": 0, **more}


def test_subject_hours_that_add_up_to_the_weekly_hours_are_fine():
    assert verify("faculty", [_teacher(theory_subject_hours=[3, 6, 4])]) == []


def test_subject_hours_that_do_not_add_up_are_a_problem_with_the_sum_in_the_reason():
    problems = verify("faculty", [_teacher(theory_subject_hours=[3, 6, 2])])
    assert [(p["kind"], p["key"]) for p in problems] == [("subject_hours_mismatch", "theory_hours")]
    assert "add to 11" in problems[0]["reason"] and "says 13" in problems[0]["reason"]


def test_lab_subject_hours_are_checked_against_the_lab_hours():
    problems = verify("faculty", [_teacher(lab_hours=6, lab_subject_hours=[2, 2])])
    assert [(p["kind"], p["key"]) for p in problems] == [("subject_hours_mismatch", "lab_hours")]


def test_subject_hours_are_not_checked_when_there_are_none_or_the_weekly_hours_are_missing():
    assert verify("faculty", [_teacher()]) == []
    assert verify("faculty", [{k: v for k, v in _teacher(theory_subject_hours=[3]).items() if k != "theory_hours"}])[0]["kind"] == "missing"


def test_a_theory_and_a_lab_may_share_a_subject_code():
    base = {"programme": "CSE", "semester": 1, "subject_code": "26BEPHY101", "name": "Maths", "short_name": "MAT",
            "periods_per_week": 3, "block_periods": 1}
    theory, lab = {**base, "type": "theory"}, {**base, "type": "lab"}
    assert verify("subjects", [theory, lab]) == []
    assert [(p["row"], p["kind"]) for p in verify("subjects", [theory, dict(theory)])] == [(2, "duplicate_id")]
