"""Give every class of the step 4 weeks a teacher, and move a class when its teacher is busy (the flow's step 6).

Each subject of a section gets ONE teacher for the whole week, from the faculty who list the subject's code or name
(theory subjects for theory, lab subjects for labs) and still have weekly hours for it. Among those, a teacher who is free at the times step 4
chose goes first, then the one with the most hours to spare, then the lowest ID.

The university's faculty rules (rules.py, RULES.md) are kept: only eligible faculty, never in two places at once, within
their weekly hours, at most 6 periods and 2 labs a day. When the chosen teacher cannot take a class at its time, the class
moves to another free time of the section where the teacher can; a moved class keeps the section rules (a lab stays 2
periods in a row, theory avoids Friday afternoon). A class with no teacher, or with nowhere to go, is listed with the reason.

  assign_teachers(data, scope, sections, timetable, others) -> {"timetable", "moved", "problems", "load", "rules"}

`timetable` is step 4's (subject_placer); it is not changed. The result's classes carry their teacher in each section's
"teaching" list, the shape grid_view reads. `load` is {teacher: {"theory", "lab", "theory_limit", "lab_limit"}}.

`others` (storage.term_use.others) is what the same teachers already teach in the other saved branches and years: those times are busy,
those periods count for their day, and those hours are taken off their weekly hours first (not for hours that were read from
this timetable's own week, `hours_from_week`).

ponytail: one teacher per lab session (labs whose batches need two teachers come later); one pass in section order, so a
section late in the list has fewer free teacher times. With no free time, the class swaps with another class of
the same length: one class, two 1-period classes, or a class and a free period, when their teachers are free at
its time (one swap; no chains).
"""
import copy
import re

from timetable_builder.engine.scheduling.lab_room_placer import ELSEWHERE
from timetable_builder.engine.scheduling.rules import FACULTY_RULES, FacultyDays, faculty_problems, friday_afternoon, section_problems, wrong_half
from timetable_builder.engine.scheduling.subject_placer import branch_subjects, check_rules, is_lab, label
from timetable_builder.engine.scheduling.week import _DAYS, norm_time, parse_days, period_blocks
from timetable_builder.engine.scheduling.week import afternoon


def _ids(teachers, most=6):
    ids = [str(t["faculty_id"]) for t in teachers]
    return ", ".join(ids[:most]) + (f" and {len(ids) - most} more" if len(ids) > most else "")


def _limit(teacher, kind):
    value = teacher.get(f"{kind}_hours")
    return value if isinstance(value, (int, float)) else None


def hours_left(teacher, kind, others=None):
    """A teacher's weekly hours of this kind, without what they already teach in the other saved branches (None: no limit given)."""
    limit = _limit(teacher, kind)
    if limit is None or teacher.get("hours_from_week"):
        return limit
    return max(0, limit - (((others or {}).get("load") or {}).get(str(teacher.get("faculty_id"))) or {}).get(kind, 0))


def subject_keys(row, kind, more=()):
    """The ways a faculty sheet may name the subject: its code, short name or name, each part of a code written "A/B" (one
    subject with two codes, e.g. Kannada Samskruthi/Kali Kannada), and a lab also without "lab" ("C" for "C lab")."""
    keys = {str(v).strip().casefold() for v in (row.get("subject_code"), row.get("short_name"), row.get("name"), *more)
            if v and str(v).strip()}
    keys |= {part.strip() for k in keys if "/" in k for part in k.split("/")} - {""}  # "109A/109B": either code
    if kind == "lab":
        keys |= {re.sub(r"\s*\blab$", "", k) for k in keys} - {""}
    return keys


def faculty_for(data, subjects):
    """[(teacher, [(subject label, kind)])]: the faculty who teach any of these subjects, in ID order, and what they teach."""
    out = []
    for f in sorted(data.get("faculty") or [], key=lambda f: str(f.get("faculty_id"))):
        mine = [(label(s), "lab" if is_lab(s) else "theory") for s in subjects
                if _teaches(f, "lab" if is_lab(s) else "theory", subject_keys(s, "lab" if is_lab(s) else "theory"))]
        if mine:
            out.append((f, mine))
    return out


def find_teacher(faculty, typed):
    """The faculty row the coordinator means by `typed`: its ID (T5 = T005), else its name; None if there is none."""
    typed = str(typed or "").strip()
    if not typed:
        return None
    for f in faculty:
        if str(f.get("faculty_id") or "").casefold() == typed.casefold():
            return f
    match = re.fullmatch(r"([A-Za-z]*)\s*0*(\d+)", typed)
    if match:
        for f in faculty:
            theirs = re.fullmatch(r"([A-Za-z]*)\s*0*(\d+)", str(f.get("faculty_id") or ""))
            if theirs and theirs[1].casefold() == match[1].casefold() and int(theirs[2]) == int(match[2]):
                return f
    named = [f for f in faculty if str(f.get("name") or "").strip().casefold() == typed.casefold()]
    return named[0] if len(named) == 1 else None


def give_subject(faculty, teacher_id, subject, hours=None):
    """A new faculty list where `teacher_id` also teaches `subject` (a subject row; as theory or lab by its type), and, when
    `hours` is given, has that many hours a week of that kind."""
    kind = "lab" if is_lab(subject) else "theory"
    name = str(subject.get("subject_code") or subject.get("name") or "").strip()
    out = []
    for f in faculty:
        f = dict(f)
        if f.get("faculty_id") == teacher_id:
            mine = list(f.get(f"{kind}_subjects") or [])
            if not _teaches(f, kind, subject_keys(subject, kind)):
                mine.append(name)
            f[f"{kind}_subjects"] = mine
            if hours is not None:
                f[f"{kind}_hours"] = hours
                f["taken_as_zero"] = [k for k in f.get("taken_as_zero") or [] if k != f"{kind}_hours"]
        out.append(f)
    return out


def _teaches(teacher, kind, keys):
    """Whether the teacher lists the subject (by code, short name or name) among their theory or lab subjects."""
    return bool(keys & {str(c).strip().casefold() for c in teacher.get(f"{kind}_subjects") or []})


def assign_teachers(data, scope, sections, timetable, others=None):
    """See the module text."""
    subjects = branch_subjects(data, scope)
    rows = {(str(s.get("programme") or "").casefold(), label(s)): s for s in subjects}
    faculty = sorted(data.get("faculty") or [], key=lambda f: str(f.get("faculty_id")))
    load = {f["faculty_id"]: {"theory": 0, "lab": 0, **{f"{kind}_limit": hours_left(f, kind, others) for kind in ("theory", "lab")}} for f in faculty}
    busy = {slot: ELSEWHERE for slot in (others or {}).get("teachers") or ()}  # (teacher, day, period number) -> section
    days_used = FacultyDays()  # periods and labs a day per teacher
    for teacher, day, length, lab in (others or {}).get("days") or ():
        days_used.add(teacher, day, length, lab)
    result, moved, problems = {}, [], []
    for index, section in enumerate(sections):
        name = section["section"]
        grid = [r for r in data.get("time_grid") or [] if str(r.get("year") or "") == str(section.get("year"))]
        days = parse_days(grid[0].get("working_days", "Mon-Fri")) if grid else []
        order = days[index % len(days):] + days[:index % len(days)] if days else []
        lunch = afternoon(grid)
        classes = copy.deepcopy((timetable.get(name) or {}).get("classes", []))
        teaching, waiting = [], []
        groups = {}
        for c in classes:
            groups.setdefault(c["subjectId"], []).append(c)
        for subject_id, theirs in sorted(groups.items(), key=lambda g: (g[1][0].get("type") != "lab", -sum(len(c["periods"]) for c in g[1]), g[0])):
            kind = "lab" if theirs[0].get("type") == "lab" else "theory"
            row = rows.get((str(section.get("programme") or "").casefold(), subject_id)) or {}
            code = str(row.get("subject_code") or theirs[0].get("code") or "").strip() or str(row.get("name") or subject_id)
            keys = subject_keys(row, kind, (theirs[0].get("name"), theirs[0].get("code"), subject_id))
            need = sum(len(c["periods"]) for c in theirs)
            able = [f for f in faculty if _teaches(f, kind, keys)]
            if not able and row.get("no_teacher"):  # library and the like: it had no teacher in the timetable it came from
                continue
            if not able:
                problems.append({"section": name, "subject": subject_id, "type": "none", "kind": kind, "need": need,
                                 "reason": f"no teacher in the faculty data teaches {code} ({kind})"})
                continue
            room = [f for f in able if load[f["faculty_id"]][f"{kind}_limit"] is None
                    or load[f["faculty_id"]][kind] + need <= load[f["faculty_id"]][f"{kind}_limit"]]
            if not room:
                blank = [f for f in able if f"{kind}_hours" in (f.get("taken_as_zero") or [])]
                problems.append({"section": name, "subject": subject_id, "type": "hours", "kind": kind, "need": need,
                                 "reason": f"the weekly {kind} hours of {_ids(blank)} are not given" if len(blank) == len(able) else (f"its only teacher, {able[0]['faculty_id']}, has" if len(able) == 1 else
                                            f"{'both' if len(able) == 2 else f'all {len(able)} of'} its teachers ({_ids(able)}) have") + f" used their weekly {kind} hours"})
                continue

            def free_at(teacher, c):
                return (not any((teacher, c["day"], n) in busy for n in c["periods"])
                        and days_used.fits(teacher, c["day"], len(c["periods"]), kind == "lab"))

            def spare(f):
                limit = load[f["faculty_id"]][f"{kind}_limit"]
                return 999 if limit is None else limit - load[f["faculty_id"]][kind]

            best = min(room, key=lambda f: (-sum(free_at(f["faculty_id"], c) for c in theirs), -spare(f), str(f["faculty_id"])))
            teacher = best["faculty_id"]
            load[teacher][kind] += need
            teaching.append({"subjectId": subject_id, "batch": "", "facultyId": teacher})
            for c in theirs:
                if free_at(teacher, c):
                    for n in c["periods"]:
                        busy[(teacher, c["day"], n)] = name
                    days_used.add(teacher, c["day"], len(c["periods"]), kind == "lab")
                else:
                    waiting.append((c, teacher))
        for c, teacher in waiting:  # move each clashing class to a time when the section and its teacher are both free
            classes.remove(c)
            taken = {(k["day"], n) for k in classes for n in k["periods"]}
            lab = c.get("type") == "lab"
            options = [b for b in period_blocks(grid, len(c["periods"]))
                       if not any((b["day"], n) in taken or (teacher, b["day"], n) in busy for n in b["periods"])
                       and days_used.fits(teacher, b["day"], len(c["periods"]), lab)]
            if not options:
                swap = _swap(grid, classes, c, teacher, teaching, waiting, busy, days_used, name)
                if swap is not None:
                    others, b = swap
                    moved.append({"section": name, "subject": c["subjectId"], "teacher": teacher,
                                  "from": f"{c['day']} {c['start']}", "to": f"{b['day']} {b['start']}"})
                    moved += [{"section": name, "subject": k["subjectId"], "teacher": swap_teacher(teaching, k),
                               "from": f"{k['day']} {k['start']}", "to": f"{c['day']} (swapped with {c['subjectId']})"} for k in others]
                    continue
                problems.append({"section": name, "subject": c["subjectId"], "type": "stuck", "teacher": teacher,
                                 "kind": "lab" if lab else "theory", "need": len(c["periods"]), "at": f"{c['day']} {c['start']}",
                                 "reason": f"its teacher {teacher} is busy (or at the day's limit) at every free time of {name} "
                                           f"({c['day']} {c['start']} could not be moved)"})
                continue
            lab_days = {k["day"] for k in classes if k.get("type") == "lab"}
            same = {k["day"] for k in classes if k["subjectId"] == c["subjectId"]}
            per_day = {d: sum(len(k["periods"]) for k in classes if k["day"] == d) for d in days}
            rank = {d: i for i, d in enumerate(order)}
            b = min(options, key=lambda b: (not lab and friday_afternoon(b["day"], b["start"], lunch),
                                            lab and wrong_half(lab, b["start"], lunch), lab and b["day"] in lab_days, b["day"] in same,
                                            not lab and wrong_half(lab, b["start"], lunch), per_day.get(b["day"], 0),
                                            rank.get(b["day"], 99), b["start"]))
            moved.append({"section": name, "subject": c["subjectId"], "teacher": teacher,
                          "from": f"{c['day']} {c['start']}", "to": f"{b['day']} {b['start']}"})
            new = {**c, "day": b["day"], "start": b["start"], "end": b["end"], "periods": b["periods"]}
            classes.append(new)
            for n in b["periods"]:
                busy[(teacher, b["day"], n)] = name
            days_used.add(teacher, b["day"], len(b["periods"]), lab)
        classes.sort(key=lambda c: (_DAYS.index(c["day"]) if c["day"] in _DAYS else 9, norm_time(c["start"])))
        result[name] = {"classes": classes, "teaching": teaching}
    lost = [p for p in problems if "could not be moved" in p["reason"]]
    rules = check_rules(data, sections, result, subjects, lost)
    rules += teacher_rules(result, load, problems)
    return {"timetable": result, "moved": moved, "problems": problems, "load": load, "rules": rules}


def swap_teacher(teaching, k):
    return next((t["facultyId"] for t in teaching if t["subjectId"] == k["subjectId"]), None)


def _swap(grid, classes, c, teacher, teaching, waiting, busy, days_used, name):
    """No free time for `c`: swap it with what sits in another run of the same length where `teacher` can teach (one class,
    two 1-period classes, or a class and a free period), when those classes' teachers can teach at `c`'s time and the swap
    breaks no section rule more than before. They keep their order inside the run. Changes `classes`, `busy` and
    `days_used`; returns (the classes moved, where `c` went) or None."""
    lab = c.get("type") == "lab"
    pending = {id(w) for w, _ in waiting}
    times = {(p["day"], p["periods"][0]): p for p in period_blocks(grid, 1)}
    home = c["periods"]
    before = len(section_problems(grid, classes + [c]))
    best = None
    for run in period_blocks(grid, len(home)):
        if run["day"] == c["day"] and run["periods"] == home:
            continue
        if any((teacher, run["day"], n) in busy for n in run["periods"]) or not days_used.fits(teacher, run["day"], len(home), lab):
            continue
        inside = [k for k in classes if k["day"] == run["day"] and set(k["periods"]) & set(run["periods"])]
        if any(id(k) in pending or not set(k["periods"]) <= set(run["periods"]) or (k.get("type") == "lab") != (c.get("type") == "lab")
               for k in inside):
            continue
        shift = dict(zip(run["periods"], home))
        new, ok = [], True
        for k in inside:
            spots = [shift[n] for n in k["periods"]]
            other = swap_teacher(teaching, k)
            if other is not None and (any((other, c["day"], n) in busy and busy[(other, c["day"], n)] != name for n in spots)
                                      or (run["day"] != c["day"] and not days_used.fits(other, c["day"], len(spots), k.get("type") == "lab"))):
                ok = False
                break
            new.append((k, other, {**k, "day": c["day"], "start": times[(c["day"], spots[0])]["start"],
                                   "end": times[(c["day"], spots[-1])]["end"], "periods": spots}))
        if not ok:
            continue
        moved_c = {**c, "day": run["day"], "start": run["start"], "end": run["end"], "periods": run["periods"]}
        rest = [x for x in classes if all(x is not k for k, _, _ in new)]
        cost = len(section_problems(grid, rest + [moved_c] + [n for _, _, n in new]))
        if cost <= before and (best is None or (cost, len(new)) < best[0]):
            best = ((cost, len(new)), moved_c, new)
    if best is None:
        return None
    _, moved_c, new = best
    for k, other, placed in new:
        classes.remove(k)
        classes.append(placed)
        if other is not None:
            for n in k["periods"]:
                busy.pop((other, k["day"], n), None)
            for n in placed["periods"]:
                busy[(other, placed["day"], n)] = name
            days_used.add(other, k["day"], len(k["periods"]), k.get("type") == "lab", sign=-1)
            days_used.add(other, placed["day"], len(placed["periods"]), k.get("type") == "lab")
    classes.append(moved_c)
    for n in moved_c["periods"]:
        busy[(teacher, moved_c["day"], n)] = name
    days_used.add(teacher, moved_c["day"], len(moved_c["periods"]), lab)
    return [k for k, _, _ in new], {"day": moved_c["day"], "start": moved_c["start"]}


def teacher_rules(timetable, load, problems):
    """[(rule, kept)] about faculty (FACULTY_RULES), read from the finished weeks."""
    broken = {key for key, _ in faculty_problems(timetable)}
    if any(v["theory_limit"] is not None and v["theory"] > v["theory_limit"] or v["lab_limit"] is not None and v["lab"] > v["lab_limit"]
           for v in load.values()):
        broken.add("week")
    if any("could not be moved" not in p["reason"] for p in problems):
        broken.add("eligible")
    return [(text, key not in broken) for key, text in FACULTY_RULES.items()]
