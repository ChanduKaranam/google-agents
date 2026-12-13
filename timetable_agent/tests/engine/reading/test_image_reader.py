"""Tests for engine/reading/image_reader.py."""
import json

import pytest

from timetable_builder.engine.reading.image_reader import build_lookup_prompt, build_prompt, image_reader, read_picture
from timetable_builder.engine.reading.input_router import convert_file


def person(n, name, theory, lab, **more):
    return {"n": n, "values": {"name": name, "department": "Physics", "designation": "Professor",
                               "theory_hours": theory, "lab_hours": lab, "theory_subjects": ["26BEPHY101"], **more}}


READ = {"kind": "faculty", "rows": [person(1, "Dr. Rao", 9, 6), person(2, "Ms. Iyer", 6, 0)]}
REVERSED = {"kind": "faculty", "rows": [person(2, "Ms. Iyer", 6, 0), person(1, "Dr. Rao", 9, 6)]}


class See:
    """A pretend model that looks at a picture: replies in order (a dict is sent as JSON); keeps prompts and paths."""
    def __init__(self, *replies):
        self.replies, self.prompts, self.paths = list(replies), [], []

    def __call__(self, prompt, path):
        self.prompts.append(prompt)
        self.paths.append(path)
        reply = self.replies.pop(0)
        return reply if isinstance(reply, str) else json.dumps(reply)


def edit(reply, mutate):
    copy = json.loads(json.dumps(reply))
    mutate(copy)
    return copy


def read(*replies, name="photo.png"):
    see = See(*replies)
    return read_picture(name, see), see


def test_two_agreeing_readings_give_the_rows_and_always_need_confirmation():
    result, see = read(READ, REVERSED)
    assert result["kind"] == "faculty" and result["asked"] == 2 and result["confirm"] is True
    assert [(r["faculty_id"], r["name"], r["theory_hours"]) for r in result["rows"]] == [("T001", "Dr. Rao", 9), ("T002", "Ms. Iyer", 6)]
    assert result["rows"][0]["source"] == {"file": "photo.png", "sheet": None, "row": 1}
    assert result["problems"] == [] and result["notes"] == []


def test_the_second_reading_is_asked_from_the_last_row_to_the_first_and_both_see_the_picture():
    result, see = read(READ, REVERSED, name="/x/photo.png")
    assert "first row to the last row" in see.prompts[0] and "LAST row to the FIRST" in see.prompts[1]
    assert see.paths == ["/x/photo.png", "/x/photo.png"] and "Never guess" in see.prompts[0] and "faculty: faculty_id*" in see.prompts[0]


def test_rows_are_matched_by_their_number_even_when_listed_in_another_order():
    rows_by_number = {r["source"]["row"]: r["name"] for r in read(READ, REVERSED)[0]["rows"]}
    assert rows_by_number == {1: "Dr. Rao", 2: "Ms. Iyer"}


def test_values_are_cleaned_like_values_from_a_file():
    reply = edit(READ, lambda r: r["rows"][0]["values"].update(theory_hours="9hours", theory_subjects="26BEPHY101/26BEPHY102(Lab)"))
    rows = read(reply, reply)[0]["rows"]
    assert rows[0]["theory_hours"] == 9 and rows[0]["theory_subjects"] == ["26BEPHY101", "26BEPHY102"]


def test_a_cell_the_readings_disagree_on_is_settled_by_a_third_look_that_matches_one():
    other = edit(REVERSED, lambda r: r["rows"][1]["values"].update(lab_hours=8))
    result, see = read(READ, other, {"cells": [{"n": 1, "key": "lab_hours", "value": 6}]})
    assert result["asked"] == 3 and result["rows"][0]["lab_hours"] == 6 and result["notes"] == []
    assert "row 1, lab_hours: read as 6 and as 8" in see.prompts[2] and "row 2" not in see.prompts[2]


def test_a_third_look_that_matches_neither_leaves_the_cell_blank_with_the_candidates_listed():
    other = edit(REVERSED, lambda r: r["rows"][1]["values"].update(lab_hours=8))
    result, _ = read(READ, other, {"cells": [{"n": 1, "key": "lab_hours", "value": 3}]})
    assert "lab_hours" not in result["rows"][0]
    unsure = [n for n in result["notes"] if n["kind"] == "unsure_cell"]
    assert [(n["row"], n["key"], n["candidates"]) for n in unsure] == [(1, "lab_hours", [6, 8, 3])]


def test_a_third_look_that_cannot_read_it_or_is_unreadable_leaves_the_cell_blank():
    other = edit(REVERSED, lambda r: r["rows"][1]["values"].update(lab_hours=8))
    for third in [{"cells": [{"n": 1, "key": "lab_hours", "value": None}]}, "garbled", {"cells": "x"}]:
        result, _ = read(READ, other, third)
        assert "lab_hours" not in result["rows"][0] and [n["kind"] for n in result["notes"]] == ["unsure_cell"]


def test_a_cell_only_one_reading_saw_is_a_disagreement():
    other = edit(REVERSED, lambda r: r["rows"][1]["values"].pop("lab_hours"))
    result, _ = read(READ, other, {"cells": [{"n": 1, "key": "lab_hours", "value": 6}]})
    assert result["rows"][0]["lab_hours"] == 6 and result["asked"] == 3


def test_a_cell_marked_unclear_is_not_taken_even_if_the_other_reading_has_it():
    unclear = edit(READ, lambda r: (r["rows"][0]["values"].pop("lab_hours"), r["rows"][0].update(unclear=["lab_hours"])))
    result, see = read(unclear, REVERSED, {"cells": [{"n": 1, "key": "lab_hours", "value": 6}]})
    assert result["rows"][0]["lab_hours"] == 6 and "row 1, lab_hours: read as 6" in see.prompts[2]


def test_one_tie_break_call_covers_all_disagreeing_cells():
    other = edit(REVERSED, lambda r: [r["rows"][0]["values"].update(lab_hours=1), r["rows"][1]["values"].update(lab_hours=9)])
    third = {"cells": [{"n": 1, "key": "lab_hours", "value": 6}, {"n": 2, "key": "lab_hours", "value": 0}]}
    result, _ = read(READ, other, third)
    assert result["asked"] == 3 and [r["lab_hours"] for r in result["rows"]] == [6, 0]


def test_a_row_only_one_reading_found_is_kept_and_noted():
    short = edit(REVERSED, lambda r: r["rows"].pop(1))  # the second reading missed row 1
    result, _ = read(READ, short)
    assert [r["name"] for r in result["rows"]] == ["Dr. Rao", "Ms. Iyer"]
    assert [(n["kind"], n["row"]) for n in result["notes"]] == [("row_in_one_reading", 1)]


def test_an_unreadable_reading_is_asked_again_once():
    result, see = read("sorry", READ, REVERSED)
    assert result["asked"] == 3 and len(result["rows"]) == 2 and result["notes"] == []


def test_one_reading_that_stays_unreadable_leaves_one_reading_and_says_nothing_was_cross_checked():
    result, _ = read(READ, "no", "no")
    assert result["asked"] == 3 and len(result["rows"]) == 2
    assert [n["kind"] for n in result["notes"]] == ["single_reading"]


def test_two_readings_that_disagree_on_the_kind_are_not_combined():
    result, _ = read(READ, {"kind": "rooms", "rows": []})
    assert [n["kind"] for n in result["notes"]] == ["single_reading"] and result["kind"] == "faculty"


def test_both_readings_unreadable_gives_no_rows():
    result, _ = read("a", "b", "c", "d")
    assert result["kind"] is None and result["rows"] == [] and result["asked"] == 4 and result["confirm"] is True
    assert [n["kind"] for n in result["notes"]] == ["not_read"]


def test_a_column_that_is_not_ours_is_noted():
    odd = edit(READ, lambda r: r["rows"][0]["values"].update(shoe_size=9))
    result, _ = read(odd, REVERSED)
    assert [(n["kind"], n["row"]) for n in result["notes"]] == [("bad_value", 1)] and "shoe_size" not in result["rows"][0]


def test_the_verifier_still_catches_what_both_readings_repeat():
    both = edit(READ, lambda r: r["rows"][0]["values"].update(total_hours=20))
    same = edit(REVERSED, lambda r: r["rows"][1]["values"].update(total_hours=20))
    result, _ = read(both, same)
    assert [(p["row"], p["kind"]) for p in result["problems"]] == [(1, "total_mismatch")] and result["asked"] == 2


def test_the_page_number_goes_into_the_source():
    paged = edit(READ, lambda r: [row.update(page=2) for row in r["rows"]])
    assert read(paged, paged)[0]["rows"][0]["source"]["sheet"] == "page 2"


def test_a_picture_and_a_pdf_are_read_through_the_router(tmp_path):
    for name in ("photo.png", "scan.pdf"):
        (tmp_path / name).write_bytes(b"x")
        see = See(READ, REVERSED)
        reader = image_reader(see)
        result = convert_file(tmp_path / name, None, readers={"image": reader, "pdf": reader})
        assert [r["name"] for r in result["data"]["faculty"]] == ["Dr. Rao", "Ms. Iyer"] and result["asked"] == 2
        assert result["data"]["faculty"][0]["source"]["file"] == name


def test_the_reader_refuses_other_file_types(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    with pytest.raises(ValueError):
        image_reader(See())(tmp_path / "a.txt")


def test_prompts_for_the_lookup_list_only_the_cells_asked_about():
    prompt = build_lookup_prompt("faculty", [{"n": 4, "key": "lab_hours", "candidates": [6, 8]}])
    assert "- row 4, lab_hours: read as 6 and as 8" in prompt and "null" in prompt
    assert build_prompt() != build_prompt(reverse=True)
