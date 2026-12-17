"""Step 6: the teachers: read or type the faculty, give each subject a teacher, answer doubts, edit the list."""
import re

from timetable_builder.agent.panel import reply, show
from timetable_builder.agent.state import data_of, save_all
from timetable_builder.agent.steps.common import chosen_sections, flow_scope, section_weeks, sections_text
from timetable_builder.agent.steps.guard import earlier_steps_missing
from timetable_builder.agent.steps.people import add_row, checked_line, elsewhere, link, others, saved_rows
from timetable_builder.agent.steps.start import ASK, copying
from timetable_builder.agent.steps.step4 import step4_reply
from timetable_builder.engine.data import combine_inputs
from timetable_builder.ui import screens


def step6_reply(state, name="step6_start", context=None):
    """Step 6: first the faculty list (who teaches what, their hours), then Next gives every class a teacher and checks the
    rules, asking about anything that blocks (teacher_placer), by the program (no AI)."""
    back = earlier_steps_missing(state)
    if back is not None:
        return back
    if not state.get("flow_timetable"):
        return step4_reply(state, "step4_start", {})
    if name == "step6_answer":
        return step6_answers(state, context or {})
    if name in ("step6_edit", "step6_add", "step6_save"):
        return step6_edit(state, name, context or {})
    state["step6_view"] = "check" if name == "step6_check" else "list"
    return step6_result(state)


def step6_result(state, said="", note="", typed=None):
    """Step 6's screen as it stands: the faculty list, or the check with its questions."""
    state["step"] = 6
    asks = link(state)
    state["step6_same"] = [{"name": a["name"], "ids": a["ids"]} for a in asks]
    if state.get("step6_view") == "check" and data_of(state).get("faculty"):
        return step6_check(state, said, note, typed, asks)
    return step6_list(state, (said + " " if said else "") + note, asks)


def _hours(value):
    return f"{value:g}" if isinstance(value, (int, float)) else "not given"


def step6_list(state, said="", asks=()):
    """The faculty who teach the chosen subjects: what they teach, their weekly hours, and hours given in the last check."""
    from timetable_builder.engine.scheduling import teacher_placer
    from timetable_builder.engine.scheduling.subject_placer import branch_subjects, label
    scope = flow_scope(state)
    data = data_of(state)
    faculty = data.get("faculty") or []
    subjects = branch_subjects(data, scope)
    head = f"Year {scope['year']} · Semester {scope['semester']} · faculty for {len(subjects)} subjects"
    if not faculty:
        lines = ["No faculty yet. Upload or paste the faculty file in the chat. It needs: Faculty ID, Name, Department, "
                 "Designation, Theory subjects and Lab subjects (subject codes or names, comma-separated), Theory hours and "
                 "Lab hours a week."]
        lines.append("Or press Add or change teachers to type them.")
        if saved_rows(state):
            lines.append("A teacher who already teaches in a saved timetable needs only their name: their ID, and when they are busy, are known.")
        return reply(((said + " ") if said else "") + "**Step 6:** upload or paste the faculty file, or add teachers beside the chat.",
                      show(state, lambda sid: screens.faculty_list(sid, head, lines, ready=False)))
    found = teacher_placer.faculty_for(data, subjects)
    given = state.get("teacher_load") or {}
    taught = {name for _, mine in found for name, _ in mine}
    nobody = [label(r) for r in subjects if label(r) not in taught]
    lines = [f"{len(found)} of the {len(faculty)} teachers in the file teach these subjects."]
    if nobody:
        lines.append(f"⚠️ Nobody in the file teaches: {', '.join(nobody)}. Press Next and I'll ask who does.")
    lines.append("To change the faculty: press Add or change teachers, upload or paste an updated sheet, or tell me in the chat "
                 "(e.g. \"T005 teaches Maths\").")
    if given:
        lines.append("Given so far: hours from the last check.")

    def so_far(f):
        load = given.get(str(f.get("faculty_id"))) or {}
        return str((load.get("theory") or 0) + (load.get("lab") or 0))

    away = elsewhere(state)
    away = {str(f.get("faculty_id")): away[str(f.get("faculty_id"))] for f, _ in found if str(f.get("faculty_id")) in away}
    for kind in ("theory", "lab"):  # one line for each kind of hours still missing, so a teacher with only one given is not a mystery
        blank = [f for f, mine in found if any(k == kind and f"{kind}_hours" in (f.get("taken_as_zero") or []) for _, k in mine)]
        if not blank:
            continue
        names = [f"{f.get('name')} ({f.get('faculty_id')})" for f in blank]
        already = any(str(f.get("faculty_id")) in away for f in blank)
        example = 16 + away.get(str(blank[0].get("faculty_id")), (0, ""))[0]  # on top of what they teach elsewhere
        lines.append(f"⚠️ Weekly {kind} hours are not given for {', '.join(names[:8])}{f' and {len(names) - 8} more' if len(names) > 8 else ''}, "
                     f"so they get no {kind} classes. Tell me, e.g. \"{blank[0].get('faculty_id')} has {example} {kind} hours\"." + (
                         " Count the hours of all their timetables together." if already else ""))
    if away:
        lines.append(f"🔗 {len(away)} of them already teach{'es' if len(away) == 1 else ''} in other saved timetables: those times are kept free and those hours are counted.")

    table = {"columns": [{"header": "Teacher", "field": "id"}, {"header": "Name", "field": "name"},
                         {"header": "Department", "field": "dept"}, {"header": "Teaches", "field": "teaches"},
                         {"header": "Theory h/week", "field": "theory"}, {"header": "Lab h/week", "field": "lab"},
                         {"header": "Given so far", "field": "given"}] + ([{"header": "Other timetables", "field": "away"}] if away else []),
             "rows": [{"id": str(f.get("faculty_id")), "name": str(f.get("name") or ""), "dept": str(f.get("department") or ""),
                       "teaches": _with_codes(f, subjects),
                       "theory": _hours(f.get("theory_hours")), "lab": _hours(f.get("lab_hours")), "given": so_far(f),
                       **({"away": f"{n} ({where})" if n else "—"} if away else {})}
                      for f, mine in found for n, where in [away.get(str(f.get("faculty_id")), (0, ""))]]}
    if any(f.get("hours_from_week") for f, _ in found):
        lines.insert(1, "The weekly hours are what each teacher teaches in the chosen timetable: it has no hours of its own." if copying(state) else
                     "The weekly hours are what each teacher teaches in this timetable: it was saved without hours.")
    alone = [label(r) for r in subjects if r.get("no_teacher") and label(r) in nobody]
    if alone:
        lines = [x for x in lines if not x.startswith("⚠️ Nobody")]
        asked = [n for n in nobody if n not in alone]
        lines += ([f"⚠️ Nobody in the file teaches: {', '.join(asked)}. Press Next and I'll ask who does."] if asked else []) + [
            f"{', '.join(alone)}: no teacher, as in the chosen timetable."]
    text = f"**Step 6:** {lines[0]} " + (ASK if copying(state) else "Check the list, then press **Next** to give every class a teacher.")
    return reply(((said + " ") if said else "") + text, show(state, lambda sid: screens.faculty_list(
        sid, head, lines, table if found else None, ready=True, go="Keep and continue" if copying(state) else "Next: give teachers and check",
        doubts=same_decisions(asks))))


def _step6_people(state):
    """The teachers the faculty form pages through: those who teach the chosen subjects, in ID order."""
    from timetable_builder.engine.scheduling import teacher_placer
    from timetable_builder.engine.scheduling.subject_placer import branch_subjects
    data = data_of(state)
    return [f for f, _ in teacher_placer.faculty_for(data, branch_subjects(data, flow_scope(state)))]


def _faculty_screen(state, rows=None, note="", new_rows=screens.NEW_ROWS):
    from timetable_builder.engine.scheduling.subject_placer import branch_subjects, label
    if rows is None:
        rows = [(str(f["faculty_id"]), f.get("name") or "", ", ".join(map(str, f.get("theory_subjects") or [])),
                 ", ".join(map(str, f.get("lab_subjects") or [])), f.get("theory_hours"), f.get("lab_hours"), False)
                for f in _step6_people(state)]
    subjects = branch_subjects(data_of(state), flow_scope(state))
    line = "Subjects of these branches: " + ", ".join(
        f"{label(r)}" + (f" ({r['subject_code']})" if r.get("subject_code") else "") for r in subjects) if subjects else ""
    return show(state, lambda sid: screens.faculty_form(sid, rows, note, line, new_rows))


def _save_faculty(state, typed):
    """Save the form: a row with an ID changes that teacher (other columns kept), a row without one is a new teacher, a row
    ticked Remove goes. (message, [problems]); nothing is saved when a row is wrong."""
    found, problems = screens.read_faculty_rows(typed)
    if problems:
        return "", problems
    faculty = [dict(f) for f in data_of(state).get("faculty") or []]
    by_id = {str(f.get("faculty_id")): f for f in faculty}
    gone = {r[0] for r in typed if r[0] and r[6]}
    unknown = [r["faculty_id"] for r in found if r["faculty_id"] and r["faculty_id"] not in by_id]
    if unknown:
        return "", [f"{', '.join(unknown)} is no longer in the faculty list; reopen Add or change teachers"]
    changed = added = 0
    out = []
    for f in faculty:
        if str(f.get("faculty_id")) in gone:
            continue
        mine = next((r for r in found if r["faculty_id"] == str(f.get("faculty_id"))), None)
        if mine is not None:
            edits = {k: v for k, v in mine.items() if k != "faculty_id" and (f.get(k) or None) != (v or None)}
            changed += bool(edits)
            f = {**f, **edits}
            if f.get("taken_as_zero"):
                f["taken_as_zero"] = [k for k in f["taken_as_zero"] if k not in edits]
        out.append(f)
    branch = (flow_scope(state)["branches"] or [""])[0]
    empty = {row[1]: {k for k, v in (("theory_hours", row[4]), ("lab_hours", row[5])) if not v} for row in typed if not row[0]}
    for r in found:
        if not r["faculty_id"]:  # hours left empty are asked for, not taken as "none"
            out.append({**r, **{k: None for k in empty.get(r["name"], ())}, "faculty_id": None, "department": branch, "designation": None,
                        "source": {"file": "step 6", "sheet": None, "row": None}})
            added += 1
    state["inputs"] = combine_inputs.replace_kinds(state["inputs"], {"faculty": out}, "step 6")
    save_all(state)
    parts = [f"{n} {word}" for n, word in ((added, "added"), (changed, "changed"), (len(gone & set(by_id)), "removed")) if n]
    return "✅ Teachers " + (", ".join(parts) if parts else "saved, nothing changed") + ".", []


def step6_edit(state, name, context):
    """The faculty form: open it, add an empty row (only the boxes change), or Save every row and go back to the list."""
    state["step"] = 6
    if name == "step6_edit":
        return reply("**Step 6:** add a teacher or change one beside the chat, then press **Save**.", _faculty_screen(state))
    typed = screens.typed_faculty(context)
    if name == "step6_add":
        return reply(f"Added {screens.NEW_ROWS} more empty rows in **New teachers**; press **Save** when it is right.",
                      _faculty_screen(state, typed))
    said, problems = _save_faculty(state, typed)
    if problems:
        note = "Please fix: " + "; ".join(problems) + ". Nothing is saved yet."
        return reply(note, _faculty_screen(state, typed, note, new_rows=0))
    state["step6_view"] = "list"
    return step6_result(state, said)


def _with_codes(teacher, subjects):
    """What a teacher teaches among these subjects, each with its code ("Communicative English (26BEPHY107)"): two
    branches may give one subject name different codes, and a teacher is matched by the code they list."""
    from timetable_builder.engine.scheduling.subject_placer import is_lab, label
    from timetable_builder.engine.scheduling.teacher_placer import _teaches, subject_keys
    out = []
    for s in subjects:
        kind = "lab" if is_lab(s) else "theory"
        if _teaches(teacher, kind, subject_keys(s, kind)):
            code = str(s.get("subject_code") or "").strip()
            text = label(s) + (f" ({code})" if code else "")
            if text not in out:
                out.append(text)
    return ", ".join(out)


def _subject_teachers(state, row):
    """The faculty rows that teach the subject `row` (by its code, short name or name, as step 6 matches them)."""
    from timetable_builder.engine.scheduling.subject_placer import is_lab
    from timetable_builder.engine.scheduling.teacher_placer import _teaches, subject_keys
    kind = "lab" if is_lab(row) else "theory"
    return [f for f in data_of(state).get("faculty") or [] if _teaches(f, kind, subject_keys(row, kind))]


def _step6_doubts(problems, state=None):
    """One problem for each subject that blocks: nobody teaches it, its teachers have no hours left, or a class could not move.
    `question` is the full sentence the AI reads with an answer; `headline` is the short line shown in the panel."""
    groups = {}
    for p in problems:
        groups.setdefault((p["subject"], p.get("type")), []).append(p)
    doubts = []
    for (subject, kind_of), items in groups.items():
        p = items[0]
        where = sections_text(i["section"] for i in items)
        row = _subject_row(state, subject) if state is not None else None
        teachers = _subject_teachers(state, row) if row is not None else []
        if kind_of == "none":
            q = (f"Nobody in the faculty file teaches {subject} ({p['kind']}), needed in {where} ({p['need']} h a week each). "
                 "Who teaches it?")
            headline = f"{subject} ({p['kind']}) in {where}: nobody in the faculty file teaches it."
        elif kind_of == "hours":
            q = (f"{subject} ({p['kind']}) needs a teacher in {where} ({p['need']} h a week each): {p['reason']}. "
                 "Who else can teach it? You can add their hours too, e.g. T005, 12.")
            if "are not given" in p["reason"]:
                headline = f"{subject} ({p['kind']}) in {where}: the weekly {p['kind']} hours of its teachers are not given."
            else:
                many = f"all {len(teachers)} of its teachers have" if len(teachers) > 1 else "its teacher has" if teachers else "its teachers have"
                headline = f"{subject} ({p['kind']}) in {where}: {many} used their weekly {p['kind']} hours."
        else:
            q = (f"{subject} in {where}: its teacher {p.get('teacher')} is busy at every free time. Who else can teach it?")
            headline = f"{subject} in {where}: its teacher {p.get('teacher')} is busy at every free time."
        need = sum(i.get("need") or 0 for i in items)
        doubts.append({"subject": subject, "question": q, "headline": headline, "type": kind_of, "kind": p.get("kind"), "need": need,
                       "each": p.get("need") or 0, "count": len(items)})
    return doubts


def _free_hours(state, teacher, kind):
    """Weekly hours of `kind` the teacher still has: their limit less what this check gave them and what they teach in other
    saved timetables; None when they have no limit given."""
    limit = teacher.get(f"{kind}_hours")
    if not isinstance(limit, (int, float)):
        return None
    fid = str(teacher.get("faculty_id"))
    used = ((state.get("teacher_load") or {}).get(fid) or {}).get(kind, 0)
    if not teacher.get("hours_from_week"):
        used += (((others(state) or {}).get("load") or {}).get(fid) or {}).get(kind, 0)
    return limit - used


def _raise_share(d, teachers):
    """Hours added to each of the subject's `teachers` so that every section can have one of them: a class takes all of its
    subject's hours from one teacher, so with fewer teachers than sections a teacher takes more than one."""
    return d["each"] * -(-d["count"] // max(teachers, 1))


def _fix_options(state, d):
    """The fixes to pick from for one problem [{"label", "value"}], the best first: use a teacher who is free (`use:ID`), give
    the subject's own teachers more hours (`raise`), or leave it (`skip`)."""
    row = _subject_row(state, d["subject"])
    options = []
    if row is not None:
        current = _subject_teachers(state, row)
        mine = {str(f.get("faculty_id")) for f in current}
        branches = {str(b).casefold() for b in flow_scope(state).get("branches") or []} | {str(f.get("department") or "").casefold() for f in current}
        pool, seen = [], set()
        for f in _everyone(state):
            fid = str(f.get("faculty_id"))
            if fid in mine or fid in seen:
                continue
            seen.add(fid)
            free = _free_hours(state, f, d["kind"])
            if free is not None and free > 0:
                pool.append((str(f.get("department") or "").casefold() not in branches, -free, fid, f, free))
        best = [(f, free) for *_, f, free in sorted(pool, key=lambda x: x[:3])[:3]]
        if d["type"] == "hours" and current:
            options.append({"label": f"Give {'each of its ' + str(len(current)) + ' teachers' if len(current) != 1 else 'its teacher'} the hours needed "
                                     f"(about {_raise_share(d, len(current))} h {'each ' if len(current) != 1 else ''}a week)", "value": "raise"})
        options += [{"label": f"Use {f.get('name') or f.get('faculty_id')} ({f.get('faculty_id')}), {free:g} h free",
                     "value": f"use:{f.get('faculty_id')}"} for f, free in best]
    return options + [{"label": "Leave it for now", "value": "skip"}]


def same_decisions(asks, note="", typed=None):
    """The saved-teacher questions (people.link) as decisions: a dropdown for each with the first saved teacher picked, or None."""
    if not asks:
        return None
    items = [(a["headline"], (typed or {}).get(f"a{i}") or a["options"][0]["value"], a["options"]) for i, a in enumerate(asks, start=1)]
    return {"intro": (note + "\n\n" if note else "") + "❓ Are these teachers already saved? The likely answer is picked for each. Change any of them, then press Apply fixes.",
            "action": "step6_answer", "button": "Apply fixes", "label": "Answer", "items": items}


def step6_check(state, said="", note="", typed=None, asks=()):
    """Each class's teacher; a class whose teacher is busy moved to a time both are free, keeping the step 4 rules; a question
    with a box for each blocker."""
    from collections import Counter
    from timetable_builder.engine.scheduling import teacher_placer
    scope = flow_scope(state)
    sections = chosen_sections(state)
    data = data_of(state)
    result = teacher_placer.assign_teachers(data, scope, sections, state.get("flow_timetable") or {}, others(state))
    state["teacher_timetable"] = result["timetable"]
    people = {str(f.get("faculty_id")): f for f in data["faculty"]}
    used = {t: v for t, v in result["load"].items() if v["theory"] or v["lab"]}
    lines = [f"{len(used)} teacher{'s' if len(used) != 1 else ''} teach these {len(sections)} sections."]
    state["teacher_load"] = {t: {"theory": v["theory"], "lab": v["lab"]} for t, v in result["load"].items()}
    missing = [p for p in result["problems"] if "could not be moved" not in p["reason"]]
    stuck = [p for p in result["problems"] if "could not be moved" in p["reason"]]
    if not missing and not stuck:
        lines.append("✅ Every class has a teacher and no teacher is in two places at once.")
    doubts = _step6_doubts(result["problems"], state)
    state["step6_doubts"] = doubts
    status = lines[1] if len(lines) > 1 else lines[0]
    if doubts:
        status = (f"⚠️ {len(doubts)} problem{'s' if len(doubts) != 1 else ''} to fix: "
                  + " ".join(d["headline"] for d in doubts[:2]) + (f" And {len(doubts) - 2} more." if len(doubts) > 2 else ""))
    away = elsewhere(state)
    away = {t: away[t] for t in used if t in away}

    def hours(v, kind):
        limit = v[f"{kind}_limit"]
        return f"{v[kind]}" + (f" of {limit:g}" if isinstance(limit, (int, float)) else "")

    teaches = {}  # teacher -> {"Communicative English (26BEPHY107)", ...}: the code shows which branch's subject it is
    for section, mine in result["timetable"].items():
        codes = {c["subjectId"]: c.get("code") for c in mine["classes"]}
        for t in mine["teaching"]:
            code = codes.get(t["subjectId"])
            teaches.setdefault(t["facultyId"], set()).add(t["subjectId"] + (f" ({code})" if code else ""))
    table = {"columns": [{"header": "Teacher", "field": "id"}, {"header": "Name", "field": "name"},
                         {"header": "Subjects", "field": "subjects"}, {"header": "Theory hours", "field": "theory"},
                         {"header": "Lab hours", "field": "lab"}] + ([{"header": "Other timetables", "field": "away"}] if away else []),
             "rows": [{"id": t, "name": str(people.get(t, {}).get("name") or ""), "subjects": ", ".join(sorted(teaches.get(t, ()))),
                       "theory": hours(v, "theory"), "lab": hours(v, "lab"),
                       **({"away": f"{away[t][0]} ({away[t][1]})" if t in away else "—"} if away else {})} for t, v in sorted(used.items())]}
    ask = same_decisions(asks, note, typed)
    if doubts:
        intro = ("❓ Problems to fix: each has a fix picked for you. Change any of them, then press Apply fixes. You can also say "
                 "who in the chat, or upload an updated faculty sheet.")
        items = []
        for i, d in enumerate(doubts, start=1):
            options = _fix_options(state, d)
            d["options"] = options
            items.append((d["headline"], (typed or {}).get(f"a{len(asks) + i}") or options[0]["value"], options))
        ask = {"intro": (note + "\n\n" if note else "") + (intro if not asks else "❓ Decide each below: the likely answer is picked for you. Change any of them, then press Apply fixes."),
               "action": "step6_answer", "button": "Apply fixes", "label": "Fix", "items": (ask["items"] if ask else []) + items}
    from timetable_builder.agent.steps.step5 import with_rooms
    placed = with_rooms(state)  # with the step 5 rooms
    lines += checked_line(state)
    weeks = section_weeks(state, placed)
    head = f"Year {scope['year']} · Semester {scope['semester']} · {len(used)} teachers · {len(result['moved'])} classes moved"
    text = (said + " " if said else "") + f"**Step 6:** {note + ' ' if note else ''}{status}"
    if doubts or asks:
        text += " Pick an answer for each beside the chat."
    return reply(text.strip(), show(state, lambda sid: screens.timetable_panel(
        sid, weeks, "Step 6 · Teachers", head, [("Back: faculty list", "step6_start", False), ("Change rooms", "step5_change", False), ("Next: final timetable", "step7_start", True)],
        current=6, homes=state.get("homes"), lines=lines, table=table if used else None, doubts=ask)))


def clear_faculty(state):
    """In step 6 a faculty sheet is the whole, updated list: the old one is cleared before it is read (and returned, to be put
    back if the new one cannot be read)."""
    old = [dict(f) for f in data_of(state).get("faculty") or []]
    state["inputs"] = combine_inputs.replace_kinds(state["inputs"], {"faculty": []}, "step 6")
    save_all(state)
    return old


_TITLES = re.compile(r"\b(mr|mrs|ms|miss|dr|prof)\b\.?", re.IGNORECASE)
_MORE = re.compile(r"\b(increase|increased|raise|more|need|needed|needs|enough|required|extra|add)\b", re.IGNORECASE)


def _plain(text):
    return " ".join(re.findall(r"[a-z0-9]+", _TITLES.sub(" ", str(text or "")).casefold()))


def read_answer(faculty, typed):
    """(teacher row or None, hours) from an answer: "T005", "T005, 12", a full name, or a sentence that names one teacher by
    ID or name ("use Mrs. Lalitha K and increase her hours to needed hours"). `hours` is a number when one is given with
    h/hours (or after a comma), "needed" when the answer asks for more hours without a number, else None."""
    from timetable_builder.engine.scheduling.teacher_placer import find_teacher
    text = str(typed or "").strip()
    match = re.fullmatch(r"(.+?)(?:\s*[,;]\s*(\d+(?:\.\d+)?)\s*(?:h|hrs?|hours?)?)?", text)
    teacher = find_teacher(faculty, match[1]) if match else None
    hours = float(match[2]) if teacher is not None and match[2] else None
    if teacher is None:
        found = {id(f): f for token in re.findall(r"\b[A-Za-z]{1,3}\d{1,4}\b", text) if (f := find_teacher(faculty, token))}
        if not found:
            plain = _plain(text)
            named = [f for f in faculty if _plain(f.get("name")) and re.search(rf"\b{re.escape(_plain(f.get('name')))}\b", plain)]
            longest = max((len(_plain(f.get("name"))) for f in named), default=0)
            found = {id(f): f for f in named if len(_plain(f.get("name"))) == longest}
        teacher = next(iter(found.values())) if len(found) == 1 else None
        number = re.search(r"(\d+(?:\.\d+)?)\s*(?:h|hrs?|hours?)\b", text, re.IGNORECASE)
        hours = float(number[1]) if number else None
    if hours is None and _MORE.search(text):
        hours = "needed"
    elif hours is not None and hours == int(hours):
        hours = int(hours)
    return teacher, hours


def _subject_row(state, subject_name):
    from timetable_builder.engine.scheduling.subject_placer import branch_subjects, label
    want = str(subject_name or "").strip().casefold()
    return next((r for r in branch_subjects(data_of(state), flow_scope(state))
                 if want in {str(v).strip().casefold() for v in (label(r), r.get("name"), r.get("short_name"), r.get("subject_code")) if v}),
                None)


def _give(state, row, teacher, hours, need=0):
    """Save: `teacher` (a faculty row) teaches the subject `row`; `hours` a number (their new weekly hours of that kind),
    "needed" (raised by what is still missing: the hours they already give, last check, plus `need`), or None (kept)."""
    from timetable_builder.engine.scheduling import teacher_placer
    from timetable_builder.engine.scheduling.subject_placer import is_lab, label
    add_row(state, teacher)  # a saved teacher who was not in this list yet
    data = data_of(state)
    kind = "lab" if is_lab(row) else "theory"
    if hours == "needed":
        given = ((state.get("teacher_load") or {}).get(str(teacher["faculty_id"])) or {}).get(kind) or 0
        now = teacher.get(f"{kind}_hours")
        if not teacher.get("hours_from_week"):  # their weekly hours are for every timetable they teach in
            given += (((others(state) or {}).get("load") or {}).get(str(teacher["faculty_id"])) or {}).get(kind, 0)
        hours = max(now if isinstance(now, (int, float)) else 0, given + (need or 0))
    if isinstance(hours, float) and hours == int(hours):
        hours = int(hours)
    faculty = teacher_placer.give_subject(data.get("faculty") or [], teacher["faculty_id"], row, hours)
    state["inputs"] = combine_inputs.replace_kinds(state["inputs"], {"faculty": faculty}, "step 6")
    save_all(state)
    return f"{teacher['faculty_id']} teaches {label(row)}" + (f" ({hours:g} {kind} h a week)" if hours is not None else "")


def _everyone(state):
    """Who an answer may name: this list's teachers, then the other saved ones."""
    return (data_of(state).get("faculty") or []) + saved_rows(state)


def give_teacher_to(state, subject_name, typed, need=0):
    """Make the teacher named in `typed` (read_answer) teach the scope's subject named `subject_name` (its label, name or
    code). (message, ok)."""
    row = _subject_row(state, subject_name)
    if row is None:
        return f"{subject_name} is not one of the chosen subjects", False
    teacher, hours = read_answer(_everyone(state), typed)
    if teacher is None:
        return f"{str(typed).strip()} is not in the faculty list", False
    return _give(state, row, teacher, hours, need), True


_UNDERSTAND = """You read a timetable coordinator's answers to questions about who teaches a subject.
For each answer, find the teacher or teachers it means in the FACULTY list below (by ID, full or partial name, department or
anything else the answer says) and the weekly hours it asks for.
Reply with JSON only: {{"answers": [{{"q": <question number>, "teachers": [{{"id": "<Faculty ID from the list>",
"hours": <a number of weekly hours | "needed" | null>}}], "unclear": "<empty, or one short sentence saying what is unclear>"}}]}}
- "hours": a number when the answer gives one for that teacher; "needed" when it asks for more hours, enough hours or the
  hours needed without a number; null when it says nothing about hours.
- Use only IDs from the FACULTY list. If the answer could mean more than one teacher, or nobody in the list, give no
  teachers and say why in "unclear" (name the possible teachers with their IDs).

QUESTIONS AND ANSWERS:
{answers}

FACULTY (ID | name | department | theory subjects | lab subjects | theory hours | lab hours | hours given so far):
{faculty}
"""


def _faculty_lines(state):
    given = state.get("teacher_load") or {}
    def subjects(f, kind):
        return ", ".join(map(str, f.get(f"{kind}_subjects") or [])) or "-"
    return "\n".join(
        f"{f.get('faculty_id')} | {f.get('name') or ''} | {f.get('department') or ''} | {subjects(f, 'theory')} | "
        f"{subjects(f, 'lab')} | {_hours(f.get('theory_hours'))} | {_hours(f.get('lab_hours'))} | "
        f"{(given.get(str(f.get('faculty_id'))) or {}).get('theory', 0)} theory, {(given.get(str(f.get('faculty_id'))) or {}).get('lab', 0)} lab"
        for f in _everyone(state))


def _ai_reading(state, doubts, typed):
    """{question number: {"teachers": [(faculty row, hours)], "unclear": text}} from the AI, every ID checked against the
    faculty list; None when the AI cannot be asked or its reply cannot be read."""
    import json
    from timetable_builder.agent import models
    from timetable_builder.engine.scheduling.teacher_placer import find_teacher
    asked = "\n".join(f"{i}. QUESTION: {d['question']}\n   ANSWER: {typed[f'a{i}']}"
                      for i, d in enumerate(doubts, start=1) if typed.get(f"a{i}"))
    try:
        reply_text = models.understand(_UNDERSTAND.format(answers=asked, faculty=_faculty_lines(state)))
        answers = json.loads(re.sub(r"^```(?:json)?|```$", "", str(reply_text).strip()).strip())["answers"]
    except Exception:  # no AI, or a reply that is not the JSON asked for: the program reads the answers itself
        return None
    faculty = _everyone(state)
    out = {}
    for a in answers if isinstance(answers, list) else []:
        try:
            q = int(a.get("q"))
        except (TypeError, ValueError, AttributeError):
            continue
        teachers, unknown = [], []
        for t in a.get("teachers") or []:
            row = find_teacher(faculty, str((t or {}).get("id") or ""))
            hours = (t or {}).get("hours")
            hours = hours if hours == "needed" or isinstance(hours, (int, float)) and not isinstance(hours, bool) and hours > 0 else None
            (teachers.append((row, hours)) if row is not None else unknown.append(str((t or {}).get("id"))))
        unclear = str(a.get("unclear") or "").strip()
        if unknown:
            unclear = (unclear + " " if unclear else "") + f"{', '.join(unknown)} is not in the faculty list."
        out[q] = {"teachers": teachers, "unclear": unclear}
    return out


def _same_answers(state, same, raw):
    """Apply the answers to the saved-teacher questions (same:<ID> or new): (what was saved, in one line, [what did not work])."""
    from timetable_builder.agent.steps.people import same_teacher
    done, failed = [], []
    for j, q in enumerate(same, start=1):
        value = raw.get(f"a{j}", "")
        if value == "new" or value.startswith("same:") and value[5:] in q["ids"]:
            message, ok = same_teacher(state, q["name"], "" if value == "new" else value[5:])
            (done if ok else failed).append(message)
        elif value:
            failed.append(f"{q['name']}: {value[5:] if value.startswith('same:') else value} is not one of the choices")
    return ("✅ " + "; ".join(done) + "." if done else ""), failed


def step6_answers(state, context):
    """The answers typed under the step 6 questions, read by the AI (models.understand): who teaches each subject, and their
    hours. Every teacher it names is checked against the faculty list; a clear answer is saved at once, an unclear one comes
    back in its box with what is unclear. Without the AI, the program reads each answer itself (read_answer)."""
    same = state.get("step6_same") or []
    k = len(same)
    doubts = [] if state.get("step6_view") == "list" else state.get("step6_doubts") or []
    raw = {f"a{i}": str(context.get(f"a{i}") or "").strip() for i in range(1, k + len(doubts) + 1)}
    said, failed = _same_answers(state, same, raw)
    typed = {f"a{i}": raw[f"a{k + i}"] for i in range(1, len(doubts) + 1)}
    if not doubts or not any(typed.values()):  # only saved-teacher answers (or nothing at all)
        return step6_result(state, said, note="Please fix: " + "; ".join(failed) + "." if failed else "" if said else "Pick an answer for at least one.")
    state["step6_view"] = "check"
    faculty = _everyone(state)
    coded = {}  # the fixes picked in the panel: use:<ID>, raise, skip
    for i, d in enumerate(doubts, start=1):
        value = typed[f"a{i}"]
        row = _subject_row(state, d["subject"])
        if value == "skip":
            coded[i] = {"teachers": [], "unclear": ""}
        elif value == "raise" and row is not None:
            mine = _subject_teachers(state, row)
            coded[i] = {"teachers": [(f, "needed") for f in mine], "unclear": "", "share": _raise_share(d, len(mine))}
        elif value.startswith("use:"):
            teacher = next((f for f in faculty if str(f.get("faculty_id")) == value[4:]), None)
            coded[i] = {"teachers": [(teacher, "needed")] if teacher else [], "unclear": "" if teacher else f"{value[4:]} is not in the faculty list"}
    free_text = {k: ("" if int(k[1:]) in coded else v) for k, v in typed.items()}
    reading = _ai_reading(state, doubts, free_text) if any(free_text.values()) else {}
    if reading is None:
        reading = {}
        for i in range(1, len(doubts) + 1):
            if free_text[f"a{i}"]:
                teacher, hours = read_answer(faculty, free_text[f"a{i}"])
                reading[i] = {"teachers": [(teacher, hours)] if teacher else [],
                              "unclear": "" if teacher else "I could not find a teacher in it: give their Teacher ID or full name as in the faculty list"}
    reading = {**reading, **coded}
    wrong = []
    for i in range(1, len(doubts) + 1):
        got = reading.get(i) or {}
        if typed[f"a{i}"] and typed[f"a{i}"] != "skip" and (not got.get("teachers") or got.get("unclear")):
            why = (got.get("unclear") or "I could not tell which teacher you mean").rstrip(". ")
            wrong.append(f"question {i} (\"{typed[f'a{i}']}\"): {why}")
    if wrong:
        return step6_result(state, said, note="Please fix: " + "; ".join(wrong + failed) + ".", typed={f"a{k + i}": typed[f"a{i}"] for i in range(1, len(doubts) + 1)})
    done = []
    for i, d in enumerate(doubts, start=1):
        got = reading.get(i)
        if not typed[f"a{i}"] or not got or not got["teachers"]:
            continue
        row = _subject_row(state, d["subject"])
        if row is None:
            continue
        share = got.get("share") or -(-(d.get("need") or 0) // len(got["teachers"]))  # the needed hours shared between the teachers named
        for teacher, hours in got["teachers"]:
            done.append(_give(state, row, teacher, hours, share))
    return step6_result(state, (said + " " if said else "") + ("✅ Saved: " + "; ".join(done) + "." if done else "" if said else "Nothing changed: those problems are left as they are."),
                        note="Please fix: " + "; ".join(failed) + "." if failed else "")
