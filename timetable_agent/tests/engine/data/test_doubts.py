"""Tests for engine/data/doubts.py."""
import pytest

from timetable_builder.engine.data.data_check import check
from timetable_builder.engine.data.doubts import answer, next_questions, open_doubts, summary

from support.data_check import found, good, teacher


def only(data, name):
    return found(data, name)[0]


def test_open_doubts_are_the_doubts_minus_the_ignored_ones():
    data = good()
    data["faculty"][1].update(theory_hours=0, lab_hours=0)
    [doubt] = check(data)
    assert open_doubts(data, {}) == [doubt]
    assert open_doubts(data, {doubt["id"]: "she is on leave"}) == []


def test_filling_a_column_sets_the_cell_in_every_row_of_the_doubt():
    data = good()
    for row in data["subjects"]:
        del row["block_periods"]
    doubt = only(data, "blank_column")
    result = answer(data, doubt, {"type": "fill_column", "value": "1"})
    assert [r["block_periods"] for r in result["data"]["subjects"]] == [1, 1, 1]
    assert found(result["data"], "blank_column") == [] and "block_periods" not in data["subjects"][0]
    assert len(result["changed_cells"]) == 3


def test_fill_column_only_fills_blanks_not_values_that_are_already_there():
    data = good()
    del data["subjects"][0]["block_periods"]
    data["subjects"][1]["block_periods"] = 2
    result = answer(data, only(data, "blank_column"), {"type": "fill_column", "value": 1})
    assert [r["block_periods"] for r in result["data"]["subjects"]] == [1, 2, 1]


def test_fill_column_leaves_a_cell_alone_that_was_filled_after_the_doubt_was_raised():
    data = good()
    for row in data["subjects"]:
        del row["block_periods"]
    doubt = only(data, "blank_column")
    data["subjects"][1]["block_periods"] = 2  # answered another way in the meantime
    result = answer(data, doubt, {"type": "fill_column", "value": 1})
    assert [r["block_periods"] for r in result["data"]["subjects"]] == [1, 2, 1]


def test_set_cells_corrects_chosen_cells_of_the_doubts_sheet():
    data = good()
    data["faculty"][0]["total_hours"] = 16
    doubt = only(data, "hours_mismatch")
    result = answer(data, doubt, {"type": "set_cells", "cells": [{"row": 1, "key": "total_hours", "value": 15}]})
    assert result["data"]["faculty"][0]["total_hours"] == 15 and check(result["data"]) == []


def test_removing_a_row_drops_it():
    data = good()
    data["faculty"][1].update(theory_hours=0, lab_hours=0)
    result = answer(data, check(data)[0], {"type": "remove", "rows": [2]})
    assert [r["faculty_id"] for r in result["data"]["faculty"]] == ["T001"]
    assert result["removed_rows"] == [{"sheet": "faculty", "row": 2, "who": ["T002"]}]


def test_merging_two_teachers_keeps_one_row_with_both_rows_subjects_and_blanks_filled():
    data = good()
    extra = teacher("T003", "A. B. Example", theory_subjects=["PHY101"])
    del extra["designation"]
    data["faculty"][0].pop("designation")
    data["faculty"].append({**extra, "designation": "Professor"})
    doubt = only(data, "same_teacher")
    result = answer(data, doubt, {"type": "merge", "keep": 1, "drop": 3})
    rows = result["data"]["faculty"]
    assert [r["faculty_id"] for r in rows] == ["T001", "T002"]
    assert rows[0]["designation"] == "Professor" and rows[0]["theory_subjects"] == ["MAT101", "PHY101"]
    assert rows[0]["name"] == "Dr. A. Example" and result["removed_rows"][0]["who"] == ["T003"]
    assert found(result["data"], "same_teacher") == []


def test_merging_needs_both_rows_to_belong_to_the_doubt():
    data = good()
    data["faculty"].append(teacher("T003", "DR. A EXAMPLE"))
    with pytest.raises(ValueError):
        answer(data, only(data, "same_teacher"), {"type": "merge", "keep": 1, "drop": 2})


def test_adding_rows_adds_them_to_the_named_sheet_with_the_coordinator_as_source():
    data = good()
    data["labs"][0]["rooms"] = ["LAB1", "LAB9"]
    doubt = only(data, "lab_room_missing")
    result = answer(data, doubt, {"type": "add_rows", "sheet": "rooms", "rows": [{"room": "LAB9", "type": "lab", "department": "CSE", "seats": 30}]})
    assert result["data"]["rooms"][-1]["room"] == "LAB9" and result["data"]["rooms"][-1]["source"]["file"] == "coordinator answer"
    assert found(result["data"], "lab_room_missing") == [] and len(data["rooms"]) == 2
    assert result["added_rows"] == [{"sheet": "rooms", "row": 3, "who": ["LAB9"]}]


def test_adding_the_missing_lab_rooms_without_listing_them_uses_the_doubts_own_list():
    data = good()
    data["labs"][0]["rooms"] = ["LAB1", "LAB9", "LAB8"]
    result = answer(data, only(data, "lab_room_missing"), {"type": "add_rows", "sheet": "rooms"})
    added = result["data"]["rooms"][2:]
    assert [(r["room"], r["type"]) for r in added] == [("LAB8", "lab"), ("LAB9", "lab")]


def test_ignoring_a_doubt_records_why_and_the_data_stays_as_it_is():
    data = good()
    data["faculty"][1].update(theory_hours=0, lab_hours=0)
    doubt = check(data)[0]
    result = answer(data, doubt, {"type": "ignore", "reason": "on leave this term"})
    assert result["data"] == data and result["ignored"] == {doubt["id"]: "on leave this term"}


def test_ignoring_needs_a_reason():
    data = good()
    data["faculty"][1].update(theory_hours=0, lab_hours=0)
    with pytest.raises(ValueError):
        answer(data, check(data)[0], {"type": "ignore", "reason": "  "})


def test_an_answer_the_doubt_does_not_accept_is_an_error_and_nothing_changes():
    data = good()
    data["faculty"][0]["total_hours"] = 16
    doubt = only(data, "hours_mismatch")
    for bad in [{"type": "merge", "keep": 1, "drop": 2}, {"type": "shrug"}, {"type": "set_cells", "cells": [{"row": 2, "key": "lab_hours", "value": 1}]}]:
        with pytest.raises(ValueError):
            answer(data, doubt, bad)
    assert data["faculty"][0]["total_hours"] == 16


def test_an_answer_type_the_doubt_does_not_list_is_refused_even_if_it_would_work():
    data = good()
    for row in data["subjects"]:
        del row["block_periods"]
    doubt = only(data, "blank_column")
    assert "remove" not in doubt["accepts"]
    with pytest.raises(ValueError, match="does not accept"):
        answer(data, doubt, {"type": "remove", "rows": [1]})


def test_answering_never_changes_the_data_passed_in():
    data = good()
    data["faculty"][0]["total_hours"] = 16
    before = repr(data)
    answer(data, only(data, "hours_mismatch"), {"type": "set_cells", "cells": [{"row": 1, "key": "total_hours", "value": 15}]})
    assert repr(data) == before


def test_summary_counts_by_severity_and_topic():
    data = good()
    data["faculty"][1].update(theory_hours=0, lab_hours=0)
    data["faculty"][0]["total_hours"] = 16
    del data["subjects"][0]["block_periods"]
    assert summary(check(data)) == {"total": 3, "blocks": 1, "ask": 1, "info": 1, "by_topic": {"subjects": 1, "hours": 1, "people": 1}}


def test_next_questions_asks_the_most_serious_topic_together():
    data = good()
    data["faculty"][0]["total_hours"] = 16
    data["faculty"][1]["total_hours"] = 1
    data["faculty"].append(teacher("T003", "Dr. A Example"))
    doubts = check(data)
    asked = next_questions(doubts, limit=2)
    assert len(asked) == 2 and {d["topic"] for d in asked} == {"hours"}
    assert next_questions([], limit=3) == []


def test_a_full_loop_ends_with_nothing_open():
    data, ignored = good(), {}
    data["faculty"][0]["total_hours"] = 16
    data["faculty"][1].update(theory_hours=0, lab_hours=0)
    for _ in range(5):
        doubts = open_doubts(data, ignored)
        if not doubts:
            break
        doubt = doubts[0]
        reply = ({"type": "set_cells", "cells": [{"row": doubt["rows"][0], "key": "total_hours", "value": 15}]}
                 if doubt["check"] == "hours_mismatch" else {"type": "ignore", "reason": "on leave"})
        result = answer(data, doubt, reply)
        data, ignored = result["data"], {**ignored, **result["ignored"]}
    assert open_doubts(data, ignored) == [] and len(ignored) == 1 and data["faculty"][0]["total_hours"] == 15
