"""Tests for engine/reading/text_input_reader.py."""
import json

import pytest

from timetable_builder.engine.reading.input_router import convert_file
from timetable_builder.engine.reading.text_input_reader import build_prompt, read_text, text_reader

TEXT = """Physics department
Dr. Rao, Professor, 9 theory hours, 6 lab hours, 26BEPHY101
Ms. Iyer, Lecturer, 6 theory hours, 0 lab hours, 26BEPHY102
"""
GOOD = {"kind": "faculty", "rows": [
    {"line": 2, "context": [1], "values": {"name": "Dr. Rao", "department": "Physics", "designation": "Professor",
                                           "theory_hours": 9, "lab_hours": 6, "theory_subjects": ["26BEPHY101"]}},
    {"line": 3, "context": [1], "values": {"name": "Ms. Iyer", "department": "Physics", "designation": "Lecturer",
                                           "theory_hours": 6, "lab_hours": 0, "theory_subjects": "26BEPHY102"}}],
    "skipped": [{"line": 1, "reason": "heading"}]}


class Fake:
    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        reply = self.replies.pop(0)
        return reply if isinstance(reply, str) else json.dumps(reply)


def edit(reply, mutate):
    copy = json.loads(json.dumps(reply))
    mutate(copy)
    return copy


def test_typed_text_becomes_rows_with_the_line_as_source():
    result = read_text(TEXT, Fake(GOOD), "chat")
    assert result["kind"] == "faculty" and result["asked"] == 1 and result["problems"] == []
    first = result["rows"][0]
    assert (first["faculty_id"], first["name"], first["department"], first["theory_hours"]) == ("T001", "Dr. Rao", "Physics", 9)
    assert first["theory_subjects"] == ["26BEPHY101"] and first["source"] == {"file": "chat", "sheet": None, "row": 2}
    assert result["rows"][1]["lab_hours"] == 0 and result["rows"][1]["theory_subjects"] == ["26BEPHY102"]


def test_the_prompt_numbers_the_lines_and_lists_our_columns():
    ask = Fake(GOOD)
    read_text(TEXT, ask)
    assert "1: Physics department" in ask.prompts[0] and "faculty: faculty_id*, name*" in ask.prompts[0]
    assert "Never guess" in ask.prompts[0]


def test_a_value_that_is_not_in_the_line_is_dropped_and_noted():
    made_up = edit(GOOD, lambda r: r["rows"][0]["values"].update(designation="Dean", lab_hours=12))
    result = read_text(TEXT, Fake(made_up, made_up))
    first = result["rows"][0]
    assert "designation" not in first and "lab_hours" not in first and first["theory_hours"] == 9
    reasons = [n["reason"] for n in result["notes"] if n["kind"] == "not_in_text"]
    assert any("'Dean'" in r for r in reasons) and any("12" in r for r in reasons)


def test_a_number_must_match_a_whole_number_in_the_line():
    result = read_text("Dr. Rao, 19 theory hours", Fake({"kind": "faculty", "rows": [
        {"line": 1, "values": {"name": "Dr. Rao", "theory_hours": 9}}], "skipped": []}, {"kind": "faculty", "rows": [], "skipped": []}))
    assert "theory_hours" not in result["rows"][0]


def test_a_department_in_a_heading_needs_that_line_as_context():
    no_context = edit(GOOD, lambda r: [row.pop("context") for row in r["rows"]])
    result = read_text(TEXT, Fake(no_context, no_context))
    assert all("department" not in row for row in result["rows"])
    assert [n for n in result["notes"] if n["kind"] == "not_in_text" and "Physics" in n["reason"]]


def test_a_name_matches_whatever_the_dots_spaces_and_case():
    reply = edit(GOOD, lambda r: r["rows"][0]["values"].update(name="DR RAO"))
    assert read_text(TEXT, Fake(reply))["rows"][0]["name"] == "DR RAO"


def test_a_column_that_is_not_ours_is_noted():
    odd = edit(GOOD, lambda r: r["rows"][0]["values"].update(shoe_size=9))
    result = read_text(TEXT, Fake(odd, odd))
    assert any("shoe_size" in n["reason"] for n in result["notes"])


def test_a_line_with_no_row_and_no_reason_is_asked_again():
    first = edit(GOOD, lambda r: r.update(rows=r["rows"][:1]))
    second = {"kind": "faculty", "rows": GOOD["rows"][1:], "skipped": []}
    ask = Fake(first, second)
    result = read_text(TEXT, ask)
    assert [r["source"]["row"] for r in result["rows"]] == [2, 3] and result["asked"] == 2
    assert "- line 3: no row and no reason was given" in ask.prompts[1] and "- line 2" not in ask.prompts[1]


def test_a_retry_that_is_no_better_is_not_kept():
    bad = edit(GOOD, lambda r: r["rows"][0]["values"].update(theory_hours="nine"))
    worse = edit(bad, lambda r: r["rows"][0]["values"].update(lab_hours="six"))
    result = read_text(TEXT, Fake(bad, worse))
    # the first reply lost one value ("nine"), the retry lost two, so the first stays
    assert "theory_hours" not in result["rows"][0] and result["rows"][0]["lab_hours"] == 6


def test_an_unreadable_reply_is_asked_again_and_can_recover():
    result = read_text(TEXT, Fake("sorry", GOOD))
    assert result["asked"] == 2 and len(result["rows"]) == 2


def test_an_unreadable_reply_twice_gives_no_rows_and_notes_every_line():
    result = read_text(TEXT, Fake("no", "no"))
    assert result["kind"] is None and result["rows"] == [] and [n["kind"] for n in result["notes"]] == ["not_converted"] * 3


def test_a_clean_conversion_costs_one_call_and_notes_the_skipped_heading():
    ask = Fake(GOOD)
    result = read_text(TEXT, ask)
    assert len(ask.prompts) == 1 and [(n["kind"], n["row"]) for n in result["notes"]] == [("ai_skipped", 1)]


def test_empty_text_costs_nothing():
    ask = Fake()
    result = read_text("  \n\n", ask)
    assert result["rows"] == [] and result["asked"] == 0 and ask.prompts == [] and result["notes"][0]["kind"] == "not_read"


def test_a_csv_row_with_a_header_line_works_the_same_way():
    csv = "name,department,theory_hours\nDr. Rao,Physics,9\n"
    reply = {"kind": "faculty", "rows": [{"line": 2, "values": {"name": "Dr. Rao", "department": "Physics", "theory_hours": 9}}],
             "skipped": [{"line": 1, "reason": "header"}]}
    assert read_text(csv, Fake(reply))["rows"][0]["theory_hours"] == 9


def test_a_text_file_is_read_through_the_router(tmp_path):
    path = tmp_path / "faculty.txt"
    path.write_text(TEXT)
    result = convert_file(path, Fake(), readers={"text": text_reader(Fake(GOOD))})
    assert [r["name"] for r in result["data"]["faculty"]] == ["Dr. Rao", "Ms. Iyer"]
    assert result["data"]["faculty"][0]["source"]["file"] == "faculty.txt" and result["asked"] == 1


def test_the_file_reader_refuses_other_file_types(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"x")
    with pytest.raises(ValueError):
        text_reader(Fake())(tmp_path / "a.pdf")


def test_build_prompt_lists_only_the_lines_to_redo():
    assert "- line 3: c\n- line 7: a; b" in build_prompt({1: "x"}, redo={7: ["a", "b"], 3: ["c"]})
