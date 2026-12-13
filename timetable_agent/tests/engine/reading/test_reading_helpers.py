"""Tests for engine/reading/reading_helpers.py."""
import pytest

from timetable_builder.engine.reading.reading_helpers import bracket_hours, clean_value, codes_from, note, numbers_from, to_number


@pytest.mark.parametrize("value, expected", [
    (4.0, 4), (2.5, 2.5), (7, 7), ("12", 12), ("2.5", 2.5), ("9hours", 9), (" 7 hrs ", 7), ("3 Units", 3),
    ("-", None), ("", None), ("  ", None), (None, None), ("TBD", "TBD"),
])
def test_to_number(value, expected):
    assert to_number(value) == expected


@pytest.mark.parametrize("text, expected", [
    ("26BEELY105/25BELY105(Lab)", ["26BEELY105", "25BELY105"]),
    ("25BEELY104-      lab", ["25BEELY104"]),
    ("26BEPHY106 LAB", ["26BEPHY106"]),
    ("26BEPHY106(2)", ["26BEPHY106"]),
    ("26BEPHY101/25BEELY102-", ["26BEPHY101", "25BEELY102"]),
    ("MAT101, MATL101", ["MAT101", "MATL101"]),
    ("A1/A1", ["A1"]),
    ("CSE101\nMAT101", ["CSE101", "MAT101"]), ("CSE101\r\nMAT101(3)\n", ["CSE101", "MAT101"]),  # one code a line in the cell
    ("-", []), ("(2)", []), ("", []), (None, []),
])
def test_codes_from(text, expected):
    assert codes_from(text) == expected


def test_note_says_what_was_not_read_and_where():
    assert note("not_read", "MATH", 7, "why") == {"kind": "not_read", "sheet": "MATH", "row": 7, "reason": "why"}


def test_clean_value_cleans_numbers_and_code_lists_and_leaves_the_rest():
    assert clean_value("faculty", "lab_hours", "9hours") == 9
    assert clean_value("faculty", "theory_subjects", "A1/B2(Lab)") == ["A1", "B2"]
    assert clean_value("faculty", "theory_subjects", "-") is None
    assert clean_value("faculty", "name", " Dr. A ") == " Dr. A "
    assert clean_value("subjects", "subject_code", "A/B") == "A/B"


def test_codes_from_accepts_a_list_of_codes_too():
    assert codes_from(["A1", "B2(Lab)", "A1"]) == ["A1", "B2"]
    assert clean_value("faculty", "theory_subjects", ["A1", "B2"]) == ["A1", "B2"]


def test_numbers_from_reads_lists_and_text():
    assert numbers_from("3, 6, 4") == [3, 6, 4] and numbers_from([3.0, "6"]) == [3, 6] and numbers_from("x") is None
    assert clean_value("faculty", "theory_subject_hours", "3, 6") == [3, 6]
    assert clean_value("faculty", "theory_subject_hours", None) is None


def test_bracket_hours_needs_exactly_one_number_in_every_cell():
    assert bracket_hours(["A1/B2(3)", "C3(6),"]) == [3, 6]
    assert bracket_hours(["A1(3)", "C3"]) is None and bracket_hours(["A1(Lab)"]) is None and bracket_hours(["A1(3)(4)"]) is None
    assert bracket_hours([]) is None
