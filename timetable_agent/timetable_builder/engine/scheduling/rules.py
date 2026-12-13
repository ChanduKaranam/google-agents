"""The university's timetable rules, as the programs check them. Only rules from the university's own list are here.

RULES.md (at the top of the project) lists every rule of that list in words, says which ones the program checks and which are
not built yet. Change a rule here and there together.

  section_problems(grid, classes) -> [(rule key, words)]   one section's week
  faculty_problems(timetable)     -> [(rule key, words)]   every faculty member across all sections
  FacultyDays                                              keeps the daily limits while classes are being given teachers

A "must" rule that breaks is a problem to fix; a "preferred" rule is kept when the week allows it and reported when not.
"""
import re
from collections import Counter

from timetable_builder.engine.scheduling.week import _DAYS, afternoon, norm_time

LAB_PERIODS = 2         # must: a lab is two periods in a row, with no break between them
MAX_PERIODS_A_DAY = 6   # must: a faculty member teaches at most 6 periods (hours) a day
MAX_LABS_A_DAY = 2      # must: and at most 2 labs a day

SECTION_RULES = {  # key -> the rule in words, as the panel shows it
    "hours": "must: every subject gets its periods a week",
    "double": "must: a section never has two classes at once",
    "lab": f"must: a lab is {LAB_PERIODS} periods in a row with no break between",
    "friday": "preferred: no theory on Friday afternoon (labs are fine)",
    "late": "preferred: library, sports and CAM in the late afternoon",
}
FACULTY_RULES = {
    "eligible": "must: every class has a teacher who is eligible for that subject",
    "double": "must: a faculty member is never in two places at once",
    "week": "must: no faculty member goes over their weekly hours",
    "day": f"must: a faculty member teaches at most {MAX_PERIODS_A_DAY} periods a day",
    "labs": f"must: a faculty member has at most {MAX_LABS_A_DAY} labs a day",
}

_LATE = re.compile(r"\b(library|sports?|games|cam)\b", re.IGNORECASE)


def is_late_subject(name):
    """Library, sports and CAM go in the late afternoon (preferred)."""
    return bool(_LATE.search(str(name or "")))


def late_starts(grid):
    """The start times that count as late afternoon: the last two periods of the day."""
    starts = sorted(norm_time(r["start"]) for r in grid)
    return set(starts[-2:])


def friday_afternoon(day, start, lunch):
    """Whether a class at `day` `start` is on Friday afternoon (after lunch)."""
    return day == "Fri" and lunch is not None and norm_time(start) >= lunch


def wrong_half(lab, start, lunch):
    """Preferred: labs after lunch, theory in the morning. True for a lab before lunch or a theory class after it. A preference
    for placing only: a lab goes in the morning when no room is free later, so it is counted (labs_after_lunch), never reported
    as broken."""
    return lunch is not None and (norm_time(start) >= lunch) != bool(lab)


def labs_after_lunch(time_grid, sections, timetable):
    """(lab classes after lunch, all lab classes) of these sections; the batches of one lab class count once, and a lab still
    without a room for every batch is not counted as after lunch."""
    from timetable_builder.engine.scheduling.lab_room_placer import missing_batches
    done = total = 0
    for section in sections:
        lunch = afternoon([r for r in time_grid or [] if str(r.get("year") or "") == str(section.get("year"))])
        if lunch is None:
            continue
        times = {(c["subjectId"], c["day"], norm_time(c["start"])) for c in (timetable.get(section["section"]) or {}).get("classes", [])
                 if c.get("type") == "lab"}
        total += len(times)
        short = {(c["subjectId"], c["day"], norm_time(c["start"])) for c in (timetable.get(section["section"]) or {}).get("classes", [])
                 if missing_batches(c)}
        done += sum(t[2] >= lunch for t in times - short)
    return done, total


def _order(c):
    return (_DAYS.index(c["day"]) if c["day"] in _DAYS else 9, norm_time(c["start"]))


def section_problems(grid, classes):
    """[(key, words)]: each rule of SECTION_RULES (other than "hours") that this week breaks. `grid` is the section's year's
    time rows; `classes` are its placed classes."""
    lunch, late = afternoon(grid), late_starts(grid)
    found, taken = [], {}
    for c in sorted(classes, key=_order):
        name, day = c["subjectId"], c["day"]
        for n in c["periods"]:  # two batches of a section doing different labs at once is allowed (lab_room_placer)
            other, batch = taken.setdefault((day, n), (name, c.get("batch") or ""))
            if other != name and not (batch and c.get("batch") and batch != c["batch"]):
                found.append(("double", f"{other} and {name} both on {day} P{n}"))
        if c.get("type") == "lab" and len(c["periods"]) != LAB_PERIODS:
            found.append(("lab", f"{name} on {day} is {len(c['periods'])} period{'s' if len(c['periods']) != 1 else ''}, "
                                 f"not {LAB_PERIODS} in a row"))
        if c.get("type") != "lab" and friday_afternoon(day, c["start"], lunch):
            found.append(("friday", f"{name} (theory) on Friday afternoon"))
        if is_late_subject(c.get("name") or name) and late and norm_time(c["start"]) not in late:
            found.append(("late", f"{name} on {day} is not in the late afternoon"))
    return found


def faculty_problems(timetable):
    """[(key, words)]: a faculty member in two places at once, over the periods a day or over the labs a day, read from every
    section's classes and its "teaching" list."""
    where, periods, labs = {}, Counter(), Counter()
    found = []
    for section, week in sorted(timetable.items()):
        teacher_of = {t["subjectId"]: t["facultyId"] for t in week.get("teaching", [])}
        for c in week.get("classes", []):
            teacher = teacher_of.get(c["subjectId"])
            if not teacher:
                continue
            periods[(teacher, c["day"])] += len(c["periods"])
            if c.get("type") == "lab":
                labs[(teacher, c["day"])] += 1
            for n in c["periods"]:
                other = where.setdefault((teacher, c["day"], n), section)
                if other != section:
                    found.append(("double", f"{teacher} teaches {other} and {section} on {c['day']} P{n}"))
    found += [("day", f"{t} teaches {n} periods on {d}") for (t, d), n in sorted(periods.items()) if n > MAX_PERIODS_A_DAY]
    found += [("labs", f"{t} has {n} labs on {d}") for (t, d), n in sorted(labs.items()) if n > MAX_LABS_A_DAY]
    return found


class FacultyDays:
    """Periods and labs each faculty member teaches on each day, so a class is only given to a teacher within the limits."""

    def __init__(self):
        self.periods, self.labs = Counter(), Counter()

    def fits(self, teacher, day, length, lab):
        return (self.periods[(teacher, day)] + length <= MAX_PERIODS_A_DAY
                and (not lab or self.labs[(teacher, day)] < MAX_LABS_A_DAY))

    def add(self, teacher, day, length, lab, sign=1):
        self.periods[(teacher, day)] += sign * length
        if lab:
            self.labs[(teacher, day)] += sign
