"""Fixes that move or swap things (TB-09a): re-place another subject around the stuck one, give another teacher a subject,
or move one class to a time when a room is free.

Each function returns candidate timetables, never a final answer: fix_options checks every one before it is shown.
"""
import copy

from builder.lab_model import period_blocks
from builder.room_placer import place_rooms
from builder.theory_model import build_theory_groups
from builder.theory_placer import place_theory, types_and_limits


def without(timetable, section, subject):
    """A copy of the timetable with one subject of one section taken out (its classes and its teaching)."""
    tt = copy.deepcopy(timetable)
    tt[section]["classes"] = [c for c in tt[section]["classes"] if c["subjectId"] != subject]
    tt[section]["teaching"] = [t for t in tt[section]["teaching"] if t["subjectId"] != subject]
    return tt


def rooms_on(data, timetable):
    """True once any theory class has a room, that is, once stage 2 has started."""
    types, _ = types_and_limits(data)
    return any(c.get("rooms") for s in timetable.values() for c in s["classes"] if types.get(c["subjectId"]) == "theory")


def add_rooms(data, timetable, sections):
    """Give the sections' new classes rooms. None if a class that had a room before, or is new, gets none (classes
    that already had no room stay as they were)."""
    if not rooms_on(data, timetable):
        return timetable
    types, _ = types_and_limits(data)
    roomless = {(code, c["subjectId"], c["day"], c["start"]) for code in sections for c in timetable[code]["classes"]
                if types.get(c["subjectId"]) == "theory" and not c.get("rooms")}
    result = place_rooms(data, timetable, sections=sorted(set(sections)))
    if any((u["section"], u["subject"], u["day"], u["start"]) not in roomless for u in result["unplaced"]):
        return None
    return {**timetable, **result["sections"]}


def blockers(data, timetable, item):
    """(section, subject, teacher) of the classes that may be in the way: the section's own other subjects first, then any
    class taught by someone who could teach the stuck subject."""
    types, _ = types_and_limits(data)
    section, subject = item["section"], item["subject"]
    group = next((g for g in build_theory_groups(data, [section])[0] if g["subject"] == subject), None)
    able = set(group["teachers"]) if group else set()
    found, seen = [], set()
    for code in sorted(timetable, key=lambda c: (c != section, c)):
        teaching = {t["subjectId"]: t["facultyId"] for t in timetable[code]["teaching"] if not t["batch"]}
        for name in sorted({c["subjectId"] for c in timetable[code]["classes"]}):
            teacher = teaching.get(name)
            if types.get(name) not in ("theory", "activity") or (code, name) == (section, subject) or (code, name) in seen:
                continue
            if code == section or teacher in able:
                seen.add((code, name))
                found.append((code, name, teacher))
    return found


def reshuffle(data, timetable, item, other, avoid=None):
    """Place the stuck subject first, then re-place `other` (section, subject) around it. The new timetable, or None."""
    section, subject = item["section"], item["subject"]
    code, name = other
    tt = without(timetable, code, name)
    first = place_theory(data, sections=[section], fixed=tt, only={(section, subject)})
    if first["unplaced"]:
        return None
    tt = {**tt, **first["sections"]}
    second = place_theory(data, sections=[code], fixed=tt, only={(code, name)}, avoid=avoid)
    if second["unplaced"]:
        return None
    return add_rooms(data, {**tt, **second["sections"]}, [section, code])


def move_candidates(data, timetable, item):
    """Timetables where something else moved (or changed teacher) so the stuck subject fits."""
    found = []
    for code, name, teacher in blockers(data, timetable, item):
        for avoid in (None, {(code, name): {teacher}} if teacher else None):
            if avoid is None and found and found[-1][0] == (code, name, None):
                continue
            tt = reshuffle(data, timetable, item, (code, name), avoid)
            if tt is not None:
                found.append(((code, name, avoid and teacher), tt))
    return [tt for _, tt in found]


def room_candidates(data, timetable, item, limit=6):
    """Timetables where the class that found no room moves to a time when it has a free room."""
    section = timetable[item["section"]]
    year = next(s["year"] for s in data["sections"] if s["section"] == item["section"])
    grid = [r for r in data["time_grid"] if r.get("year") == year]
    cls = next((c for c in section["classes"] if (c["subjectId"], c["day"], c["start"]) == (item["subject"], item["day"], item["start"])), None)
    if cls is None:
        return []
    same_days = {c["day"] for c in section["classes"] if c["subjectId"] == item["subject"]}
    blocks = [b for b in period_blocks(grid, len(cls["periods"])) if (b["day"], b["start"]) != (cls["day"], cls["start"])]
    blocks.sort(key=lambda b: b["day"] in same_days)
    types, limits = types_and_limits(data)
    from builder.checker import check
    found = []
    for block in blocks:
        tt = copy.deepcopy(timetable)
        moved = next(c for c in tt[item["section"]]["classes"] if (c["subjectId"], c["day"], c["start"]) == (item["subject"], item["day"], item["start"]))
        moved.update(day=block["day"], periods=block["periods"], start=block["start"], end=block["end"], rooms=[])
        if check(tt, types, limits):
            continue
        tt = add_rooms(data, tt, [item["section"]])
        if tt is not None:
            found.append(tt)
        if len(found) >= limit:
            break
    return found
