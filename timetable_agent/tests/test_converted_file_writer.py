import openpyxl
import pytest

from builder.converted_file_writer import write_converted_file
from builder.data_format import SHEETS
from builder.file_profiler import profile
from builder.row_verifier import verify

ROW = {"faculty_id": "T001", "name": "Dr. A. Example", "department": "Mathematics",
       "designation": "Assistant Professor", "theory_subjects": ["26BEPHY101", "26BEELY102"],
       "theory_hours": 9, "lab_hours": 0}
FACULTY_KEYS = [key for key, _ in SHEETS["faculty"]]


def sheet_rows(path, title):
    return list(openpyxl.load_workbook(path)[title].iter_rows(values_only=True))


def column(title_keys, key):
    return title_keys.index(key)


def test_headers_are_our_keys_then_source_and_note(tmp_path):
    path = write_converted_file(tmp_path / "out.xlsx", {"faculty": [ROW]})
    assert list(sheet_rows(path, "Faculty")[0]) == FACULTY_KEYS + ["source", "note"]


def test_rows_sit_under_the_headers_with_lists_joined_and_zero_kept(tmp_path):
    path = write_converted_file(tmp_path / "out.xlsx", {"faculty": [ROW]})
    row = sheet_rows(path, "Faculty")[1]
    assert row[column(FACULTY_KEYS, "name")] == "Dr. A. Example"
    assert row[column(FACULTY_KEYS, "theory_subjects")] == "26BEPHY101, 26BEELY102"
    assert row[column(FACULTY_KEYS, "lab_hours")] == 0
    assert row[column(FACULTY_KEYS, "lab_subjects")] is None


def test_source_is_written_as_file_sheet_row(tmp_path):
    row = {**ROW, "source": {"file": "faculty.xlsx", "sheet": "MATH", "row": 7}}
    path = write_converted_file(tmp_path / "out.xlsx", {"faculty": [row]})
    assert sheet_rows(path, "Faculty")[1][len(FACULTY_KEYS)] == "faculty.xlsx / MATH / 7"


def test_doubtful_cell_is_coloured_and_the_reason_is_in_the_note(tmp_path):
    rows = [ROW, {**ROW, "faculty_id": "T002", "department": None}]
    problems = verify("faculty", rows)
    path = write_converted_file(tmp_path / "out.xlsx", {"faculty": rows}, problems)
    sheet = openpyxl.load_workbook(path)["Faculty"]
    cell = sheet.cell(3, column(FACULTY_KEYS, "department") + 1)
    assert cell.fill.fgColor.rgb.endswith("FFEB9C")
    assert sheet.cell(3, len(FACULTY_KEYS) + 2).value == "department is blank"
    assert sheet.cell(2, column(FACULTY_KEYS, "department") + 1).fill.fgColor.rgb.endswith("000000")


def test_problem_on_a_column_we_do_not_have_colours_the_note_cell(tmp_path):
    problems = [{"sheet": "faculty", "row": 1, "kind": "other", "key": "not_a_column", "reason": "odd", "source": None}]
    path = write_converted_file(tmp_path / "out.xlsx", {"faculty": [ROW]}, problems)
    note = openpyxl.load_workbook(path)["Faculty"].cell(2, len(FACULTY_KEYS) + 2)
    assert note.fill.fgColor.rgb.endswith("FFEB9C") and note.value == "odd"


def test_total_hours_is_a_column_so_its_cell_is_coloured(tmp_path):
    rows = [{**ROW, "total_hours": 16}]
    path = write_converted_file(tmp_path / "out.xlsx", {"faculty": rows}, verify("faculty", rows))
    sheet = openpyxl.load_workbook(path)["Faculty"]
    assert sheet.cell(2, column(FACULTY_KEYS, "total_hours") + 1).fill.fgColor.rgb.endswith("FFEB9C")
    assert "total" in sheet.cell(2, len(FACULTY_KEYS) + 2).value


def test_two_problems_on_one_row_are_both_in_the_note(tmp_path):
    rows = [{**ROW, "department": None, "theory_hours": "9hours"}]
    path = write_converted_file(tmp_path / "out.xlsx", {"faculty": rows}, verify("faculty", rows))
    note = sheet_rows(path, "Faculty")[1][len(FACULTY_KEYS) + 1]
    assert "department is blank" in note and "'9hours'" in note and "; " in note


def test_problems_sheet_is_added_only_when_there_are_problems(tmp_path):
    clean = write_converted_file(tmp_path / "a.xlsx", {"faculty": [ROW]})
    assert openpyxl.load_workbook(clean).sheetnames == ["Faculty"]
    rows = [{**ROW, "department": None}]
    bad = write_converted_file(tmp_path / "b.xlsx", {"faculty": rows}, verify("faculty", rows))
    problems_sheet = sheet_rows(bad, "Problems")
    assert problems_sheet[0] == ("sheet", "row", "kind", "key", "reason", "source")
    assert problems_sheet[1][:4] == ("faculty", 1, "missing", "department")


def test_every_sheet_we_write_is_recognised_as_our_template(tmp_path):
    path = write_converted_file(tmp_path / "out.xlsx", {sheet: [] for sheet in SHEETS})
    found = [(s["kind"], s["match"]) for s in profile(path)["sheets"]]
    assert found == [(sheet, "template") for sheet in SHEETS]


def test_unknown_sheet_is_an_error(tmp_path):
    with pytest.raises(KeyError):
        write_converted_file(tmp_path / "out.xlsx", {"canteen": []})


def test_nothing_to_write_is_an_error(tmp_path):
    with pytest.raises(ValueError):
        write_converted_file(tmp_path / "out.xlsx", {})
