"""The AI converts one new or messy Excel sheet into our format (TB-04g).

The AI only points. For each row it says which cell holds each of our columns, and the program reads the
value from that cell, so the AI cannot invent a value. The program then checks every cited cell, makes sure
no source row was left out without a reason, and runs the row verifier. Rows that fail go back to the AI
once; the retry is kept only when the program finds it no worse. The AI never grades its own work, and
the coordinator still confirms the result.

`ask(prompt)` is any function that sends the prompt to a model and returns its text, so tests use a fake.
"""
import json
import os
import re

from openpyxl.utils.cell import coordinate_from_string

from timetable_builder.engine.data.data_format import SHEETS
from timetable_builder.engine.reading.cell_dump import by_rows, dump_text, read_cells
from timetable_builder.engine.reading.reading_helpers import clean_value, note
from timetable_builder.engine.reading.row_verifier import verify


def build_prompt(sheet, cells, redo=None):
    """The question for the model. `redo` ({source row: [reasons]}) asks it to convert only those rows again."""
    kinds = "\n".join(f"- {kind}: " + ", ".join(key + ("*" if needed else "") for key, needed in columns)
                      for kind, columns in SHEETS.items())
    lines = [
        "You convert one sheet of a university file into our format.",
        "Our format (* means needed):", kinds,
        "Reply with JSON only:",
        '{"kind": "<one of the kinds above>",',
        ' "rows": [{"row": <source row number>, "cells": {"<our column>": "<cell address>"}}],',
        ' "skipped": [{"row": <source row number>, "reason": "<why this row is not data>"}]}',
        "Rules:",
        "- Do not copy values. Give the address of the cell that holds each value; the program reads it from there.",
        "- Use only our column names, and only cells from the same row as the row number. Leave a column out if the sheet has no cell for it. Never guess.",
        "- Every source row must be in rows or in skipped.",
    ]
    if redo:
        lines.append("Convert ONLY these rows again, because the program found problems with them:")
        lines += [f"- row {row}: " + "; ".join(reasons) for row, reasons in sorted(redo.items())]
    lines += [f'Sheet "{sheet}":', dump_text(cells)]
    return "\n".join(lines)


def _parse(text):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(text).strip())
    try:
        reply = json.loads(text)
    except ValueError:
        return None
    return reply if isinstance(reply, dict) and reply.get("kind") in SHEETS else None


def _row_of(address):
    try:
        return coordinate_from_string(str(address).upper())[1]
    except Exception:  # openpyxl raises its own error type for a bad address
        return None


def _read_reply(reply, cells, file, sheet):
    """Turn a parsed reply into ({source row: (row, notes)}, {source row: reason})."""
    kind, columns = reply["kind"], {key for key, _ in SHEETS[reply["kind"]]}
    rows, skipped = {}, {}
    for item in reply.get("rows") or []:
        if not isinstance(item, dict) or not isinstance(item.get("row"), int) or item["row"] in rows:
            continue
        number, values, notes = item["row"], {}, []
        for key, address in (item.get("cells") or {}).items():
            address = str(address).upper()
            if key not in columns:
                notes.append(note("bad_cite", sheet, number, f"{key} is not one of our columns"))
            elif _row_of(address) != number:
                notes.append(note("bad_cite", sheet, number, f"{address} is not in row {number} (cited for {key})"))
            elif address not in cells:
                notes.append(note("bad_cite", sheet, number, f"{address} is empty (cited for {key})"))
            else:
                values[key] = clean_value(kind, key, cells[address])
        if values:
            rows[number] = ({**{k: v for k, v in values.items() if v is not None},
                             "source": {"file": file, "sheet": sheet, "row": number}}, notes)
    for item in reply.get("skipped") or []:
        if isinstance(item, dict) and isinstance(item.get("row"), int):
            skipped[item["row"]] = str(item.get("reason", ""))
    return rows, skipped


def _fixable(kind, row):
    """Verifier problems a second look could fix. A blank is not one: the AI is told never to guess, so a
    column the sheet lacks stays blank and goes to the coordinator."""
    return [p for p in verify(kind, [row]) if p["kind"] != "missing"]


def _score(kind, row, notes):
    return len(_fixable(kind, row)) + len(notes)


def convert_sheet(path, sheet, ask, file_name=None):
    """Convert one sheet of the Excel file at `path`. Returns
    {"kind", "rows", "problems", "notes", "asked"}: rows in our format, the verifier's problems for them,
    notes for everything not converted or not trusted, and how many times the AI was asked.

    ponytail: one kind per sheet, and the whole sheet goes in one prompt (no chunking for very long sheets).
    """
    file = file_name or os.path.basename(str(path))
    cells = read_cells(path)[sheet]
    source_rows = list(by_rows(cells))
    asked = 0

    def attempt(redo=None):
        nonlocal asked
        asked += 1
        reply = _parse(ask(build_prompt(sheet, cells, redo)))
        return (reply, *_read_reply(reply, cells, file, sheet)) if reply else (None, {}, {})

    reply, rows, skipped = attempt()
    kind = reply["kind"] if reply else None

    def weak(number):
        """Why a source row is not good enough yet: reasons for the retry prompt."""
        if number in rows:
            row, notes = rows[number]
            return [n["reason"] for n in notes] + [p["reason"] for p in _fixable(kind, row)]
        return [] if number in skipped else ["no row and no reason was given"]

    redo = {n: weak(n) for n in source_rows if weak(n)} if reply else {n: ["the reply could not be read"] for n in source_rows}
    if redo:
        again, more_rows, more_skipped = attempt(redo)
        if again and (kind is None or again["kind"] == kind):
            kind = again["kind"]
            for number in redo:
                old = rows.get(number)
                new = more_rows.get(number)
                if new and (old is None or _score(kind, *new) <= _score(kind, *old)):
                    rows[number] = new
                    skipped.pop(number, None)
                elif number in more_skipped and old is None:
                    skipped[number] = more_skipped[number]

    notes = []
    for number in source_rows:
        if number in rows:
            notes += rows[number][1]
        elif number in skipped:
            notes.append(note("ai_skipped", sheet, number, skipped[number]))
        else:
            notes.append(note("not_converted", sheet, number, "the AI gave no row and no reason for it"))
    data = [rows[n][0] for n in source_rows if n in rows]
    if kind == "faculty":  # temporary IDs in file order, as the direct readers do; combining renumbers them
        data = [{"faculty_id": f"T{i:03d}", **row} for i, row in enumerate(data, start=1)]
    return {"kind": kind, "rows": data, "problems": verify(kind, data) if kind else [], "notes": notes, "asked": asked}
