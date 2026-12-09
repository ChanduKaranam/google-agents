"""Turn our data into the lab placement problem (TB-06a): what has to be placed, and with what.

`build_groups` makes one group for each lab session of each section. A group says which batches attend, how many
periods the block is, which rooms may be used, and which teachers are eligible. Anything that cannot become a
group is returned as a problem, so the placer and the agent can say why. No AI, no I/O.
"""
import math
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


def _same_cycle(a, b):
    return not a or not b or str(a).strip()[:1].casefold() == str(b).strip()[:1].casefold()


def _lab_for(data, subject, section):
    """The lab a subject uses: same short name, the section's programme (or no programme) and compatible cycle."""
    found = [lab for lab in data.get("labs", [])
             if str(lab.get("short_name")).casefold() == str(subject["short_name"]).casefold()
             and (not lab.get("programme") or str(lab["programme"]).casefold() == str(section["programme"]).casefold())
             and _same_cycle(lab.get("cycle"), section.get("cycle"))]
    return sorted(found, key=lambda lab: not lab.get("programme"))[0] if found else None


def _problem(code, section, subject, reason):
    return {"code": code, "section": section.get("section"), "subject": subject.get("short_name") or subject.get("subject_code"), "reason": reason}


def build_groups(data, sections=None, windows=None):
    """([group], [problem]) for the sections named (default: all). A group is one session of one lab subject:
    {section, year, subject (the subject ID), code, lab, session, sessions, batches, batch_size, block, rooms, seats, teachers}.
    """
    groups, problems = [], []
    grids = {}
    for row in data.get("time_grid", []):
        grids.setdefault(row.get("year"), []).append(row)
    seats = {str(r.get("room")): r.get("seats") for r in data.get("rooms", [])}
    for section in data.get("sections", []):
        if sections is not None and section.get("section") not in sections:
            continue
        for subject in data.get("subjects", []):
            if "lab" not in str(subject.get("type", "")).lower():
                continue
            if (str(subject.get("programme")).casefold() != str(section.get("programme")).casefold()
                    or subject.get("semester") != section.get("semester") or not _same_cycle(subject.get("cycle"), section.get("cycle"))):
                continue
            if not subject.get("short_name"):
                problems.append(_problem("no_short_name", section, subject, "the lab subject has no short name, so it cannot be matched to a lab"))
                continue
            block, weekly = subject.get("block_periods"), subject.get("periods_per_week")
            if not isinstance(block, (int, float)) or not isinstance(weekly, (int, float)) or block < 1 or weekly % block:
                problems.append(_problem("bad_block", section, subject, f"{weekly} periods a week do not make whole blocks of {block}"))
                continue
            lab = _lab_for(data, subject, section)
            if lab is None:
                problems.append(_problem("no_lab", section, subject, f"no lab named {subject['short_name']} is listed for {section.get('programme')}"))
                continue
            if section.get("year") not in grids:
                problems.append(_problem("no_time_grid", section, subject, f"there is no time grid for year {section.get('year')}"))
                continue
            count = int(section.get("lab_batches") or 1)
            names = [f"B{n}" for n in range(1, count + 1)] if count > 1 else [""]
            code = str(subject.get("subject_code")).casefold()
            teachers = sorted(f["faculty_id"] for f in data.get("faculty", [])
                              if code in {str(c).casefold() for c in (f.get("lab_subjects") or [])})
            rooms = list(lab.get("rooms") or [])
            for number in range(1, int(weekly // block) + 1):
                groups.append({
                    "section": section["section"], "year": section.get("year"), "subject": subject["short_name"],
                    "code": subject.get("subject_code"), "lab": lab.get("lab_name"), "session": number, "sessions": int(weekly // block),
                    "batches": names, "batch_size": math.ceil((section.get("students") or 0) / count), "block": int(block),
                    "rooms": rooms, "seats": {r: seats[r] for r in rooms if isinstance(seats.get(r), (int, float))}, "teachers": teachers})
    return groups, problems
