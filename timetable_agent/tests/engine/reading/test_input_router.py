"""Tests for engine/reading/input_router.py."""
import json

from timetable_builder.engine.reading.input_router import convert_file, route

from support.fixture_files import write_converted_file

FACULTY_HEAD = ["Sl.No", "Name of the Faculty", "Designation", "Theory (hours)", "SUBJECT HANDLED",
                "Lab (Hours)", "SUBJECT HANDLED", "Total (Units)"]
KNOWN = [["Department: ECE"], FACULTY_HEAD,
         [1, "Dr. A. Example", "Professor", 4, "26BEELY105", 2, "26BEELY105", 6],
         [2, "Ms. B. Sample", "Lecturer", 6, "26BEELY106", 0, None, 6]]
MESSY = [["Maths list"], ["Teacher", "Post", "Theory hrs", "Lab hrs"], ["Dr. C. Other", "Professor", 9, 3]]
AI_REPLY = {"kind": "faculty", "rows": [{"row": 3, "cells": {
    "name": "A3", "designation": "B3", "theory_hours": "C3", "lab_hours": "D3"}}],
    "skipped": [{"row": 1, "reason": "title"}, {"row": 2, "reason": "header"}]}


class Fake:
    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        reply = self.replies.pop(0); return reply if isinstance(reply, str) else json.dumps(reply)


def routes(plan):
    return {e["sheet"]: e["route"] for e in plan}


def test_each_sheet_gets_the_route_it_deserves(make_book, tmp_path):
    ours = write_converted_file(tmp_path / "o.xlsx", {"rooms": [{"room": "A1", "type": "Class", "department": "CSE", "seats": 60}]})
    path = make_book("m.xlsx", {"ECE": KNOWN, "Misc": MESSY, "Empty": {}})
    assert routes(route(path)) == {"ECE": "known_layout", "Misc": "ai_sheet", "Empty": "empty"}
    assert routes(route(ours)) == {"Rooms": "template"}


def test_the_problems_sheet_of_a_converted_file_is_ignored(tmp_path):
    rows = [{"room": "A1", "type": "Class", "seats": 60}]  # no department, so there is a Problems sheet
    path = write_converted_file(tmp_path / "o.xlsx", {"rooms": rows},
                                [{"sheet": "rooms", "row": 1, "kind": "missing", "key": "department", "reason": "x", "source": None}])
    assert routes(route(path)) == {"Rooms": "template", "Problems": "ignored"}


def test_other_file_types_are_planned_by_type(tmp_path):
    for name, expected in [("a.pdf", "pdf"), ("a.png", "image"), ("a.txt", "text"), ("a.mp3", "unsupported")]:
        (tmp_path / name).write_bytes(b"x")
        assert [e["route"] for e in route(tmp_path / name)] == [expected]


def test_a_known_layout_is_read_by_the_program_and_the_ai_is_not_asked(make_book):
    ask = Fake()
    result = convert_file(make_book("f.xlsx", {"ECE": KNOWN}), ask)
    assert [r["name"] for r in result["data"]["faculty"]] == ["Dr. A. Example", "Ms. B. Sample"]
    assert result["asked"] == 0 and ask.prompts == []
    assert result["plan"][0]["rows"] == 2


def test_an_unknown_sheet_goes_to_the_ai(make_book):
    ask = Fake(AI_REPLY)
    result = convert_file(make_book("f.xlsx", {"Misc": MESSY}), ask)
    assert result["data"]["faculty"][0]["name"] == "Dr. C. Other"
    assert result["asked"] == 1 and result["plan"][0]["route"] == "ai_sheet" and result["plan"][0]["asked"] == 1


def test_sheets_on_different_routes_are_combined_and_faculty_ids_do_not_collide(make_book):
    result = convert_file(make_book("f.xlsx", {"ECE": KNOWN, "Misc": MESSY}), Fake(AI_REPLY))
    assert [(r["faculty_id"], r["name"]) for r in result["data"]["faculty"]] == [
        ("T001", "Dr. A. Example"), ("T002", "Ms. B. Sample"), ("T003", "Dr. C. Other")]
    assert not [p for p in result["problems"] if p["kind"] == "duplicate_id"]


def test_ids_in_our_own_layout_are_kept_and_other_routes_number_after_them(make_book, tmp_path):
    ours = {"faculty_id": "T007", "name": "Dr. Z", "department": "Physics", "designation": "Professor",
            "theory_hours": 1, "lab_hours": 0, "theory_subjects": ["26BEPHY101"]}
    book = write_converted_file(tmp_path / "o.xlsx", {"faculty": [ours]})
    import openpyxl
    wb = openpyxl.load_workbook(book)
    sheet = wb.create_sheet("Misc")
    for r, row in enumerate(MESSY, 1):
        for c, v in enumerate(row, 1):
            sheet.cell(r, c, v)
    wb.save(book)
    result = convert_file(book, Fake(AI_REPLY))
    assert [r["faculty_id"] for r in result["data"]["faculty"]] == ["T007", "T008"]


def test_a_known_sheet_the_program_cannot_read_goes_to_the_ai(make_book):
    # it looks like a faculty sheet, but the names are not in the column the program expects
    odd = [["Department: ECE"], FACULTY_HEAD, [1, None, "Professor", 4, "26BEELY105", 2, "26BEELY105", 6]]
    path = make_book("f.xlsx", {"Odd": odd})
    assert route(path)[0]["route"] == "known_layout"
    reply = {"kind": "faculty", "rows": [{"row": 3, "cells": {"name": "C3", "theory_hours": "D3"}}],
             "skipped": [{"row": 1, "reason": "title"}, {"row": 2, "reason": "header"}]}
    result = convert_file(path, ask := Fake(reply))
    assert result["plan"][0]["route"] == "ai_sheet" and "program could not read" in result["plan"][0]["reason"]
    assert result["asked"] == 1 and result["data"]["faculty"][0]["name"] == "Professor"
    assert not [n for n in result["notes"] if n["kind"] == "skipped_row"]  # the program's notes for that sheet are dropped


def test_a_problem_in_a_program_read_row_is_reported_and_the_ai_is_not_asked(make_book):
    rows = [["Department: ECE"], FACULTY_HEAD, [1, "Dr. A", "Professor", 4, "26BEELY105", 2, "26BEELY105", 9]]
    ask = Fake()
    result = convert_file(make_book("f.xlsx", {"ECE": rows}), ask)
    assert [p["kind"] for p in result["problems"]] == ["total_mismatch"] and ask.prompts == []


def test_a_note_about_part_of_a_sheet_is_kept_but_whole_sheet_notes_are_dropped(make_book):
    rooms = [["Class rooms", "Strength", "Department"], ["A101, A102", 60, "CSE"], [None], ["Lab room allotment"]]
    result = convert_file(make_book("f.xlsx", {"Rooms": rooms, "Misc": MESSY}), Fake(AI_REPLY))
    kinds = [(n["kind"], n["sheet"]) for n in result["notes"]]
    assert not [n for n in result["notes"] if n["kind"] == "not_read" and n["row"] is None]
    assert ("ai_skipped", "Misc") in kinds


def test_a_pdf_without_a_reader_is_noted_and_with_a_reader_is_used(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"x")
    none = convert_file(tmp_path / "a.pdf", Fake())
    assert none["data"] == {} and [n["kind"] for n in none["notes"]] == ["no_reader"]
    row = {"room": "A1", "type": "Class", "department": "CSE", "seats": 60, "source": {"file": "a.pdf", "sheet": None, "row": 1}}
    seen = []
    def reader(path):
        seen.append(path)
        return {"kind": "rooms", "rows": [row], "problems": [], "notes": [], "asked": 2}
    result = convert_file(tmp_path / "a.pdf", Fake(), readers={"pdf": reader})
    assert result["data"] == {"rooms": [row]} and result["asked"] == 2 and result["plan"][0]["rows"] == 1 and seen


def test_an_unsupported_file_is_noted(tmp_path):
    (tmp_path / "a.mp3").write_bytes(b"x")
    result = convert_file(tmp_path / "a.mp3", Fake())
    assert result["data"] == {} and result["notes"][0]["kind"] == "not_read"


def test_the_ai_failing_on_a_sheet_does_not_lose_the_other_sheets(make_book):
    result = convert_file(make_book("f.xlsx", {"ECE": KNOWN, "Misc": MESSY}), Fake("not json", "not json"))
    assert len(result["data"]["faculty"]) == 2 and result["asked"] == 2
    assert [n["kind"] for n in result["notes"] if n["sheet"] == "Misc"] == ["not_converted"] * 3
