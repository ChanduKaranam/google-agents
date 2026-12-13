"""Uploaded files: finding them in a message and saving them to disk for the readers."""
import csv
import io

import openpyxl
import pytest

pytest.importorskip("google.adk")  # the agent package loads ADK

from timetable_builder.agent.uploads import collect, materialize  # noqa: E402


class Blob:
    def __init__(self, data, mime, name):
        self.data, self.mime_type, self.display_name = data, mime, name


class Part:
    def __init__(self, text=None, blob=None):
        self.text, self.inline_data = text, blob


def csv_bytes(rows):
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    return out.getvalue().encode("utf-8")


def sheet_parts(original, sheet, n, rows):
    name = f"{original}_Sheet{n}_{sheet}.csv"
    return [Part(f"\n<start_of_user_uploaded_file: {name}, original_filename: {original}, sheet_name: {sheet}>"),
            Part(blob=Blob(csv_bytes(rows), "text/csv", name)), Part(f"<end_of_user_uploaded_file: {name}>\n")]


def test_the_sheets_of_one_excel_file_are_collected_with_their_original_name_and_sheet():
    parts = [Part("check these")] + sheet_parts("Staff.xlsx", "CSE", 1, [["id"], ["T1"]]) + sheet_parts("Staff.xlsx", "ECE", 2, [["id"], ["T2"]])
    files = collect(parts)
    assert [(f["original"], f["sheet"]) for f in files] == [("Staff.xlsx", "CSE"), ("Staff.xlsx", "ECE")]


def test_csv_sheets_are_put_back_together_as_one_workbook_in_order(tmp_path):
    parts = sheet_parts("Staff.xlsx", "CSE", 1, [["id", "hours"], ["T1", "12"]]) + sheet_parts("Rooms.xlsx", "ROOMS", 1, [["room"], ["A1"]]) \
        + sheet_parts("Staff.xlsx", "ECE", 2, [["id", "hours"], ["T2", "10"]])
    made = materialize(collect(parts), str(tmp_path))
    assert [label for _, label in made] == ["Staff.xlsx", "Rooms.xlsx"]
    book = openpyxl.load_workbook(made[0][0])
    assert book.sheetnames == ["CSE", "ECE"] and [c.value for c in book["ECE"][2]] == ["T2", 10]


def test_numbers_stay_numbers_and_text_stays_text(tmp_path):
    made = materialize(collect(sheet_parts("A.xlsx", "S", 1, [["code", "hours", "rate", "id"], ["0123", "12", "1.5", "A922/A905"]])), str(tmp_path))
    row = [c.value for c in openpyxl.load_workbook(made[0][0])["S"][2]]
    assert row == ["0123", 12, 1.5, "A922/A905"]  # a leading zero is kept as text


def test_a_plain_file_is_written_as_it_came(tmp_path):
    parts = [Part("\n<start_of_user_uploaded_file: notes.pdf>"), Part(blob=Blob(b"%PDF-1", "application/pdf", "notes.pdf")),
             Part("<end_of_user_uploaded_file: notes.pdf>\n")]
    made = materialize(collect(parts), str(tmp_path))
    assert made[0][1] == "notes.pdf" and open(made[0][0], "rb").read() == b"%PDF-1"


def test_a_name_with_a_path_cannot_leave_the_folder(tmp_path):
    parts = [Part("\n<start_of_user_uploaded_file: ../../evil.txt>"), Part(blob=Blob(b"x", "text/plain", "../../evil.txt"))]
    path, _ = materialize(collect(parts), str(tmp_path))[0]
    assert path.startswith(str(tmp_path)) and path.endswith("evil.txt")


def test_a_message_without_files_gives_nothing():
    assert collect([Part("hi")]) == [] and collect([]) == [] and collect(None) == []


def test_a_csv_that_is_not_from_excel_is_read_as_its_own_workbook(tmp_path):
    parts = [Part("\n<start_of_user_uploaded_file: list.csv>"), Part(blob=Blob(csv_bytes([["room"], ["A1"]]), "text/csv", "list.csv"))]
    path, label = materialize(collect(parts), str(tmp_path))[0]
    assert label == "list.csv" and path.endswith(".xlsx") and openpyxl.load_workbook(path).sheetnames == ["list"]


def test_a_file_named_without_its_bytes_is_marked_as_a_stored_file():
    parts = [Part("\n<start_of_user_uploaded_file: resume.pdf>"), Part("<end_of_user_uploaded_file: resume.pdf>\n"),
             Part("\n<start_of_user_uploaded_file: b.pdf>")]
    assert [(f["name"], f["data"]) for f in collect(parts)] == [("resume.pdf", None), ("b.pdf", None)]


def test_a_review_file_sent_as_sheet_csvs_is_still_a_review_file(tmp_path):
    import openpyxl
    from timetable_builder.engine import session as tools
    from support.data import NoAI, full_data
    state = tools.new_state()
    state["inputs"] = {**state["inputs"], "data": full_data()}
    path = tools.make_review_file(state, str(tmp_path))["path"]
    name, parts = "Timetable data - review.xlsx", []
    for n, sheet in enumerate(openpyxl.load_workbook(path).worksheets, start=1):  # as Gemini Enterprise sends it: one CSV a sheet
        parts += sheet_parts(name, sheet.title, n, [["" if v is None else v for v in r] for r in sheet.iter_rows(values_only=True)])
    (tmp_path / "out").mkdir()
    (rebuilt, _), = materialize(collect(parts), str(tmp_path / "out"))
    fresh = tools.new_state()
    result = tools.read_file(fresh, rebuilt, NoAI())
    assert result["ok"] and result["review_file"]
    strip = lambda rows: [{k: v for k, v in r.items() if k not in ("source", "taken_as_zero") and v != []} for r in rows]
    for kind, rows in full_data().items():
        assert strip(fresh["inputs"]["data"][kind]) == strip(rows), kind
