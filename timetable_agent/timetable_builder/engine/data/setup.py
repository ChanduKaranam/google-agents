"""The coordinator's setup (steps 1-2): the scope, standard period times, sections made from answers, and the checklist by branch.

The checklist is worked out from the data actually loaded, so the agent can never say something is there when it is not. A branch's
faculty are the teachers who teach any of its subjects (department names in the files do not match the branch names), and a teacher
who teaches subjects of more than one branch is shared.
"""
from timetable_builder.engine.data.data_format import lab_rooms

_GRIDS = {1: [("08:30", "09:30"), ("09:30", "10:30"), ("10:45", "11:45"), ("11:45", "12:45"), ("13:45", "14:40"), ("14:40", "15:35"),
              ("15:35", "16:30")],
          2: [("09:00", "10:00"), ("10:00", "11:00"), ("11:15", "12:15"), ("12:15", "13:15"), ("14:15", "15:10"), ("15:10", "16:05"),
              ("16:05", "17:00")]}


def standard_time_grid(year):
    """The university's period times: 1st year starts at 8:30, 2nd year and later at 9:00 (from the university's timetables)."""
    times = _GRIDS[1 if int(year) == 1 else 2]
    return [{"year": int(year), "working_days": "Mon-Fri", "period": f"P{n}", "start": s, "end": e} for n, (s, e) in enumerate(times, 1)]


def make_sections(year, semester, branch, count, students, lab_batches=2, cycle=""):
    """Sections named as the university does: year + branch + two-digit number, e.g. 1CSE01."""
    return [{"section": f"{int(year)}{branch}{n:02d}", "programme": branch, "year": int(year), "semester": int(semester), "cycle": cycle,
             "students": int(students), "lab_batches": int(lab_batches)} for n in range(1, int(count) + 1)]


def _codes(value):
    if isinstance(value, (list, tuple)):
        return {str(v).strip() for v in value if str(v).strip()}
    return {v.strip() for v in str(value or "").replace(";", ",").split(",") if v.strip()}


def _keys(subject):
    return {str(subject.get(k)).strip() for k in ("subject_code", "short_name") if subject.get(k)}


def branch_checklist(data, scope, doubts_by_branch=None):
    """{scope, branches: [{branch, faculty, subjects, sections, students, missing_students, no_teacher, doubts}], shared, rooms, labs,
    time_grid, next}. `next` is the first thing still needed, in the coordinator's order."""
    doubts_by_branch = doubts_by_branch or {}
    subjects, sections, faculty = data.get("subjects") or [], data.get("sections") or [], data.get("faculty") or []
    names = list(scope.get("branches") or [])
    if not names:
        names = sorted({s.get("programme") for s in subjects + sections if s.get("programme")})
    teaches = {f["faculty_id"]: _codes(f.get("theory_subjects")) | _codes(f.get("lab_subjects")) for f in faculty}
    serves = {fid: set() for fid in teaches}
    branches = []
    for name in names:
        mine = [s for s in subjects if s.get("programme") == name]
        teachers = {fid for fid, codes in teaches.items() if any(codes & _keys(s) for s in mine)}
        for fid in teachers:
            serves[fid].add(name)
        rows = [s for s in sections if s.get("programme") == name]
        branches.append({"branch": name, "faculty": len(teachers), "subjects": len(mine), "sections": len(rows),
                         "students": sum(int(s.get("students") or 0) for s in rows),
                         "missing_students": sum(1 for s in rows if not s.get("students")),
                         "no_teacher": sorted(str(s.get("short_name") or s.get("subject_code") or s.get("name") or "?") for s in mine
                                              if not any(_keys(s) & codes for codes in teaches.values())),
                         "doubts": doubts_by_branch.get(name, 0)})
    shared = {fid for fid, b in serves.items() if len(b) > 1}
    for b in branches:
        b["shared_faculty"] = sum(1 for fid in shared if b["branch"] in serves[fid])
    check = {"scope": dict(scope), "branches": branches, "shared": sorted(shared),
             "rooms": sum(1 for r in data.get("rooms") or [] if r.get("type") != "lab"), "labs": len(data.get("labs") or []) + len(lab_rooms(data)),
             "time_grid": len(data.get("time_grid") or [])}
    check["next"] = _next(check)
    return check


def _next(check):
    scope = check["scope"]
    if not (scope.get("academic_year") and scope.get("year") and scope.get("semester")):
        return "scope"
    if not check["branches"]:
        return "branches"
    for part in ("faculty", "subjects", "sections"):
        for b in check["branches"]:
            if not b[part]:
                return f"{part} of {b['branch']}"
    for b in check["branches"]:
        if b["missing_students"]:
            return f"students of {b['branch']}"
    for key, label in (("time_grid", "period times"), ("rooms", "rooms"), ("labs", "labs")):
        if not check[key]:
            return label
    return "done"


def _mark(count, problems=()):
    if not count:
        return "❌ needed"
    problems = [p for p in problems if p]
    return f"⚠️ {count}, " + ", ".join(problems) if problems else f"✅ {count}"


def checklist_text(check):
    """The checklist as the coordinator sees it: a scope line, one row per branch, the shared things, and the next step."""
    s = check["scope"]
    scope = (f"**Scope:** {s.get('academic_year')} · year {s.get('year')} · semester {s.get('semester')}"
             + (f" · {s.get('cycle')} cycle" if s.get("cycle") else "") + " ✅") if s.get("academic_year") and s.get("year") and s.get("semester") \
        else "**Scope:** ❌ academic year, year of study and semester needed"
    lines = [scope, "", "| Branch | Faculty | Subjects | Sections | Students |", "|---|---|---|---|---|"]
    for b in check["branches"]:
        gaps = [f"{len(b['no_teacher'])} subject{'s' if len(b['no_teacher']) > 1 else ''} with no teacher" if b["no_teacher"] else "",
                f"{b['doubts']} doubt{'s' if b['doubts'] != 1 else ''}" if b["doubts"] else ""]
        students = "❌ needed" if not b["sections"] else (f"⚠️ {b['missing_students']} sections without a number" if b["missing_students"]
                                                         else f"✅ {b['students']}")
        faculty = _mark(b["faculty"], gaps)
        if b.get("shared_faculty") and b["faculty"]:
            faculty = faculty.replace(f" {b['faculty']}", f" {b['faculty'] - b['shared_faculty']} own + {b['shared_faculty']} shared", 1)
        lines.append(f"| {b['branch']} | {faculty} | {_mark(b['subjects'])} | {_mark(b['sections'])} | {students} |")
    tick = lambda n, word: f"{word} ✅ {n}" if n else f"{word} ❌"
    lines += ["", "**For everyone:** " + " · ".join([f"Shared teachers {len(check['shared'])}", tick(check["rooms"], "Rooms"),
                                                    tick(check["labs"], "Labs"), tick(check["time_grid"], "Period times")])]
    lines.append(f"**Next:** {check['next']}")
    return "\n".join(lines)
