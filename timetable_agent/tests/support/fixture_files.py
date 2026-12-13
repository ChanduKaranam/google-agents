"""Test helper: write rows in our format as an Excel file, the way a coordinator's file in our template looks.

One sheet per kind, with our column keys as headers (so the profiler recognises it as our template),
then `source` and `note` columns. Doubtful cells are coloured and the reason goes in the note.
"""
import openpyxl
from openpyxl.styles import Font, PatternFill

from timetable_builder.engine.data.data_format import SHEETS

_DOUBT = PatternFill("solid", fgColor="FFEB9C")
_EXTRA = ("source", "note")


def _title(sheet):
    return sheet.replace("_", " ").capitalize()


def _text(value):
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    if isinstance(value, dict):  # a source: file, sheet, row
        return " / ".join(str(value[k]) for k in ("file", "sheet", "row") if value.get(k) is not None)
    return value


def write_converted_file(path, data, problems=()):
    """Write `data` ({sheet: [row dicts]}) to `path`; `problems` are the verifier's. Returns `path`."""
    if not data:
        raise ValueError("nothing to write")
    book = openpyxl.Workbook()
    book.remove(book.active)
    for sheet, rows in data.items():
        keys = [key for key, _ in SHEETS[sheet]]  # KeyError for an unknown sheet
        note_column = len(keys) + 2
        page = book.create_sheet(_title(sheet))
        page.append(keys + list(_EXTRA))
        for cell in page[1]:
            cell.font = Font(bold=True)
        for row in rows:
            page.append([_text(row.get(key)) for key in keys] + [_text(row.get("source")), None])
        for problem in (p for p in problems if p["sheet"] == sheet):
            line = problem["row"] + 1  # the header is line 1
            column = keys.index(problem["key"]) + 1 if problem["key"] in keys else note_column
            page.cell(line, column).fill = _DOUBT
            note = page.cell(line, note_column)
            note.value = f"{note.value}; {problem['reason']}" if note.value else problem["reason"]
    if problems:
        page = book.create_sheet("Problems")
        page.append(["sheet", "row", "kind", "key", "reason", "source"])
        for p in problems:
            page.append([p["sheet"], p["row"], p["kind"], p["key"], p["reason"], _text(p.get("source"))])
    book.save(path)
    return path
