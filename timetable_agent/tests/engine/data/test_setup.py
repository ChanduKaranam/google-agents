"""Tests for engine/data/setup.py."""
from timetable_builder.engine.data.setup import branch_checklist, checklist_text, make_sections, standard_time_grid


def test_first_year_periods_start_at_half_past_eight_with_the_university_breaks():
    grid = standard_time_grid(1)
    assert [(r["start"], r["end"]) for r in grid] == [("08:30", "09:30"), ("09:30", "10:30"), ("10:45", "11:45"), ("11:45", "12:45"),
                                                     ("13:45", "14:40"), ("14:40", "15:35"), ("15:35", "16:30")]
    assert {r["year"] for r in grid} == {1} and grid[0]["working_days"] == "Mon-Fri" and grid[0]["period"] == "P1"


def test_second_year_periods_start_at_nine():
    grid = standard_time_grid(2)
    assert (grid[0]["start"], grid[2]["start"], grid[4]["start"], grid[-1]["end"]) == ("09:00", "11:15", "14:15", "17:00")


def test_sections_are_made_with_the_university_names():
    rows = make_sections(1, 1, "CSE", 3, 62, cycle="Physics")
    assert [r["section"] for r in rows] == ["1CSE01", "1CSE02", "1CSE03"]
    assert rows[0] == {"section": "1CSE01", "programme": "CSE", "year": 1, "semester": 1, "cycle": "Physics", "students": 62, "lab_batches": 2}


def test_more_than_nine_sections_keep_two_digits():
    assert make_sections(2, 3, "AIML", 12, 60)[-1]["section"] == "2AIML12"


def data():
    teacher = lambda fid, codes, dept: {"faculty_id": fid, "name": fid, "department": dept, "theory_subjects": codes, "lab_subjects": []}
    subject = lambda prog, code: {"programme": prog, "subject_code": code, "short_name": code, "type": "theory"}
    return {"faculty": [teacher("T1", ["C1"], "CSE"), teacher("T2", ["M1"], "MATHEMATICS"), teacher("T3", ["E1"], "ECE")],
            "subjects": [subject("CSE", "C1"), subject("CSE", "M1"), subject("ECE", "E1"), subject("ECE", "M1"), subject("ECE", "E2")],
            "sections": make_sections(1, 1, "CSE", 2, 60), "rooms": [], "labs": [], "time_grid": []}


def test_each_branch_shows_its_faculty_subjects_sections_and_students():
    check = branch_checklist(data(), {"branches": ["CSE", "ECE"]})
    cse, ece = check["branches"]
    assert cse == {**cse, "branch": "CSE", "subjects": 2, "faculty": 2, "sections": 2, "students": 120, "no_teacher": []}
    assert ece == {**ece, "branch": "ECE", "subjects": 3, "faculty": 2, "sections": 0, "students": 0, "no_teacher": ["E2"]}


def test_a_teacher_of_several_branches_is_shared():
    check = branch_checklist(data(), {"branches": ["CSE", "ECE"]})
    assert check["shared"] == ["T2"]
    assert "| CSE | ✅ 1 own + 1 shared |" in checklist_text(check)


def test_without_a_scope_the_branches_come_from_the_data():
    assert [b["branch"] for b in branch_checklist(data(), {})["branches"]] == ["CSE", "ECE"]


def test_a_section_without_students_is_counted_as_missing_students():
    d = data()
    d["sections"][1]["students"] = None
    assert branch_checklist(d, {"branches": ["CSE"]})["branches"][0]["missing_students"] == 1


def test_the_next_step_follows_the_branch_order_faculty_subjects_sections():
    d = data()
    check = branch_checklist(d, {"branches": ["CSE", "ECE"], "year": 1, "semester": 1, "academic_year": "2026-27"})
    assert check["next"] == "sections of ECE"  # CSE is complete; ECE has faculty and subjects but no sections
    d["sections"] = []
    check = branch_checklist(d, {"branches": ["CSE", "ECE"], "year": 1, "semester": 1, "academic_year": "2026-27"})
    assert check["next"] == "sections of CSE"


def test_without_a_scope_the_first_step_is_the_scope():
    assert branch_checklist(data(), {})["next"] == "scope"


def test_the_checklist_text_marks_given_doubtful_and_needed():
    d = data()
    check = branch_checklist(d, {"branches": ["CSE", "ECE"], "year": 1, "semester": 1, "academic_year": "2026-27"}, doubts_by_branch={"ECE": 2})
    text = checklist_text(check)
    assert "| CSE | ✅ 1 own + 1 shared | ✅ 2 | ✅ 2 | ✅ 120 |" in text
    assert "| ECE | ⚠️ 1 own + 1 shared, 1 subject with no teacher, 2 doubts | ✅ 3 | ❌ needed | ❌ needed |" in text
    assert "Rooms ❌" in text and "Period times ❌" in text and "2026-27" in text
