"""One section's week as a grid (TB-11a): days across, periods down, every cell coloured by what is in it.

`section_grid` gives the grid as plain data for any screen method; `grid_text` gives the same grid as a text table for the
chat. Nothing is changed. A cell is a lab, theory, activity, clash or free; a class of two periods fills two cells and marks
the first. Teachers, rooms and batches are listed in the cell so the coordinator can see who and where.
"""
from builder.checker import check
from builder.lab_model import _number, norm_time, parse_days
from builder.theory_placer import types_and_limits

COLOURS = {"lab": "#cfe8ff", "theory": "#d9f2d0", "activity": "#fff2c2", "clash": "#ffb3b3", "free": "#ffffff"}


def _teachers(section, item):
    return sorted({t["facultyId"] for t in section.get("teaching", [])
                   if t["subjectId"] == item["subjectId"] and (not item.get("batch") or t["batch"] in ("", item["batch"]))})


def _cell(kind, item=None, section=None, first=False):
    if item is None:
        return {"kind": kind, "colour": COLOURS[kind], "subject": None, "first": False, "periods": 0, "teachers": [], "rooms": [], "batches": []}
    batches = sorted({r["batch"] for r in item.get("rooms", []) if r.get("batch")} | ({item["batch"]} if item.get("batch") else set()))
    return {"kind": kind, "colour": COLOURS[kind], "subject": item["subjectId"], "first": first, "periods": len(item["periods"]),
            "teachers": _teachers(section, item), "rooms": [r["roomId"] for r in item.get("rooms", [])], "batches": batches}


def section_grid(data, timetable, section, unplaced=()):
    """The grid of `section`; KeyError for a section that is not in the data. `unplaced` items of this section are listed beside it."""
    row = next((s for s in data.get("sections", []) if s["section"] == section), None)
    if row is None:
        raise KeyError(section)
    rows = sorted((r for r in data.get("time_grid", []) if r.get("year") == row.get("year")), key=lambda r: norm_time(r["start"]))
    periods = [{"number": _number(r.get("period"), i), "start": norm_time(r["start"]), "end": norm_time(r["end"])} for i, r in enumerate(rows, start=1)]
    for before, now in zip([None] + periods, periods):
        now["break_before"] = before is not None and before["end"] != now["start"]
    days = parse_days(rows[0].get("working_days", "Mon-Fri")) if rows else []
    cells = {day: {p["number"]: _cell("free") for p in periods} for day in days}
    types, limits = types_and_limits(data)
    clashes = [(s, p["day"], p["start"]) for p in check(timetable, types, limits) if "day" in p for s in p.get("sections", [])]
    mine = timetable.get(section, {"classes": [], "teaching": []})
    for item in mine["classes"]:
        clashing = any(s == section and item["day"] == day and item["start"] <= start < item["end"] for s, day, start in clashes)
        kind = "clash" if clashing else types.get(item["subjectId"], "theory")
        for n, number in enumerate(item["periods"]):
            if item["day"] in cells and number in cells[item["day"]]:
                cells[item["day"]][number] = _cell(kind, item, mine, first=n == 0)
    return {"section": section, "days": days, "periods": periods, "cells": cells, "legend": COLOURS,
            "unplaced": [u for u in unplaced if u.get("section") == section]}


def _text(cell):
    if cell["kind"] == "free":
        return "-"
    where = ", ".join(cell["rooms"])
    who = ", ".join(cell["teachers"])
    label = cell["subject"] + (" [CLASH]" if cell["kind"] == "clash" else "")
    return label + (f" ({where}; {who})" if where or who else "")


def grid_text(grid):
    """The grid as a markdown table: a row for each period, a column for each day."""
    lines = ["| Period | " + " | ".join(grid["days"]) + " |", "|---|" + "---|" * len(grid["days"])]
    for p in grid["periods"]:
        lines.append(f"| {p['number']} {p['start']}-{p['end']} | " + " | ".join(_text(grid["cells"][day][p["number"]]) for day in grid["days"]) + " |")
    return "\n".join(lines)
