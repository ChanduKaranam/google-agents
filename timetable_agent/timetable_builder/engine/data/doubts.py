"""Turn the coordinator's answers to doubts into changes in the data (TB-05).

`open_doubts` lists what is still open. `answer` applies one reply to one doubt and returns the new data; the
data passed in is never changed. An answer a doubt does not accept is an error and changes nothing. A doubt
the coordinator ignores is remembered with the reason, so the agent does not ask again.

Replies (a doubt's `accepts` says which fit it):
  {"type": "fill_column", "value": v}                  set the doubt's column in its rows that are blank
  {"type": "set_cells", "cells": [{"row", "key", "value"}]}  correct cells of the doubt's sheet (a blank value clears one)
  {"type": "remove", "rows": [n, ...]}                 drop rows of the doubt
  {"type": "merge", "keep": n, "drop": m}              one person twice: keep row n, take row m's subjects and blanks, drop m
  {"type": "add_rows", "sheet": "rooms", "rows": [..]} add rows (for missing lab rooms, `rows` may be left out)
  {"type": "ignore", "reason": "..."}                  do not ask again
Row numbers are the 1-based numbers in the doubt's `rows`.
"""
from timetable_builder.engine.data.correction_loop import correct
from timetable_builder.engine.data.data_check import check
from timetable_builder.engine.data.data_format import SHEETS
from timetable_builder.engine.reading.reading_helpers import codes_from
from timetable_builder.engine.reading.row_verifier import IDS

_LISTS = {"theory_subjects", "lab_subjects"}


def open_doubts(data, ignored):
    """The doubts in `data` whose id is not in `ignored` ({id: reason})."""
    return [d for d in check(data) if d["id"] not in ignored]


def summary(doubts):
    """Counts for the agent to say "3 blocking, 5 to ask": {"total", "blocks", "ask", "info", "by_topic"}."""
    counts = {"total": len(doubts), "blocks": 0, "ask": 0, "info": 0, "by_topic": {}}
    for d in doubts:
        counts[d["severity"]] += 1
        counts["by_topic"][d["topic"]] = counts["by_topic"].get(d["topic"], 0) + 1
    return counts


def next_questions(doubts, limit=3):
    """Up to `limit` doubts from the topic of the most serious one, so related questions are asked together."""
    return [d for d in doubts if d["topic"] == doubts[0]["topic"]][:limit] if doubts else []


def _own_rows(doubt, numbers):
    for n in numbers:
        if n not in doubt["rows"]:
            raise ValueError(f"row {n} is not one of this doubt's rows {doubt['rows']}")


def _merged(keep, drop):
    """The cells the kept row gains from the dropped one: blanks filled, subject lists joined."""
    gains = {}
    for key, value in drop.items():
        if key not in {k for k, _ in SHEETS["faculty"]} or key == "faculty_id":
            continue
        if keep.get(key) in (None, "", []):
            gains[key] = value
        elif key in _LISTS:
            joined = codes_from(keep[key]) + [c for c in codes_from(value) if c not in codes_from(keep[key])]
            if joined != codes_from(keep[key]):
                gains[key] = joined
    return gains


def answer(data, doubt, reply):
    """Apply `reply` to `doubt`. Returns {"data", "ignored", ...}: the new data, what to remember as ignored, and the
    correction report (changed_cells, removed_rows, added_rows) so the agent can say what it did."""
    kind, sheet = reply.get("type"), doubt["sheet"]
    if kind not in doubt["accepts"]:
        raise ValueError(f"this doubt does not accept {kind!r}; it accepts {doubt['accepts']}")
    if kind == "ignore":
        if not str(reply.get("reason", "")).strip():
            raise ValueError("say why the doubt is ignored")
        return {"data": data, "ignored": {doubt["id"]: reply["reason"].strip()}, "changed_cells": [], "removed_rows": [], "added_rows": []}
    if kind == "add_rows":
        target = reply.get("sheet") or sheet
        if target not in SHEETS:
            raise KeyError(target)
        rows = reply.get("rows")
        if rows is None and doubt.get("rooms"):
            rows = [{"room": room, "type": "lab"} for room in doubt["rooms"]]
        if not rows:
            raise ValueError("no rows to add")
        new = {k: [dict(r) for r in v] for k, v in data.items()}
        start = len(new.setdefault(target, []))
        for row in rows:
            new[target].append({**row, "source": {"file": "coordinator answer", "sheet": None, "row": None}})
        keys = IDS.get(target, ())
        added = [{"sheet": target, "row": start + i, "who": [row.get(k) for k in keys] or None} for i, row in enumerate(rows, start=1)]
        return {"data": new, "ignored": {}, "changed_cells": [], "removed_rows": [], "added_rows": added}
    if kind == "fill_column":
        key = doubt.get("key")
        if not key:
            raise ValueError("this doubt is not about one column")
        blanks = [n for n in doubt["rows"] if data[sheet][n - 1].get(key) in (None, "", [])]
        corrections = [{"sheet": sheet, "row": n, "key": key, "value": reply["value"]} for n in blanks]
    elif kind == "set_cells":
        _own_rows(doubt, [c["row"] for c in reply["cells"]])
        corrections = [{"sheet": sheet, "row": c["row"], "key": c["key"], "value": c["value"]} for c in reply["cells"]]
    elif kind == "remove":
        _own_rows(doubt, reply["rows"])
        corrections = [{"sheet": sheet, "row": n, "remove": True} for n in reply["rows"]]
    elif kind == "merge":
        _own_rows(doubt, [reply["keep"], reply["drop"]])
        gains = _merged(data[sheet][reply["keep"] - 1], data[sheet][reply["drop"] - 1])
        corrections = [{"sheet": sheet, "row": reply["keep"], "key": k, "value": v} for k, v in gains.items()]
        corrections.append({"sheet": sheet, "row": reply["drop"], "remove": True})
    else:
        raise ValueError(f"unknown answer type {kind!r}")
    report = correct(data, [], corrections)
    return {"data": report["data"], "ignored": {}, "changed_cells": report["changed_cells"],
            "removed_rows": report["removed_rows"], "added_rows": report["added_rows"]}
