"""The data as rows for the side panel's table (ui/screens.py draws it with Gemini Enterprise's own components; custom
pages in a frame are switched off in this Gemini Enterprise app, checked 10 Dec 2026).

Red = must fix, yellow = please check; each row carries its short remark. No ADK and no I/O here.
"""
import re

from timetable_builder.engine.data.data_format import SHEETS, needed
from timetable_builder.engine.data.doubt_words import word
from timetable_builder.engine.data.review_file import _ORDER, marks, sheet_title

TABS = _ORDER  # the same sheets, in the same order, as the review Excel file
_ALWAYS = {"faculty": ("lab_subjects",), "rooms": ("used_for",)}


def _text(value):
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    return "" if value is None else str(value)


def columns(data, sheet):
    """The required columns, and the optional ones the data uses."""
    rows = data.get(sheet) or []
    return [k for k, _ in SHEETS[sheet] if k in needed(sheet) or k in _ALWAYS.get(sheet, ()) or any(r.get(k) not in (None, "", []) for r in rows)]


def page_data(data, doubts, scope=None, every_column=False):
    """What the page shows, as plain data: {sheets: [{key, title, cols, rows, red, yellow}]}. A row: {n, cells: {key: text},
    marks: {key: [severity, remark]}, remark}. A suggested value for a blank cell is shown in the cell (yellow)."""
    found = marks(data, doubts, scope)
    sheets = []
    for kind in TABS:
        if kind == "labs" and not data.get("labs"):
            continue
        cols = [k for k, _ in SHEETS[kind]] if every_column else columns(data, kind)
        rows, red, yellow = [], 0, 0
        for n, row in enumerate(data.get(kind) or [], start=1):
            notes = found.get((kind, n), [])
            cells = {k: _text(row.get(k)) for k in cols}
            cell_marks = {}
            for key, severity, remark, filled, _short in notes:
                target = key if key in cols else cols[0]
                if filled is not None and key in cols:
                    cells[key] = _text(filled)
                old = cell_marks.get(target)
                sev = "red" if severity == "blocks" or (old and old[0] == "red") else "yellow"
                cell_marks[target] = [sev, (old[1] + "\n" if old else "") + remark]
            red += sum(1 for m in cell_marks.values() if m[0] == "red")
            yellow += sum(1 for m in cell_marks.values() if m[0] == "yellow")
            remark = "; ".join(dict.fromkeys(s for *_, s in notes))
            rows.append({"n": n, "cells": cells, "marks": cell_marks, "remark": remark})
        sheets.append({"key": kind, "title": sheet_title(kind), "cols": [{"key": k, "label": word(k).capitalize(), "needed": k in needed(kind)}
                                                                         for k in cols],
                       "rows": rows, "red": red, "yellow": yellow})
    return {"sheets": sheets}


FLAT = re.compile(r"^\s*Selected:\s*([A-Za-z_][\w]*)\s*(?:;\s*(.*))?$", re.S)


def flat_action(text):
    """Gemini Enterprise may pass a frame's action as text, "Selected: save_data; edits=...; changes=2". {name, context} or None."""
    found = FLAT.match(text or "")
    if not found:
        return None
    context = {}
    for piece in (found[2] or "").split(";"):
        if "=" in piece:
            key, value = piece.split("=", 1)
            context[key.strip()] = value.strip()
    return {"name": found[1], "context": context}
