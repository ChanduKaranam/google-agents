"""Fixes that raise a limit, and the "what is missing" statements (TB-09b)."""
import copy
from collections import Counter

from builder.theory_model import build_theory_groups
from builder.theory_placer import place_theory
from builder.teacher_report import teacher_report


def raise_candidates(data, timetable, item, daily_steps=3):
    """[(raise, data, timetable)]: for each teacher who could teach the stuck subject and each limit, the smallest raise that
    makes it fit. Limits the data does not give are never raised."""
    section, subject = item["section"], item["subject"]
    group = next((g for g in build_theory_groups(data, [section])[0] if g["subject"] == subject), None)
    if group is None:
        return []
    need = item.get("periods") or group["sessions"] * group["block"]
    found = []
    for teacher in group["teachers"]:
        for limit, top in (("max_hours_per_day", daily_steps), ("theory_hours", need)):
            row = next(f for f in data["faculty"] if f["faculty_id"] == teacher)
            if not isinstance(row.get(limit), (int, float)):
                continue
            for step in range(1, top + 1):
                d2 = copy.deepcopy(data)
                next(f for f in d2["faculty"] if f["faculty_id"] == teacher)[limit] = row[limit] + step
                result = place_theory(d2, sections=[section], fixed=timetable, only={(section, subject)},
                                      avoid={(section, subject): set(group["teachers"]) - {teacher}})
                if not result["unplaced"]:
                    found.append(({"teacher": teacher, "limit": limit, "from": row[limit], "to": row[limit] + step}, d2, {**timetable, **result["sections"]}))
                    break
    return found


def needs(data, timetable, item):
    """What is missing, in words, when no fix was found."""
    code, what = item.get("reason_code"), item["subject"]
    if "batch" in item:
        return (f"Fix suggestions do not move labs yet. {item['reason']}. This lab needs a free lab room and a free teacher "
                "at the same time: add a lab room or lab teacher hours, or free the section's time.")
    if code == "no_room":
        return (f"No classroom with enough seats is free at {item['day']} {item['start']}, and no other time worked. "
                "One more classroom, or fewer classes at once, is needed.")
    n = item.get("periods")
    if code == "no_teacher":
        return f"No teacher is listed for {what}. Add a teacher who can take {n} hours of {what}."
    if code == "no_space":
        return f"{item['reason']}. Remove or shorten a subject, or add periods to the time grid."
    if code == "teacher_limit":
        group = next((g for g in build_theory_groups(data, [item["section"]])[0] if g["subject"] == what), None)
        report = {t["faculty_id"]: t for t in teacher_report(data, timetable)["teachers"]}
        spare = {t: (report[t]["theory_limit"] or 0) - report[t]["theory_hours"] for t in (group["teachers"] if group else [])}
        best = max(spare.values(), default=0)
        return (f"{what} for {item['section']} needs {n} teacher hours but no single teacher has that many spare "
                f"(the most is {best}). A teacher with {n} free hours, or {n - best} more hours for one of them, would fix it.")
    return f"{item['reason']}. No single move, swap or limit change fixed it."
