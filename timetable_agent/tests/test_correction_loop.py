import openpyxl
import pytest

from builder.converted_file_writer import write_converted_file
from builder.correction_loop import correct, reupload
from builder.row_verifier import verify

A = {"faculty_id": "T001", "name": "Dr. A. Example", "department": "Mathematics", "designation": "Professor",
     "theory_subjects": ["26BEPHY101"], "theory_hours": 9, "lab_hours": 6,
     "source": {"file": "f.xlsx", "sheet": "MATH", "row": 4}}
B = {"faculty_id": "T002", "name": "Ms. B. Sample", "department": None, "designation": "Lecturer",
     "theory_subjects": ["26BEPHY102"], "theory_hours": 6, "lab_hours": 0,
     "source": {"file": "f.xlsx", "sheet": "MATH", "row": 5}}


def start():
    data = {"faculty": [dict(A), {k: v for k, v in B.items() if v is not None}]}
    return data, verify("faculty", data["faculty"])


def kinds(problems):
    return [(p["row"], p["kind"], p["key"]) for p in problems]


def set_cell(row, key, value, sheet="faculty"):
    return {"sheet": sheet, "row": row, "key": key, "value": value}


def test_a_correction_changes_the_cell_and_leaves_the_input_alone():
    data, problems = start()
    result = correct(data, problems, [set_cell(1, "lab_hours", 9)])
    assert result["data"]["faculty"][0]["lab_hours"] == 9
    assert data["faculty"][0]["lab_hours"] == 6


def test_the_value_is_cleaned_like_a_value_from_a_file():
    data, problems = start()
    rows = correct(data, problems, [set_cell(1, "theory_hours", "9hours"), set_cell(1, "lab_hours", "0"),
                                    set_cell(1, "theory_subjects", "A1/B2(Lab)")])["data"]["faculty"]
    assert (rows[0]["theory_hours"], rows[0]["lab_hours"], rows[0]["theory_subjects"]) == (9, 0, ["A1", "B2"])


def test_a_blank_value_clears_the_cell():
    data, problems = start()
    result = correct(data, problems, [set_cell(1, "designation", "  ")])
    assert "designation" not in result["data"]["faculty"][0]
    assert (1, "missing", "designation") in kinds(result["problems"])


def test_a_problem_that_is_corrected_is_reported_fixed():
    data, problems = start()
    assert kinds(problems) == [(2, "missing", "department")]
    result = correct(data, problems, [set_cell(2, "department", "Physics")])
    assert kinds(result["fixed"]) == [(2, "missing", "department")]
    assert result["still"] == [] and result["new"] == [] and result["problems"] == []


def test_a_correction_that_makes_a_problem_is_reported_new():
    data, problems = start()
    result = correct(data, problems, [set_cell(1, "theory_hours", "TBD")])
    assert kinds(result["new"]) == [(1, "bad_number", "theory_hours")]


def test_a_problem_that_remains_is_reported_still():
    data, problems = start()
    result = correct(data, problems, [set_cell(1, "lab_hours", 4)])
    assert kinds(result["still"]) == [(2, "missing", "department")] and result["fixed"] == []


def test_other_sheets_keep_their_problems_without_being_checked_again():
    data, problems = start()
    other = {"sheet": "rooms", "row": 1, "kind": "missing", "key": "seats", "reason": "seats is blank", "source": None}
    result = correct(data, problems + [other], [set_cell(2, "department", "Physics")])
    assert result["problems"] == [other]


def test_changed_cells_say_old_and_new():
    data, problems = start()
    result = correct(data, problems, [set_cell(1, "lab_hours", 9), set_cell(2, "department", "Physics")])
    assert result["changed_cells"] == [
        {"sheet": "faculty", "row": 1, "who": ["T001"], "key": "lab_hours", "old": 6, "new": 9},
        {"sheet": "faculty", "row": 2, "who": ["T002"], "key": "department", "old": None, "new": "Physics"}]


def test_an_invalid_correction_is_an_error_and_nothing_is_applied():
    data, problems = start()
    for bad in [set_cell(1, "shoe_size", 9), set_cell(5, "lab_hours", 9), set_cell(1, "lab_hours", 9, sheet="canteen")]:
        with pytest.raises((KeyError, IndexError, ValueError)):
            correct(data, problems, [set_cell(1, "lab_hours", 4), bad])
    assert data["faculty"][0]["lab_hours"] == 6


def test_removing_a_row_drops_it_and_names_who_was_removed():
    data, problems = start()
    result = correct(data, problems, [{"sheet": "faculty", "row": 2, "remove": True}])
    assert [r["faculty_id"] for r in result["data"]["faculty"]] == ["T001"]
    assert result["problems"] == [] and result["counts"] == {"faculty": (2, 1)}
    assert result["removed_rows"] == [{"sheet": "faculty", "row": 2, "who": ["T002"]}]
    assert kinds(result["dropped"]) == [(2, "missing", "department")] and result["fixed"] == []


def test_removing_and_editing_use_the_row_numbers_the_coordinator_saw():
    data, problems = start()
    result = correct(data, problems, [{"sheet": "faculty", "row": 1, "remove": True}, set_cell(2, "department", "Physics")])
    assert [(r["faculty_id"], r["department"]) for r in result["data"]["faculty"]] == [("T002", "Physics")]
    assert kinds(result["fixed"]) == [(2, "missing", "department")]
    assert result["changed_cells"] == [{"sheet": "faculty", "row": 1, "who": ["T002"], "key": "department", "old": None, "new": "Physics"}]
    assert result["removed_rows"] == [{"sheet": "faculty", "row": 1, "who": ["T001"]}]


def test_a_row_keeps_its_identity_when_its_own_id_is_corrected():
    data, problems = start()
    result = correct(data, problems, [set_cell(1, "faculty_id", "T009")])
    assert result["removed_rows"] == [] and result["added_rows"] == []
    # the row is named by the ID the coordinator saw
    assert result["changed_cells"] == [{"sheet": "faculty", "row": 1, "who": ["T001"], "key": "faculty_id", "old": "T001", "new": "T009"}]


def test_rows_with_no_usable_id_are_matched_by_position():
    grid = [{"year": 1, "working_days": "Mon-Fri", "period": "P1", "start": "08:30", "end": "09:30"},
            {"year": 1, "working_days": "Mon-Fri", "period": "P2", "start": "09:30", "end": "10:30"}]
    result = correct({"time_grid": grid}, [], [set_cell(2, "end", "10:45", sheet="time_grid")])
    assert result["changed_cells"] == [{"sheet": "time_grid", "row": 2, "who": None, "key": "end", "old": "10:30", "new": "10:45"}]


def test_repeated_ids_are_matched_by_position_so_only_the_edited_row_changes():
    data = {"faculty": [dict(A), {**A, "name": "Same Id"}]}
    result = correct(data, verify("faculty", data["faculty"]), [set_cell(2, "lab_hours", 1)])
    assert [(c["row"], c["key"]) for c in result["changed_cells"]] == [(2, "lab_hours")]


def edited_file(tmp_path, data, problems, edits):
    path = write_converted_file(tmp_path / "out.xlsx", data, problems)
    book = openpyxl.load_workbook(path)
    for title, address, value in edits:
        book[title][address] = value
    book.save(path)
    return path


def test_a_reuploaded_file_replaces_the_sheet_and_reports_what_changed(tmp_path):
    data, problems = start()
    path = edited_file(tmp_path, data, problems, [("Faculty", "C3", "Physics")])  # the yellow department cell
    result = reupload(data, problems, path)
    assert kinds(result["fixed"]) == [(2, "missing", "department")] and result["problems"] == []
    assert result["changed_cells"] == [{"sheet": "faculty", "row": 2, "who": ["T002"], "key": "department", "old": None, "new": "Physics"}]
    assert result["data"]["faculty"][1]["source"]["file"] == "out.xlsx"


def test_a_reupload_with_fewer_rows_names_the_removed_row(tmp_path):
    data, problems = start()
    path = write_converted_file(tmp_path / "out.xlsx", {"faculty": data["faculty"][:1]})
    result = reupload(data, problems, path)
    assert result["counts"] == {"faculty": (2, 1)}
    assert result["removed_rows"] == [{"sheet": "faculty", "row": 2, "who": ["T002"]}]
    assert kinds(result["dropped"]) == [(2, "missing", "department")] and result["fixed"] == []


def test_a_reupload_with_an_extra_row_names_it_and_checks_it(tmp_path):
    data, problems = start()
    extra = {**A, "faculty_id": "T003", "lab_hours": "x"}
    path = write_converted_file(tmp_path / "out.xlsx", {"faculty": data["faculty"] + [extra]})
    result = reupload(data, problems, path)
    assert result["added_rows"] == [{"sheet": "faculty", "row": 3, "who": ["T003"]}]
    assert (3, "bad_number", "lab_hours") in kinds(result["new"]) and (2, "missing", "department") in kinds(result["still"])


def test_sorting_the_rows_in_excel_changes_nothing_in_the_report(tmp_path):
    data, problems = start()
    path = write_converted_file(tmp_path / "out.xlsx", {"faculty": list(reversed(data["faculty"]))})
    result = reupload(data, problems, path)
    assert result["changed_cells"] == [] and result["added_rows"] == [] and result["removed_rows"] == []
    assert result["fixed"] == [] and result["new"] == []
    assert [(p["row"], p["kind"]) for p in result["still"]] == [(1, "missing")]


def test_sorting_and_fixing_at_once_reports_the_fix_for_the_right_person(tmp_path):
    data, problems = start()
    fixed_b = {k: v for k, v in data["faculty"][1].items()}
    fixed_b["department"] = "Physics"
    path = write_converted_file(tmp_path / "out.xlsx", {"faculty": [fixed_b, data["faculty"][0]]})
    result = reupload(data, problems, path)
    assert result["changed_cells"] == [{"sheet": "faculty", "row": 1, "who": ["T002"], "key": "department", "old": None, "new": "Physics"}]
    assert kinds(result["fixed"]) == [(2, "missing", "department")] and result["problems"] == []


def test_a_reupload_leaves_sheets_it_does_not_contain_alone(tmp_path):
    data, problems = start()
    data["rooms"] = [{"room": "A101", "type": "Class", "department": "CSE", "seats": 60}]
    path = write_converted_file(tmp_path / "out.xlsx", {"faculty": data["faculty"]})
    assert reupload(data, problems, path)["data"]["rooms"] == data["rooms"]


def test_the_total_survives_a_round_trip_so_the_check_still_runs(tmp_path):
    data = {"faculty": [{**A, "total_hours": 16}]}
    problems = verify("faculty", data["faculty"])
    assert kinds(problems) == [(1, "total_mismatch", "total_hours")]
    result = reupload(data, problems, write_converted_file(tmp_path / "out.xlsx", data, problems))
    assert kinds(result["still"]) == [(1, "total_mismatch", "total_hours")]


def test_a_reupload_reports_the_readers_notes_and_ignores_the_problems_sheet(tmp_path):
    data, problems = start()
    path = write_converted_file(tmp_path / "out.xlsx", data, problems)
    book = openpyxl.load_workbook(path)
    book.create_sheet("Notes")["A1"] = "Meeting at 3"
    book.save(path)
    result = reupload(data, problems, path)
    assert [(n["kind"], n["sheet"]) for n in result["notes"]] == [("not_read", "Notes")]
