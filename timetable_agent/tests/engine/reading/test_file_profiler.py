"""Tests for engine/reading/file_profiler.py."""
from timetable_builder.engine.data.data_format import needed
from timetable_builder.engine.reading.file_profiler import profile


def only_sheet(result):
    assert len(result["sheets"]) == 1
    return result["sheets"][0]


def test_file_type_comes_from_the_extension(tmp_path):
    for name, kind in [("a.pdf", "pdf"), ("a.PNG", "image"), ("a.jpg", "image"),
                       ("a.txt", "text"), ("a.docx", "unknown")]:
        path = tmp_path / name
        path.write_bytes(b"")
        assert profile(path) == {"type": kind, "sheets": []}


def test_faculty_department_sheet_is_a_known_layout_even_below_a_title(make_book):
    path = make_book("f.xlsx", {"MATH": {
        "A1": "Department: Mathematics", "A3": "Sl.No", "B3": "Name of the Faculty",
        "C3": "Designation", "D3": "Theory\n (hours)", "B4": "Dr. A. Example"}})
    sheet = only_sheet(profile(path))
    assert (sheet["name"], sheet["kind"], sheet["match"], sheet["layout"]) == \
        ("MATH", "faculty", "known", "faculty_department_sheet")


def test_subject_list_is_a_known_layout(make_book):
    path = make_book("s.xlsx", {"SUBJECTS": {
        "A3": "SUBJECT CODE ", "B3": "SUBJECT NAME ", "C3": "TYPE", "D3": "CREDITS", "E3": "HOURS PER WEEK"}})
    sheet = only_sheet(profile(path))
    assert (sheet["kind"], sheet["match"]) == ("subjects", "known")


def test_classroom_list_is_a_known_layout(make_book):
    path = make_book("r.xlsx", {"ROOMS": {
        "A2": "DEPARTMENT", "B2": "YEAR", "C2": "CLASS ROOMS", "D2": "STRENGTH"}})
    sheet = only_sheet(profile(path))
    assert (sheet["kind"], sheet["match"]) == ("rooms", "known")


def test_our_own_template_is_recognised(make_book):
    headers = {f"{chr(65 + i)}1": key for i, key in enumerate(needed("faculty"))}
    path = make_book("t.xlsx", {"Faculty": headers})
    sheet = only_sheet(profile(path))
    assert (sheet["kind"], sheet["match"], sheet["layout"]) == ("faculty", "template", None)


def test_template_sheet_name_is_matched_loosely(make_book):
    headers = {f"{chr(65 + i)}1": key for i, key in enumerate(needed("time_grid"))}
    path = make_book("t.xlsx", {"Time grid": headers})
    assert only_sheet(profile(path))["kind"] == "time_grid"


def test_template_sheet_missing_a_needed_column_is_not_a_template(make_book):
    headers = {f"{chr(65 + i)}1": key for i, key in enumerate(needed("faculty")[:-1])}
    path = make_book("t.xlsx", {"Faculty": headers})
    assert only_sheet(profile(path))["match"] == "unknown"


def test_unrelated_sheet_is_unknown(make_book):
    path = make_book("u.xlsx", {"Notes": {"A1": "Meeting at 3", "A2": "Bring laptop"}})
    sheet = only_sheet(profile(path))
    assert (sheet["kind"], sheet["match"], sheet["layout"]) == (None, "unknown", None)


def test_each_sheet_is_profiled_in_order_with_its_row_count(make_book):
    path = make_book("m.xlsx", {
        "Notes": {"A1": "x", "A2": "y", "A5": "z"},
        "SUBJECTS": {"A1": "SUBJECT CODE", "B1": "CREDITS", "C1": "HOURS PER WEEK"}})
    sheets = profile(path)["sheets"]
    assert [(s["name"], s["rows"]) for s in sheets] == [("Notes", 3), ("SUBJECTS", 1)]
