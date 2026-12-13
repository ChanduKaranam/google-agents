"""Tests for engine/reading/template_reader.py."""
from timetable_builder.engine.reading.row_verifier import verify
from timetable_builder.engine.reading.template_reader import read_template

from support.fixture_files import write_converted_file

FACULTY = [
    {"faculty_id": "T001", "name": "Dr. A. Example", "department": "Mathematics", "designation": "Professor",
     "theory_subjects": ["26BEPHY101", "26BEELY102"], "theory_hours": 9, "lab_hours": 0},
    {"faculty_id": "T002", "name": "Ms. B. Sample", "department": "Physics", "designation": "Lecturer",
     "theory_subjects": ["26BEPHY102"], "lab_subjects": ["26BEPHY102"], "theory_hours": 6, "lab_hours": 6},
]


def without_source(rows):
    return [{k: v for k, v in row.items() if k != "source"} for row in rows]


def test_a_converted_file_reads_back_as_the_same_rows(tmp_path):
    path = write_converted_file(tmp_path / "out.xlsx", {"faculty": FACULTY})
    data, notes = read_template(path)
    assert without_source(data["faculty"]) == FACULTY
    assert notes == []


def test_zero_survives_and_blanks_stay_absent(tmp_path):
    path = write_converted_file(tmp_path / "out.xlsx", {"faculty": FACULTY})
    first = read_template(path)[0]["faculty"][0]
    assert first["lab_hours"] == 0 and "lab_subjects" not in first


def test_rows_say_where_they_came_from(tmp_path):
    path = write_converted_file(tmp_path / "out.xlsx", {"faculty": FACULTY})
    rows = read_template(path)[0]["faculty"]
    assert rows[1]["source"] == {"file": "out.xlsx", "sheet": "Faculty", "row": 3}


def test_corrections_typed_by_the_coordinator_are_read(make_book):
    path = make_book("c.xlsx", {"Faculty": [
        ["faculty_id", "name", "department", "designation", "theory_subjects", "theory_hours", "lab_hours", "source", "note"],
        ["T001", "Dr. A. Example", "Mathematics", "Professor", "26BEPHY101, 26BEELY102", "9", "9hours", "x / y / 1", "was blank"],
        [None, None, None, None, None, None, None, None, None],
    ]})
    rows = read_template(path)[0]["faculty"]
    assert len(rows) == 1
    assert (rows[0]["theory_hours"], rows[0]["lab_hours"]) == (9, 9)
    assert rows[0]["theory_subjects"] == ["26BEPHY101", "26BEELY102"]
    assert "note" not in rows[0]


def test_column_order_does_not_matter_and_a_title_row_is_allowed(make_book):
    path = make_book("c.xlsx", {"Rooms": [
        ["Rooms we have"],
        ["seats", "room", "department", "type"],
        [60, "A101", "CSE", "Class"],
    ]})
    assert without_source(read_template(path)[0]["rooms"]) == [
        {"seats": 60, "room": "A101", "department": "CSE", "type": "Class"}]


def test_every_kind_of_sheet_is_read(tmp_path):
    data = {"rooms": [{"room": "A101", "type": "Class", "department": "CSE", "seats": 60}],
            "labs": [{"lab_name": "Maths lab", "short_name": "MATL", "programme": "CSE", "rooms": ["A201", "A202"], "batch_limit": 30}]}
    path = write_converted_file(tmp_path / "out.xlsx", data)
    read = read_template(path)[0]
    assert without_source(read["rooms"]) == data["rooms"] and without_source(read["labs"]) == data["labs"]  # lab rooms come back as a list


def test_the_problems_sheet_is_ignored_and_other_sheets_are_noted(make_book):
    path = make_book("c.xlsx", {
        "Faculty": [["faculty_id", "name", "department", "designation", "theory_subjects", "theory_hours", "lab_hours"],
                    ["T001", "Dr. A", "Maths", "Professor", "MAT101", 9, 6]],
        "Problems": [["sheet", "row", "kind"], ["faculty", 1, "missing"]],
        "Notes": [["Meeting at 3"]],
    })
    data, notes = read_template(path)
    assert list(data) == ["faculty"]
    assert notes == [{"kind": "not_read", "sheet": "Notes", "row": None, "reason": "not in our layout"}]


def test_a_corrected_row_passes_the_verifier_again(tmp_path):
    bad = [{**FACULTY[0], "department": None}]
    assert verify("faculty", bad) != []
    path = write_converted_file(tmp_path / "out.xlsx", {"faculty": bad}, verify("faculty", bad))
    import openpyxl
    book = openpyxl.load_workbook(path)
    sheet = book["Faculty"]
    sheet.cell(2, 3).value = "Mathematics"  # the coordinator fills the yellow cell
    book.save(path)
    assert verify("faculty", read_template(path)[0]["faculty"]) == []


def test_subject_hours_survive_a_converted_file_round_trip(tmp_path):
    row = {**FACULTY[0], "theory_hours": 13, "theory_subject_hours": [3, 6, 4]}
    data, _ = read_template(write_converted_file(tmp_path / "out.xlsx", {"faculty": [row]}))
    assert data["faculty"][0]["theory_subject_hours"] == [3, 6, 4]
