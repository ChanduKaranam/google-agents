"""Tests for engine/reading/cell_dump.py."""
from timetable_builder.engine.reading.cell_dump import by_rows, dump_text, read_cells


def test_every_filled_cell_is_read_and_blanks_are_skipped(make_book):
    path = make_book("a.xlsx", {"MATH": {"B3": "Name", "D4": 4, "B4": None}})
    assert read_cells(path) == {"MATH": {"B3": "Name", "D4": 4}}


def test_every_sheet_is_read(make_book):
    path = make_book("a.xlsx", {"ONE": {"A1": "x"}, "TWO": {"A1": "y"}})
    assert read_cells(path) == {"ONE": {"A1": "x"}, "TWO": {"A1": "y"}}


def test_whole_number_floats_become_integers(make_book):
    path = make_book("a.xlsx", {"S": {"A1": 4.0, "A2": 2.5}})
    assert read_cells(path)["S"] == {"A1": 4, "A2": 2.5}


def test_text_is_tidied(make_book):
    path = make_book("a.xlsx", {"S": {"A1": "Theory\n (hours) ", "A2": "   "}})
    assert read_cells(path)["S"] == {"A1": "Theory (hours)"}


def test_dump_lists_cells_row_by_row_with_addresses():
    cells = {"D4": 4, "B3": "Name", "B4": "Dr. A. Example", "A10": "end"}
    assert dump_text(cells) == "B3: Name\nB4: Dr. A. Example\nD4: 4\nA10: end"


def test_dump_of_an_empty_sheet_is_empty():
    assert dump_text({}) == ""


def test_cells_can_be_grouped_by_row_in_order():
    cells = {"D4": 4, "B3": "Name", "B4": "Dr. A. Example", "A10": "end"}
    assert by_rows(cells) == {3: {"B": "Name"}, 4: {"B": "Dr. A. Example", "D": 4}, 10: {"A": "end"}}
