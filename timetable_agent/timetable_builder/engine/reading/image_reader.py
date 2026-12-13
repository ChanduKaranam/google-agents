"""The AI reads a picture, scan or PDF into our format (TB-04j).

A picture has nothing the program can look a value up in, so the check is a second, independent reading:
the AI reads the whole picture twice (the second time from the last row to the first), and the program
compares the two reading cell by cell. Cells where they agree are kept. Cells where they differ, or that the
AI marked unclear, get one more look at just those cells; a value is kept only if that look agrees with
one of the two earlier readings, otherwise the cell is left blank and the candidates are listed. The
verifier still runs, so a total that does not add up shows even when both readings agree. The AI never
grades its own work, and the coordinator ALWAYS confirms the result, with the rows shown beside the picture.

`see(prompt, path)` is any function that sends the prompt and the picture or PDF at `path` to a model and
returns its text, so tests use a fake.
"""
import json
import os
import re

from timetable_builder.engine.data.data_format import SHEETS
from timetable_builder.engine.reading.ai_conversion import _parse
from timetable_builder.engine.reading.reading_helpers import clean_value, note
from timetable_builder.engine.reading.row_verifier import verify

_FILES = {".png", ".jpg", ".jpeg", ".webp", ".heic", ".pdf"}


def _format_text():
    return "\n".join(f"- {kind}: " + ", ".join(key + ("*" if needed else "") for key, needed in columns)
                     for kind, columns in SHEETS.items())


def build_prompt(reverse=False):
    """The question for a full reading. `reverse` asks for the rows from the last to the first."""
    return "\n".join([
        "You read a picture, scan or PDF from a university timetable coordinator and convert its table into our format.",
        "Our format (* means needed):", _format_text(),
        "Reply with JSON only:",
        '{"kind": "<one of the kinds above>",',
        ' "rows": [{"n": <row number counting from the top of the table, starting at 1>, "page": <page number, if any>,',
        '           "values": {"<our column>": <value>}, "unclear": ["<our column you could not read>"]}]}',
        "Rules:",
        "- Copy each value exactly as it is written (numbers as numbers).",
        "- Use only our column names. Leave a column out if the picture does not show it. Never guess: if you cannot read a value, list its column in unclear.",
        "- Only data rows: leave out titles, headings and totals rows.",
        "- List the rows from the " + ("LAST row to the FIRST row." if reverse else "first row to the last row."),
    ])


def build_lookup_prompt(kind, cells):
    """The question for the tie-break look. `cells` is [{"n", "key", "candidates"}]."""
    lines = [f"- row {c['n']}, {c['key']}: read as " + " and as ".join(repr(x) for x in c["candidates"]) for c in cells]
    return "\n".join([
        f"Look at the picture again. It holds {kind} rows in our format. Two earlier readings disagree on these cells, or could not read them:",
        *lines,
        'Read only these cells. Reply with JSON only: {"cells": [{"n": <row number>, "key": "<our column>", "value": <value, or null if you cannot read it>}]}',
        "Row numbers count from the top of the table, starting at 1. Never guess.",
    ])


def _read_reply(reply, forward):
    """{n: {"values": {key: cleaned value}, "unclear": {keys}, "page": page}} and notes about odd columns."""
    kind, columns = reply["kind"], {key for key, _ in SHEETS[reply["kind"]]}
    rows, notes, items = {}, [], [i for i in reply.get("rows") or [] if isinstance(i, dict)]
    for position, item in enumerate(items, start=1):
        n = item["n"] if isinstance(item.get("n"), int) else (position if forward else len(items) - position + 1)
        if n in rows:
            continue
        values, bad = {}, []
        for key, raw in (item.get("values") or {}).items():
            if key not in columns:
                bad.append(key)
                continue
            value = clean_value(kind, key, raw)
            if value is not None:
                values[key] = value
        notes += [note("bad_value", None, n, f"{key} is not one of our columns") for key in bad]
        unclear = {k for k in item.get("unclear") or [] if k in columns}
        rows[n] = {"values": {k: v for k, v in values.items() if k not in unclear}, "unclear": unclear, "page": item.get("page")}
    return rows, notes


def _full_reading(see, path, reverse):
    """One full reading, asked again once if the reply cannot be read. Returns ((reply, rows, notes) or None, calls)."""
    for calls in (1, 2):
        reply = _parse(see(build_prompt(reverse), path))
        if reply:
            rows, notes = _read_reply(reply, forward=not reverse)
            return (reply, rows, notes), calls
    return None, 2


def _lookup(text):
    """{(n, key): value} from a tie-break reply; empty if the reply cannot be read."""
    try:
        reply = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", str(text).strip()))
    except ValueError:
        return {}
    cells = reply.get("cells") if isinstance(reply, dict) else None
    return {(c["n"], c["key"]): c.get("value") for c in cells or [] if isinstance(c, dict) and "n" in c and "key" in c}


def read_picture(path, see, name=None):
    """Read the picture or PDF at `path`. Returns {"kind", "rows", "problems", "notes", "asked", "confirm"}
    like the other AI readers; `confirm` is always True. A row's source row is its number from the top of the
    table, and its source sheet is "page N" when the AI says which page.

    ponytail: one kind and one table per picture, and the tie-break look only covers disagreeing cells; a wrong
    value that both readings repeat is left to the verifier and the coordinator.
    """
    file = name or os.path.basename(str(path))
    first, calls_one = _full_reading(see, path, reverse=False)
    second, calls_two = _full_reading(see, path, reverse=True)
    asked = calls_one + calls_two
    if first is None and second is None:
        return {"kind": None, "rows": [], "problems": [], "asked": asked, "confirm": True,
                "notes": [note("not_read", None, None, "the AI reply could not be read, twice for each reading")]}
    notes = []
    if first is None or second is None:
        first = first or second
        second = None
        notes.append(note("single_reading", None, None, "only one reading could be used, so nothing was cross-checked"))
    elif first[0]["kind"] != second[0]["kind"]:
        notes.append(note("single_reading", None, None, "the two readings disagree on what the table is, so the first is used alone"))
        second = None
    kind, rows_one, found = first[0]["kind"], first[1], first[2]
    rows_two = second[1] if second else None
    notes += found

    merged, unsure = {}, []
    for n in sorted(rows_one.keys() | (rows_two or {}).keys()):
        one, two = rows_one.get(n), (rows_two or {}).get(n)
        if one is None or two is None:
            lone = one or two
            merged[n] = {"values": dict(lone["values"]), "page": lone["page"]}
            if second:
                notes.append(note("row_in_one_reading", None, n, "only one of the two readings found this row"))
            continue
        values = {}
        for key in sorted(one["values"].keys() | two["values"].keys() | one["unclear"] | two["unclear"]):
            a, b = one["values"].get(key), two["values"].get(key)
            if a is not None and a == b:
                values[key] = a
            else:
                unsure.append({"n": n, "key": key, "candidates": [x for x in (a, b) if x is not None]})
        merged[n] = {"values": values, "page": one["page"] or two["page"]}

    if unsure:
        asked += 1
        looked = _lookup(see(build_lookup_prompt(kind, unsure), path))
        for cell in unsure:
            value = clean_value(kind, cell["key"], looked.get((cell["n"], cell["key"])))
            if value is not None and value in cell["candidates"]:
                merged[cell["n"]]["values"][cell["key"]] = value
            else:
                notes.append({**note("unsure_cell", None, cell["n"], f"{cell['key']}: the readings did not settle on a value"),
                              "key": cell["key"], "candidates": cell["candidates"] + ([value] if value is not None and value not in cell["candidates"] else [])})

    rows = []
    for n, row in sorted(merged.items()):
        page = f"page {row['page']}" if row["page"] else None
        rows.append({**row["values"], "source": {"file": file, "sheet": page, "row": n}})
    if kind == "faculty":  # temporary IDs in reading order; combining renumbers them
        rows = [{"faculty_id": f"T{i:03d}", **row} for i, row in enumerate(rows, start=1)]
    return {"kind": kind, "rows": rows, "problems": verify(kind, rows), "notes": notes, "asked": asked, "confirm": True}


def image_reader(see):
    """A reader for the router: `readers={"image": image_reader(see), "pdf": image_reader(see)}`."""
    def read(path):
        if os.path.splitext(str(path))[1].lower() not in _FILES:
            raise ValueError(f"not a picture or PDF: {path}")
        return read_picture(path, see)
    return read
