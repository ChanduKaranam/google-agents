"""Combine what many files give us into one set of data (TB-04k).

Files can arrive in any order and on different days, and one kind of data can come from several files.
`add_input` merges one file's rows into the state: rows that describe the same thing are merged, rows that
disagree become conflicts for the coordinator to settle (never silently), and `checklist` says what is
still missing. Every function returns a new state and leaves the old one alone.
"""
import re

from timetable_builder.engine.data.data_format import SHEETS, lab_rooms
from timetable_builder.engine.reading.reading_helpers import clean_value

# What says two rows are the same thing across files. Faculty are matched by name and department, because
# each file numbers its teachers from T001 and the IDs would collide.
_IDENTITY = {
    "faculty": ("name", "department"),
    "sections": ("section",),
    "subjects": ("programme", "subject_code", "type"),
    "rooms": ("room",),
    "labs": ("short_name", "programme"),
    "time_grid": ("year", "period"),
}
_IGNORED = {"source", "also_in", "faculty_id", "taken_as_zero"}


def _blank(value):
    return value is None or (isinstance(value, str) and not value.strip()) or value == []


def _norm(value):
    """Compare text loosely: case, spaces and the dots in "Dr. A. Example" do not matter."""
    if isinstance(value, (list, tuple)):
        return [_norm(v) for v in value]
    if isinstance(value, str):
        return re.sub(r"\s+", " ", re.sub(r"[.,]", " ", value)).strip().casefold()
    return value


def _identity(kind, row):
    parts = [row.get(key) for key in _IDENTITY[kind]]
    return None if any(_blank(p) for p in parts) else tuple(_norm(p) for p in parts)


def _who(kind, row):
    if kind == "faculty":
        return [row["faculty_id"]]
    return [row.get(key) for key in _IDENTITY[kind]]


def _next_faculty_id(rows):
    numbers = [int(m[1]) for r in rows if (m := re.fullmatch(r"T(\d+)", str(r.get("faculty_id", ""))))]
    return f"T{max(numbers, default=0) + 1:03d}"


def new_state():
    return {"data": {}, "conflicts": [], "inputs": []}


def add_input(state, part, name):
    """Merge `part` ({kind: [rows]}, from one file) into `state`. Incoming faculty IDs are replaced by IDs that
    continue the existing numbering; a row already in the state keeps its ID."""
    data = {kind: [dict(row) for row in rows] for kind, rows in state["data"].items()}
    conflicts = [{**c, "candidates": list(c["candidates"])} for c in state["conflicts"]]
    report = {"name": name, "added": {}, "merged": {}, "conflicts": 0}
    for kind, incoming in part.items():
        if kind not in SHEETS:
            raise KeyError(kind)
        rows = data.setdefault(kind, [])
        earlier = {}
        for row in rows:  # only rows from earlier files can match, so a repeat inside one file stays a repeat
            ident = _identity(kind, row)
            if ident is not None:
                earlier.setdefault(ident, row)
        for new in map(dict, incoming):
            ident = _identity(kind, new)
            match = earlier.get(ident) if ident is not None else None
            if match is None:
                if kind == "faculty":
                    new["faculty_id"] = _next_faculty_id(rows)
                rows.append(new)
                report["added"][kind] = report["added"].get(kind, 0) + 1
                continue
            report["merged"][kind] = report["merged"].get(kind, 0) + 1
            for key, value in new.items():
                if key in _IGNORED or _blank(value):
                    continue
                if _blank(match.get(key)) or key in match.get(TAKEN_AS_ZERO, []):  # a real value replaces a blank taken as 0
                    match[key] = value
                    if key in match.get(TAKEN_AS_ZERO, []):
                        match[TAKEN_AS_ZERO] = [k for k in match[TAKEN_AS_ZERO] if k != key]
                elif _norm(match[key]) != _norm(value):
                    who = _who(kind, match)
                    found = next((c for c in conflicts if (c["sheet"], c["who"], c["key"]) == (kind, who, key)), None)
                    if found is None:
                        found = {"sheet": kind, "who": who, "key": key,
                                 "candidates": [{"value": match[key], "source": match.get("source")}]}
                        conflicts.append(found)
                    found["candidates"].append({"value": value, "source": new.get("source")})
                    report["conflicts"] += 1
            if new.get("source") is not None:
                match.setdefault("also_in", []).append(new["source"])
    zeroed = _blank_hours_as_zero(data.get("faculty") or [])
    if zeroed:
        report["taken_as_zero"] = zeroed
    return {"data": data, "conflicts": conflicts, "inputs": state["inputs"] + [report]}


def replace_kinds(state, part, name):
    """The coordinator's corrected review file: its sheets REPLACE those kinds (an edited sheet is the whole truth, so nothing is
    merged and old conflicts about those kinds are dropped). Faculty without an ID get new ones."""
    data = {kind: [dict(row) for row in rows] for kind, rows in state["data"].items()}
    report = {"name": name, "added": {}, "merged": {}, "conflicts": 0, "replaced": []}
    for kind, rows in part.items():
        if kind not in SHEETS:
            raise KeyError(kind)
        rows = [dict(r) for r in rows]
        if kind == "faculty":
            used = set()
            for row in rows:
                if _blank(row.get("faculty_id")) or row["faculty_id"] in used:
                    row["faculty_id"] = _next_faculty_id(rows)
                used.add(row["faculty_id"])
        data[kind] = rows
        report["added"][kind] = len(rows)
        report["replaced"].append(kind)
    zeroed = _blank_hours_as_zero(data.get("faculty") or [])
    if zeroed:
        report["taken_as_zero"] = zeroed
    conflicts = [c for c in state["conflicts"] if c["sheet"] not in part]
    return {"data": data, "conflicts": conflicts, "inputs": state["inputs"] + [report]}


TAKEN_AS_ZERO = "taken_as_zero"
_HOURS = ("theory_hours", "lab_hours")


def _blank_hours_as_zero(faculty):
    """A teacher with blank theory (or lab) hours teaches no theory (or no labs): the hours become 0 and the row remembers it,
    so the coordinator is told and a later file with real hours replaces the 0. Returns {key: rows changed}."""
    counts = {}
    for row in faculty:
        for key in _HOURS:
            if _blank(row.get(key)):
                row[key] = 0
                row[TAKEN_AS_ZERO] = row.get(TAKEN_AS_ZERO, []) + [key]
                counts[key] = counts.get(key, 0) + 1
    return counts


def resolve(state, sheet, who, key, value):
    """The coordinator settles a conflict: the cell takes `value` (blank clears it) and the conflict closes."""
    who = list(who)
    found = next((c for c in state["conflicts"] if (c["sheet"], c["who"], c["key"]) == (sheet, who, key)), None)
    if found is None:
        raise KeyError(f"no conflict on {sheet} {who} {key}")
    data = {kind: [dict(row) for row in rows] for kind, rows in state["data"].items()}
    row = next(r for r in data[sheet] if _who(sheet, r) == who)
    value = None if _blank(value) else clean_value(sheet, key, value)
    if value is None:
        row.pop(key, None)
    else:
        row[key] = value
    return {"data": data, "conflicts": [c for c in state["conflicts"] if c is not found], "inputs": state["inputs"]}


def checklist(state, required=tuple(SHEETS)):
    """What we have (row counts) and which of the `required` kinds are still missing."""
    received = {kind: len(rows) for kind, rows in state["data"].items() if rows}
    rooms_say = bool(lab_rooms(state["data"]))  # lab rooms named in the Rooms sheet stand in for a Labs sheet
    return {"received": received, "missing": [kind for kind in required if kind not in received and not (kind == "labs" and rooms_say)]}
