"""Tests for engine/data/review_file.py."""
import openpyxl

from timetable_builder.engine import session as tools
from timetable_builder.engine.data.review_file import RED, YELLOW

from support.data import NoAI, full_data


def state_with(data):
    state = tools.new_state()
    state["inputs"] = {**state["inputs"], "data": data}
    return state


def made(tmp_path, data):
    state = state_with(data)
    result = tools.make_review_file(state, str(tmp_path))
    return state, result, openpyxl.load_workbook(result["path"])


def column(sheet, key):
    return [c.value for c in sheet[2]].index(key) + 1


def test_clean_data_gives_no_colours(tmp_path):
    _, result, book = made(tmp_path, full_data())
    assert (result["red"], result["yellow"]) == (0, 0)
    assert book.sheetnames == ["Read me", "Faculty", "Subjects", "Sections", "Rooms", "Labs", "Time grid"]
    assert book["Read me"]["A1"].value == "Timetable data - review file"


def test_a_must_fix_cell_is_red_with_a_remark_and_a_check_is_yellow(tmp_path):
    data = full_data()
    data["sections"][1]["students"] = None
    data["faculty"][0]["lab_hours"] = 0  # a blank taken as 0: shown in yellow so it can be checked
    data["faculty"][0]["taken_as_zero"] = ["lab_hours"]
    _, result, book = made(tmp_path, data)
    sections, faculty = book["Sections"], book["Faculty"]
    cell = sections.cell(4, column(sections, "students"))  # the 2nd section is on line 4
    assert cell.fill.fgColor.rgb == RED.fgColor.rgb and cell.comment.text.startswith("MUST FIX: Students is blank.")
    remark = sections.cell(4, column(sections, "remark")).value
    assert remark == "MUST FIX: Students blank" and sections.cell(3, column(sections, "remark")).value is None
    assert "room size" in cell.comment.text  # the full reason is in the note on the cell
    assert not sections.cell(4, column(sections, "remark")).alignment.wrap_text  # one line a row: rows stay small
    assert sections.column_dimensions["A"].width < 15  # columns fit the data, not a fixed wide size
    hours = faculty.cell(3, column(faculty, "lab_hours"))
    assert hours.fill.fgColor.rgb == YELLOW.fgColor.rgb and "took it as 0" in hours.comment.text
    assert faculty.cell(3, column(faculty, "remark")).value == "CHECK: Lab hours taken as 0"
    assert (result["red"], result["yellow"]) == (1, 1) and result["sheets"]["Sections"]["red"] == 1


def test_the_corrected_file_replaces_the_data_and_the_colour_goes(tmp_path):
    data = full_data()
    data["sections"][1]["students"] = None
    state, result, book = made(tmp_path, data)
    sections = book["Sections"]
    sections.cell(4, column(sections, "students"), 58)
    sections.delete_rows(3)  # the coordinator also removes the first section
    book.save(tmp_path / "back.xlsx")
    back = tools.read_file(state, str(tmp_path / "back.xlsx"), NoAI())
    assert back["ok"] and back["review_file"] and state["inputs"]["conflicts"] == []
    rows = state["inputs"]["data"]["sections"]
    assert len(rows) == len(data["sections"]) - 1 and rows[0]["students"] == 58
    assert [f["faculty_id"] for f in state["inputs"]["data"]["faculty"]] == [f["faculty_id"] for f in data["faculty"]]
    (tmp_path / "again").mkdir()
    again = tools.make_review_file(state, str(tmp_path / "again"))
    assert (again["red"], again["yellow"]) == (0, 0)


def test_every_value_survives_the_round_trip(tmp_path):
    data = full_data()
    state, result, _ = made(tmp_path, data)
    tools.read_file(state, result["path"], NoAI())
    strip = lambda rows: [{k: v for k, v in r.items() if k not in ("source", "taken_as_zero", "also_in") and v != []} for r in rows]
    for kind, rows in data.items():
        assert strip(state["inputs"]["data"][kind]) == strip(rows), kind


def test_a_missing_kind_is_named_in_the_read_me(tmp_path):
    data = full_data()
    data["sections"] = []
    _, result, book = made(tmp_path, data)
    assert result["missing"] == ["sections"]
    assert any("Still missing: Sections" in str(c.value) for row in book["Read me"].iter_rows() for c in row)


def test_a_blank_with_a_safe_default_is_filled_in_yellow_and_accepted_when_the_file_comes_back(tmp_path):
    data = full_data()
    data["sections"][0]["lab_batches"] = None  # default: 2
    data["sections"][1]["students"] = None  # no default: stays red and blank
    state, result, book = made(tmp_path, data)
    sheet = book["Sections"]
    batches, students = sheet.cell(3, column(sheet, "lab_batches")), sheet.cell(4, column(sheet, "students"))
    assert batches.value == 2 and batches.fill.fgColor.rgb == YELLOW.fgColor.rgb and "SUGGESTED" in batches.comment.text
    assert students.value is None and students.fill.fgColor.rgb == RED.fgColor.rgb
    assert (result["red"], result["yellow"]) == (1, 1)
    students.value = 61
    book.save(tmp_path / "back.xlsx")
    tools.read_file(state, str(tmp_path / "back.xlsx"), NoAI())
    rows = state["inputs"]["data"]["sections"]
    assert (rows[0]["lab_batches"], rows[1]["students"]) == (2, 61) and tools._open(state) == []


def test_a_short_remark_does_not_stop_at_a_title_like_ms_or_dr():
    from timetable_builder.engine.data.review_file import _short
    doubt = {"severity": "ask", "check": "x", "question": "Ms. Sara Thomas teaches English but has 0 theory hours. Is that right?"}
    assert _short(doubt) == "CHECK: Ms. Sara Thomas teaches English but has 0 theory hours"
