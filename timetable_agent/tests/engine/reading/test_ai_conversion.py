"""Tests for engine/reading/ai_conversion.py."""
import json

from timetable_builder.engine.reading.ai_conversion import build_prompt, convert_sheet

SHEET = [
    ["Department of Mathematics"],
    ["Name", "Designation", "Theory hrs", "Lab hrs", "Subjects"],
    ["Dr. A. Example", "Professor", "9hours", 6, "26BEPHY101/26BEELY102(Lab)"],
    ["Ms. B. Sample", "Lecturer", 6, 0, "26BEPHY102"],
]
FILL = {"kind": "faculty", "rows": [
    {"row": 3, "cells": {"name": "A3", "designation": "B3", "theory_hours": "C3", "lab_hours": "D3", "theory_subjects": "E3"}},
    {"row": 4, "cells": {"name": "A4", "designation": "B4", "theory_hours": "C4", "lab_hours": "D4", "theory_subjects": "E4"}}],
    "skipped": [{"row": 1, "reason": "title"}, {"row": 2, "reason": "header"}]}


class Fake:
    """A pretend model: returns the replies in order (a dict is sent as JSON) and keeps the prompts."""
    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        reply = self.replies.pop(0)
        return reply if isinstance(reply, str) else json.dumps(reply)


def convert(make_book, ask, sheet=SHEET):
    return convert_sheet(make_book("in.xlsx", {"Sheet1": sheet}), "Sheet1", ask)


def test_values_are_read_from_the_cited_cells(make_book):
    result = convert(make_book, Fake(FILL))
    assert result["kind"] == "faculty" and result["asked"] == 1
    first = result["rows"][0]
    assert (first["name"], first["theory_hours"], first["lab_hours"]) == ("Dr. A. Example", 9, 6)
    assert first["theory_subjects"] == ["26BEPHY101", "26BEELY102"]
    assert first["faculty_id"] == "T001" and result["rows"][1]["faculty_id"] == "T002"
    assert first["source"] == {"file": "in.xlsx", "sheet": "Sheet1", "row": 3}


def test_a_value_the_ai_writes_itself_is_ignored(make_book):
    lying = json.loads(json.dumps(FILL))
    lying["rows"][0]["values"] = {"name": "Invented Person"}
    lying["rows"][0]["name"] = "Invented Person"
    assert convert(make_book, Fake(lying))["rows"][0]["name"] == "Dr. A. Example"


def test_a_clean_conversion_needs_one_call_and_notes_the_skipped_rows(make_book):
    result = convert(make_book, ask := Fake(FILL))
    assert len(ask.prompts) == 1
    assert [(n["kind"], n["row"]) for n in result["notes"]] == [("ai_skipped", 1), ("ai_skipped", 2)]
    # the sheet has no department column; the AI was told not to guess, so it stays blank for the coordinator
    assert [(p["row"], p["key"]) for p in result["problems"]] == [(1, "department"), (2, "department")]


def test_json_in_a_code_fence_is_accepted(make_book):
    assert len(convert(make_book, Fake("```json\n" + json.dumps(FILL) + "\n```"))["rows"]) == 2


def test_the_prompt_has_our_columns_the_rules_and_the_cells(make_book):
    ask = Fake(FILL)
    convert(make_book, ask)
    prompt = ask.prompts[0]
    assert "faculty: faculty_id*, name*" in prompt and "Never guess" in prompt
    assert "A3: Dr. A. Example" in prompt and 'Sheet "Sheet1"' in prompt


def test_a_cited_cell_in_another_row_is_not_used_and_is_noted(make_book):
    wrong = json.loads(json.dumps(FILL))
    wrong["rows"][0]["cells"]["name"] = "A4"
    wrong["rows"][0]["cells"]["lab_hours"] = "D3"
    result = convert(make_book, Fake(wrong, FILL))
    # the retry cites properly, so the row is fixed and the note is gone
    assert result["rows"][0]["name"] == "Dr. A. Example" and result["asked"] == 2
    assert [n for n in result["notes"] if n["kind"] == "bad_cite"] == []


def test_a_cell_that_is_empty_or_missing_gives_a_note_and_no_value(make_book):
    broken = json.loads(json.dumps(FILL))
    broken["rows"][0]["cells"]["name"] = "H3"
    result = convert(make_book, Fake(broken, broken))
    assert "name" not in result["rows"][0]
    assert ("bad_cite", 3) in [(n["kind"], n["row"]) for n in result["notes"]]


def test_a_column_that_is_not_ours_is_noted(make_book):
    odd = json.loads(json.dumps(FILL))
    odd["rows"][0]["cells"]["shoe_size"] = "A3"
    result = convert(make_book, Fake(odd, odd))
    assert any("shoe_size" in n["reason"] for n in result["notes"])


def test_a_source_row_with_no_row_and_no_reason_is_asked_again(make_book):
    first = {**FILL, "rows": FILL["rows"][:1]}
    second = {"kind": "faculty", "rows": FILL["rows"][1:], "skipped": []}
    ask = Fake(first, second)
    result = convert(make_book, ask)
    assert [r["source"]["row"] for r in result["rows"]] == [3, 4] and result["asked"] == 2
    assert "- row 4: no row and no reason was given" in ask.prompts[1] and "- row 3" not in ask.prompts[1]


def test_a_row_still_missing_after_the_retry_is_noted_not_converted(make_book):
    first = {**FILL, "rows": FILL["rows"][:1]}
    result = convert(make_book, Fake(first, {"kind": "faculty", "rows": [], "skipped": []}))
    assert ("not_converted", 4) in [(n["kind"], n["row"]) for n in result["notes"]]


def test_a_problem_found_by_the_verifier_is_sent_back_with_its_reason(make_book):
    bad = json.loads(json.dumps(FILL))
    bad["rows"][1]["cells"]["theory_hours"] = "B4"  # points at "Lecturer"
    ask = Fake(bad, FILL)
    result = convert(make_book, ask)
    assert "row 4: theory_hours is 'Lecturer', not a number" in ask.prompts[1]
    assert result["rows"][1]["theory_hours"] == 6


def test_a_retry_that_is_no_better_is_not_kept(make_book):
    bad = json.loads(json.dumps(FILL))
    bad["rows"][1]["cells"]["theory_hours"] = "B4"
    worse = json.loads(json.dumps(bad))
    worse["rows"][1]["cells"]["lab_hours"] = "B4"
    result = convert(make_book, Fake(bad, worse))
    assert result["rows"][1]["theory_hours"] == "Lecturer" and result["rows"][1]["lab_hours"] == 0


def test_an_unreadable_reply_is_asked_again_and_can_recover(make_book):
    result = convert(make_book, Fake("sorry, I cannot do that", FILL))
    assert result["asked"] == 2 and len(result["rows"]) == 2


def test_an_unreadable_reply_twice_gives_no_rows_and_notes_every_row(make_book):
    result = convert(make_book, Fake("no", {"kind": "canteen"}))
    assert result["kind"] is None and result["rows"] == [] and result["problems"] == []
    assert [n["kind"] for n in result["notes"]] == ["not_converted"] * 4


def test_the_retry_cannot_change_a_rows_that_was_fine(make_book):
    first = {**FILL, "rows": FILL["rows"][:1]}
    other = json.loads(json.dumps(FILL))
    other["rows"] = [{"row": 3, "cells": {"name": "A4"}}, FILL["rows"][1]]
    result = convert(make_book, Fake(first, other))
    assert result["rows"][0]["name"] == "Dr. A. Example"


def test_build_prompt_lists_only_the_rows_to_redo():
    prompt = build_prompt("S", {"A1": "x"}, redo={7: ["a", "b"], 3: ["c"]})
    assert "- row 3: c\n- row 7: a; b" in prompt


def test_a_blank_the_sheet_never_had_does_not_cost_a_second_call(make_book):
    assert convert(make_book, ask := Fake(FILL))["asked"] == 1 and len(ask.prompts) == 1
