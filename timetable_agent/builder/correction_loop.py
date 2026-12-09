"""Apply the coordinator's corrections and show what they fixed (TB-04f).

The coordinator corrects in chat (the agent turns the words into `corrections`) or edits the converted
file and uploads it again. Either way the program re-checks and reports what is fixed, what remains,
what is new, and which rows were added or removed, so the agent can say it plainly.

Rows are matched by who they are (faculty ID, section, room, subject), not by where they sit, so
removing, adding or sorting rows in Excel still gives a correct report.
"""
from collections import Counter

from builder.data_format import SHEETS
from builder.reading_helpers import clean_value
from builder.row_verifier import IDS, verify
from builder.template_reader import read_template


def _blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def _copy(data):
    return {kind: [dict(row) for row in rows] for kind, rows in data.items()}


def _keys(kind, rows):
    """One key per row: ("id", identity) when the row has a complete, unique identity, else ("position", n).

    ponytail: rows without a usable identity (the time grid, blank or repeated IDs) are matched by position,
    so adding or removing such rows above them can mislead the report.
    """
    idents = [tuple(row.get(key) for key in IDS.get(kind, ())) for row in rows]
    usable = [bool(i) and not any(_blank(v) for v in i) for i in idents]
    seen = Counter(i for i, ok in zip(idents, usable) if ok)
    return [("id", i) if ok and seen[i] == 1 else ("position", n)
            for n, (i, ok) in enumerate(zip(idents, usable), start=1)]


def _who(key):
    return list(key[1]) if key[0] == "id" else None


def _cell_changes(kind, old_rows, old_keys, new_rows, new_keys):
    before = dict(zip(old_keys, old_rows))
    changes = []
    for number, (key, after) in enumerate(zip(new_keys, new_rows), start=1):
        if key not in before:
            continue
        for column in sorted((before[key].keys() | after.keys()) - {"source"}):
            if before[key].get(column) != after.get(column):
                changes.append({"sheet": kind, "row": number, "who": _who(key), "key": column,
                                "old": before[key].get(column), "new": after.get(column)})
    return changes


def _finish(old, old_problems, new, new_keys, notes):
    """Re-check the sheets that changed (cheap), keep the other sheets' problems, and compare by row identity."""
    kinds = sorted(new_keys)
    old_keys = {kind: _keys(kind, old.get(kind, [])) for kind in kinds}

    def ident(problem, keys):
        return problem["sheet"], keys[problem["sheet"]][problem["row"] - 1], problem["kind"], problem["key"]

    before = [p for p in old_problems if p["sheet"] in new_keys]
    fresh = [p for kind in kinds for p in verify(kind, new.get(kind, []))]
    was, now = {ident(p, old_keys) for p in before}, {ident(p, new_keys) for p in fresh}
    alive = {kind: set(new_keys[kind]) for kind in kinds}
    report = {"removed_rows": [], "added_rows": [], "changed_cells": []}
    for kind in kinds:
        old_set = set(old_keys[kind])
        report["removed_rows"] += [{"sheet": kind, "row": n, "who": _who(k)}
                                   for n, k in enumerate(old_keys[kind], start=1) if k not in alive[kind]]
        report["added_rows"] += [{"sheet": kind, "row": n, "who": _who(k)}
                                 for n, k in enumerate(new_keys[kind], start=1) if k not in old_set]
        report["changed_cells"] += _cell_changes(kind, old.get(kind, []), old_keys[kind], new.get(kind, []), new_keys[kind])
    return {
        "data": new,
        "problems": [p for p in old_problems if p["sheet"] not in new_keys] + fresh,
        "counts": {kind: (len(old.get(kind, [])), len(new.get(kind, []))) for kind in kinds},
        "fixed": [p for p in before if ident(p, old_keys) not in now and old_keys[p["sheet"]][p["row"] - 1] in alive[p["sheet"]]],
        "dropped": [p for p in before if old_keys[p["sheet"]][p["row"] - 1] not in alive[p["sheet"]]],
        "still": [p for p in fresh if ident(p, new_keys) in was],
        "new": [p for p in fresh if ident(p, new_keys) not in was],
        "notes": list(notes),
        **report,
    }


def correct(data, problems, corrections):
    """Apply `corrections`: {"sheet", "row", "key", "value"} sets a cell (a blank value clears it);
    {"sheet", "row", "remove": True} drops the row. Rows are numbered from 1 as the problems number them.

    Nothing changes if any correction is invalid, and `data` is never modified. A row keeps its identity
    even if the correction changes its ID.
    """
    new, removing = _copy(data), {}
    for item in corrections:
        kind, number = item["sheet"], item["row"]
        if kind not in SHEETS:
            raise KeyError(kind)
        rows = new.get(kind, [])
        if not 1 <= number <= len(rows):
            raise IndexError(f"{kind} has no row {number}")
        removing.setdefault(kind, set())
        if item.get("remove"):
            removing[kind].add(number)
            continue
        if item["key"] not in {key for key, _ in SHEETS[kind]}:
            raise ValueError(f"{kind} has no column {item['key']}")
        value = None if _blank(item["value"]) else clean_value(kind, item["key"], item["value"])
        if value is None:
            rows[number - 1].pop(item["key"], None)
        else:
            rows[number - 1][item["key"]] = value
    new_keys = {}
    for kind, numbers in removing.items():  # after the edits, so row numbers stay the ones the coordinator saw
        keys = _keys(kind, data[kind])
        new_keys[kind] = [k for n, k in enumerate(keys, start=1) if n not in numbers]
        new[kind] = [row for n, row in enumerate(new[kind], start=1) if n not in numbers]
    return _finish(data, problems, new, new_keys, [])


def reupload(data, problems, path):
    """Replace each sheet found in the uploaded file (in our layout); other sheets stay as they are."""
    read, notes = read_template(path)
    new = _copy(data)
    new.update(read)
    return _finish(data, problems, new, {kind: _keys(kind, rows) for kind, rows in read.items()}, notes)
