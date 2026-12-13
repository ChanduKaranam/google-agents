"""Decide which route each part of an uploaded file takes, and run it (TB-04h).

| Part of the file                          | Route                                    |
|-------------------------------------------|------------------------------------------|
| Sheet in our layout                       | the program reads it (template_reader)   |
| Sheet in a layout we know                 | the program reads it (known_layout_reader)|
| Any other Excel sheet                     | the AI points, the program reads (ai_conversion) |
| Typed text, PDF, image                    | the reader for that type, if there is one |

A sheet the program could not read at all goes to the AI instead. Nothing skips the checks: every route's rows
are verified, and the coordinator still confirms the result. The plan is plain data, so the agent can say
"read by the program" or "read by the AI" for each sheet.
"""
import re

from timetable_builder.engine.reading.ai_conversion import convert_sheet
from timetable_builder.engine.reading.file_profiler import profile
from timetable_builder.engine.reading.known_layout_reader import read_known_layout
from timetable_builder.engine.reading.reading_helpers import note
from timetable_builder.engine.reading.row_verifier import verify
from timetable_builder.engine.reading.template_reader import read_template

_SHEET_ROUTES = {"template": "template", "known": "known_layout"}
_IGNORED = {"problems", "read me"}  # the Problems sheet of a converted file; the Read me sheet of a review file


def route(path):
    """What would happen to each part of the file: [{"sheet", "route", "reason"}]. Does no reading of rows."""
    info = profile(path)
    if info["type"] == "excel":
        plan = []
        for sheet in info["sheets"]:
            if sheet["name"].strip().lower() in _IGNORED:
                plan.append({"sheet": sheet["name"], "route": "ignored", "reason": "notes of a file we made"})
            elif sheet["rows"] == 0:
                plan.append({"sheet": sheet["name"], "route": "empty", "reason": "nothing in the sheet"})
            elif sheet["match"] in _SHEET_ROUTES:
                plan.append({"sheet": sheet["name"], "route": _SHEET_ROUTES[sheet["match"]],
                             "reason": "our layout" if sheet["match"] == "template" else f"known layout: {sheet['layout']}"})
            else:
                plan.append({"sheet": sheet["name"], "route": "ai_sheet", "reason": "a layout we do not know"})
        return plan
    if info["type"] in ("text", "pdf", "image"):
        return [{"sheet": None, "route": info["type"], "reason": f"a {info['type']} file"}]
    return [{"sheet": None, "route": "unsupported", "reason": "this file type is not supported"}]


def _keep(notes):
    """Drop the readers' "not my layout" notes about whole sheets: another route handles those sheets."""
    return [n for n in notes if not (n["kind"] == "not_read" and n["row"] is None)]


def _rows_per_sheet(data):
    counts = {}
    for rows in data.values():
        for row in rows:
            name = (row.get("source") or {}).get("sheet")
            counts[name] = counts.get(name, 0) + 1
    return counts


def _renumber_faculty(parts):
    """Rows from the program or AI routes carry temporary IDs that would collide; number them after the IDs
    that came from our own layout (a corrected converted file keeps its IDs)."""
    used = [int(m[1]) for kind, rows, own in parts if kind == "faculty" and own
            for r in rows if (m := re.fullmatch(r"T(\d+)", str(r.get("faculty_id", ""))))]
    last = max(used, default=0)
    for kind, rows, own in parts:
        if kind == "faculty" and not own:
            for row in rows:
                last += 1
                row["faculty_id"] = f"T{last:03d}"


def convert_file(path, ask, readers=None, defaults=None):
    """Read one file by the routes in `route(path)`.

    `ask` is the AI function for `ai_sheet` routes (see ai_conversion). `readers` maps "text", "pdf" or "image" to a
    function(path) returning {"kind", "rows", "problems", "notes", "asked"}; a type with no reader is noted.
    `defaults` goes to the known-layout reader. Returns
    {"plan", "data", "problems", "notes", "asked"}; each plan entry also says how many rows came out of it.
    """
    plan, notes, asked, parts = route(path), [], 0, []
    for entry in plan:
        entry["rows"] = 0
    by_route = {entry["route"] for entry in plan}

    def program(read, route_name, own):
        data, found = read()
        counts = _rows_per_sheet(data)
        for entry in plan:
            if entry["route"] == route_name:
                entry["rows"] = counts.get(entry["sheet"], 0)
                if entry["rows"] == 0 and route_name != "template":  # the program could not read it at all: give it to the AI
                    entry.update(route="ai_sheet", reason="the program could not read this sheet")
                    found = [n for n in found if n["sheet"] != entry["sheet"]]
        notes.extend(_keep(found))
        parts.extend((kind, rows, own) for kind, rows in data.items() if rows)

    if "template" in by_route:
        program(lambda: read_template(path), "template", True)
    if "known_layout" in by_route:
        program(lambda: read_known_layout(path, defaults), "known_layout", False)
    for entry in plan:
        if entry["route"] == "ai_sheet":
            result = convert_sheet(path, entry["sheet"], ask)
            entry.update(rows=len(result["rows"]), asked=result["asked"])
            asked += result["asked"]
            notes.extend(result["notes"])
            if result["kind"] and result["rows"]:
                parts.append((result["kind"], result["rows"], False))
        elif entry["route"] in ("text", "pdf", "image"):
            reader = (readers or {}).get(entry["route"])
            if reader is None:
                notes.append(note("no_reader", None, None, f"no reader for {entry['route']} files yet"))
                continue
            result = reader(path)
            entry.update(rows=len(result["rows"]), asked=result["asked"])
            asked += result["asked"]
            notes.extend(result["notes"])
            if result["kind"] and result["rows"]:
                parts.append((result["kind"], result["rows"], False))
        elif entry["route"] == "unsupported":
            notes.append(note("not_read", None, None, entry["reason"]))
    _renumber_faculty(parts)
    data = {}
    for kind, rows, _ in parts:
        data.setdefault(kind, []).extend(rows)
    problems = [p for kind in data for p in verify(kind, data[kind])]
    return {"plan": plan, "data": data, "problems": problems, "notes": notes, "asked": asked}
