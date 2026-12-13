"""The week's building blocks: day names, times written one way, and runs of periods with no break inside.

Used by every step that places classes. No AI, no I/O.
"""
import re

_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def parse_days(text):
    """["Mon", "Tue", ...] from "Mon-Fri", "Monday to Friday" or "Mon, Wed, Fri"."""
    found = [d for d in re.findall(r"[A-Za-z]+", str(text)) if d[:3].capitalize() in _DAYS]
    names = [d[:3].capitalize() for d in found]
    if len(names) == 2 and re.search(r"-|to|–", str(text), re.IGNORECASE):
        return _DAYS[_DAYS.index(names[0]):_DAYS.index(names[1]) + 1]
    return names


def norm_time(value):
    """"HH:MM" from "8:30", "08.30" or a time object, so times compare as text."""
    if hasattr(value, "strftime"):
        return value.strftime("%H:%M")
    match = re.search(r"(\d{1,2})[:.](\d{2})", str(value))
    return f"{int(match[1]):02d}:{match[2]}" if match else str(value)


def _number(period, fallback):
    match = re.search(r"\d+", str(period))
    return int(match[0]) if match else fallback


def period_blocks(grid, size, windows=None):
    """Every block of `size` consecutive periods that has no break inside it, day by day, in time order.

    `grid` is the time-grid rows of one year. `windows` ([(start, end)]) keeps only blocks that fit inside one window.
    ponytail: every row of a year's grid is assumed to give the same working days.
    """
    if not grid:
        return []
    periods = sorted(({"number": _number(r.get("period"), i), "start": norm_time(r["start"]), "end": norm_time(r["end"])}
                      for i, r in enumerate(grid, start=1)), key=lambda p: p["start"])
    windows = [(norm_time(a), norm_time(b)) for a, b in windows or []]
    blocks = []
    for day in parse_days(grid[0].get("working_days", "Mon-Fri")):
        for i in range(len(periods) - size + 1):
            run = periods[i:i + size]
            if any(a["end"] != b["start"] for a, b in zip(run, run[1:])):
                continue
            start, end = run[0]["start"], run[-1]["end"]
            if windows and not any(w0 <= start and end <= w1 for w0, w1 in windows):
                continue
            blocks.append({"day": day, "periods": [p["number"] for p in run], "start": start, "end": end})
    return blocks


def _minutes(hhmm):
    h, m = norm_time(hhmm).split(":")
    return int(h) * 60 + int(m)


def afternoon(grid):
    """The start of the first period after lunch (the first gap of 30 minutes or more between periods), or None."""
    periods = sorted((norm_time(r["start"]), norm_time(r["end"])) for r in grid)
    for (_, end), (start, _) in zip(periods, periods[1:]):
        if _minutes(start) - _minutes(end) >= 30:
            return start
    return None
