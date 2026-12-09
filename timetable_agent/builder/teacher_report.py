"""What each teacher teaches and how loaded they are (TB-08c).

  teacher_report(data, timetable) -> {"teachers", "without_classes", "without_teacher"}

One row for each faculty member: theory and lab hours placed, their limits, what they teach, their busiest day and
flags (over the weekly or daily limit). Nothing is changed. No AI, no I/O.
"""
from collections import Counter

from builder.theory_placer import types_and_limits


def _teaches(entry, item):
    """A class is taught by a teaching entry for its subject; a batch class only by that batch's teacher."""
    return entry["subjectId"] == item["subjectId"] and (not item.get("batch") or entry["batch"] in ("", item["batch"]))


def teacher_report(data, timetable):
    """The teacher table; see the module text."""
    types, _ = types_and_limits(data)
    hours, days, teaches = {}, {}, {}
    without_teacher = []
    for code in sorted(timetable):
        section = timetable[code]
        for entry in section["teaching"]:
            teaches.setdefault(entry["facultyId"], set()).add((code, entry["subjectId"], entry["batch"]))
        for item in section["classes"]:
            who = {e["facultyId"] for e in section["teaching"] if _teaches(e, item)}
            kind = types.get(item["subjectId"])
            if not who and kind in ("theory", "lab"):
                row = {"section": code, "subject": item["subjectId"]}
                if row not in without_teacher:
                    without_teacher.append(row)
            for teacher in who:
                hours.setdefault(teacher, Counter())[kind] += len(item["periods"])
                days.setdefault(teacher, Counter())[item["day"]] += len(item["periods"])
    rows = []
    for f in sorted(data.get("faculty", []), key=lambda f: f["faculty_id"]):
        fid = f["faculty_id"]
        theory, lab = hours.get(fid, Counter())["theory"], hours.get(fid, Counter())["lab"]
        busiest = max(days[fid].items(), key=lambda kv: (kv[1], kv[0])) if fid in days else None
        flags = []
        for kind, used, limit in (("theory", theory, f.get("theory_hours")), ("lab", lab, f.get("lab_hours"))):
            if isinstance(limit, (int, float)) and used > limit:
                flags.append({"kind": f"over_{kind}_limit", "hours": used, "limit": limit})
        per_day = f.get("max_hours_per_day")
        if busiest and isinstance(per_day, (int, float)) and busiest[1] > per_day:
            flags.append({"kind": "over_daily_limit", "day": busiest[0], "hours": busiest[1], "limit": per_day})
        rows.append({"faculty_id": fid, "name": f.get("name"), "theory_hours": theory, "lab_hours": lab,
                     "theory_limit": f.get("theory_hours"), "lab_limit": f.get("lab_hours"),
                     "teaches": [{"section": s, "subject": sub, "batch": b} for s, sub, b in sorted(teaches.get(fid, ()))],
                     "busiest_day": busiest, "flags": flags})
    return {"teachers": rows, "without_classes": [r["faculty_id"] for r in rows if not r["teaches"]], "without_teacher": without_teacher}
