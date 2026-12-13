"""Tests for engine/data/data_format.py."""
import pytest

from timetable_builder.engine.data.data_format import SHEETS, needed, missing


def test_every_input_sheet_is_defined():
    assert set(SHEETS) == {"faculty", "sections", "subjects", "rooms", "labs", "time_grid"}


def test_faculty_needs_name_and_both_weekly_limits():
    assert {"name", "theory_hours", "lab_hours"} <= set(needed("faculty"))


def test_optional_columns_are_not_needed():
    assert "max_hours_per_day" not in needed("faculty")
    assert "group" not in needed("faculty")
    assert "total_hours" not in needed("faculty")
    assert "credits" not in [k for k, _ in SHEETS["subjects"]]  # no rule uses credits


def test_labs_need_a_batch_limit():
    assert "batch_limit" in needed("labs")


def test_complete_row_has_nothing_missing():
    row = {"faculty_id": "T001", "name": "Dr. A. Example", "department": "Mathematics",
           "designation": "Assistant Professor", "theory_subjects": "MAT",
           "theory_hours": 9, "lab_hours": 6}
    assert missing("faculty", row) == []


def test_blank_and_absent_needed_values_are_listed():
    row = {"faculty_id": "T001", "name": "Dr. A. Example", "department": "  ", "designation": None}
    assert {"department", "designation", "theory_hours", "lab_hours"} <= set(missing("faculty", row))
    assert "name" not in missing("faculty", row)


def test_zero_hours_is_a_value_not_a_blank():
    row = {"theory_hours": 0, "lab_hours": 0}
    assert "theory_hours" not in missing("faculty", row)
    assert "lab_hours" not in missing("faculty", row)


def test_optional_blank_is_not_missing():
    row = {"faculty_id": "T001", "name": "Dr. A. Example", "department": "Mathematics",
           "designation": "Assistant Professor", "theory_subjects": "MAT",
           "theory_hours": 9, "lab_hours": 6, "max_hours_per_day": None}
    assert missing("faculty", row) == []


def test_unknown_sheet_is_an_error():
    with pytest.raises(KeyError):
        needed("canteen")
