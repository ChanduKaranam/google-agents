"""Changes asked for in words, and questions about the data, for the chat.

change: the AI turns what the coordinator typed ("30 seats for all labs", "C lab is 3 periods a week", "1CSE05 has 72
students") into changes to the data sheets; the program checks every change (the sheet and column exist, numbers are
numbers, each change finds the rows it names) and shows them in the panel. Nothing is saved until the coordinator presses
Save; Cancel drops them. The AI never writes to the data itself.

look_up: the facts a question needs (a section's week with its rooms and teachers, where and when a room is used, a lab's
rooms and the sections short of one, a teacher's classes and hours, a subject), found by the program from the names the
question mentions, for the chat to answer from instead of guessing.
"""
import json
import re

from timetable_builder.agent.state import data_of, save_all
from timetable_builder.agent.steps.common import carry_skips
from timetable_builder.engine.data import combine_inputs
from timetable_builder.engine.data.names import same_name

SHEETS = {  # what the AI may change: sheet -> {column: "text" | "number" | "list"}
    "rooms": {"room": "text", "type": "text", "department": "text", "seats": "number"},
    "labs": {"lab_name": "text", "programme": "text", "rooms": "list"},
    "subjects": {"programme": "text", "subject_code": "text", "short_name": "text", "name": "text", "type": "text",
                 "periods_per_week": "number", "block_periods": "number"},
    "sections": {"section": "text", "programme": "text", "students": "number", "lab_batches": "number"},
    "faculty": {"faculty_id": "text", "name": "text", "department": "text", "designation": "text",
                "theory_subjects": "list", "lab_subjects": "list", "theory_hours": "number", "lab_hours": "number"},
}
TIMES = {"year": "number", "period": "text", "start": "text", "end": "text"}  # the time_grid sheet: only in steps 1 to 3, before anything is placed
NEEDS = {"time_grid": ("year", "period", "start", "end"), "rooms": ("room",), "labs": ("lab_name", "rooms"), "subjects": ("programme", "name", "type", "periods_per_week"),
         "sections": ("section", "programme", "students"), "faculty": ("name",)}

_CHANGE = """You turn a timetable coordinator's request into changes to their data. The sheets and their columns:
- rooms: room, type ("classroom" or "lab"), department, seats (number)
- labs: lab_name (a lab subject), programme, rooms (list of room names): which rooms each lab subject uses
- subjects: programme, subject_code, short_name, name, type ("theory" or "lab"), periods_per_week (number), block_periods (number)
- sections: section, programme, students (number), lab_batches (number)
- faculty: faculty_id, name, department, designation, theory_subjects (list), lab_subjects (list), theory_hours (number), lab_hours (number)
{times}
Reply with JSON only:
{{"changes": [
  {{"sheet": "<sheet>", "where": {{"<column>": "<value>"}}, "set": {{"<column>": <new value>}}}},
  {{"sheet": "<sheet>", "add": {{"<column>": <value>}}}},
  {{"sheet": "<sheet>", "where": {{"<column>": "<value>"}}, "remove": true}}],
 "unclear": "<empty, or one short sentence saying what is unclear or cannot be done with these sheets>"}}
- "where" picks rows: every column given must match (without case); an empty "where" means every row of the sheet.
  For rooms, "type": "lab" means every lab room and "type": "classroom" every classroom.
- To add a room to a lab or take one out, set that labs row's "rooms" to the whole new list. A new lab room for a lab
  needs both: add the rooms row, and set the labs row's rooms. A lab named in short ("graphics lab", "C lab") is the labs or
  subjects row whose name means it.
- Use only names that are in the DATA below. Never invent a row, a column or a value the request does not give.
- If the request is not a change to this data (a question, a new feature, a rule), give no changes and say so in "unclear".

REQUEST: {request}

DATA (names only):
{data}
"""


def _names(data, times=False):
    """Each row as `column=value` pairs (only the columns that name it), one sheet per line, so the AI copies the values
    exactly as they are."""
    keys = {"rooms": ("room", "type", "department", "seats"), "labs": ("programme", "lab_name", "rooms"),
            "subjects": ("programme", "name", "type", "periods_per_week"), "sections": ("section", "programme", "students"),
            "faculty": ("faculty_id", "name"), **({"time_grid": ("year", "period", "start", "end")} if times else {})}
    def show(row, columns):
        return "{" + ", ".join(f"{c}={_show(row.get(c)) if row.get(c) not in (None, '') else '-'}" for c in columns) + "}"
    return "\n".join(f"{kind}: " + " ".join(show(r, columns) for r in data.get(kind) or []) for kind, columns in keys.items())


def _label(kind, row):
    return {"rooms": lambda r: str(r.get("room")), "labs": lambda r: f"{r.get('programme') or 'all'} · {r.get('lab_name')}",
            "subjects": lambda r: f"{r.get('programme')} · {r.get('name') or r.get('short_name')} ({r.get('type')})",
            "time_grid": lambda r: f"Year {r.get('year')} {r.get('period')}",
            "sections": lambda r: str(r.get("section")), "faculty": lambda r: f"{r.get('faculty_id')} {r.get('name') or ''}".strip()}[kind](row)


def _matches(kind, row, where):
    for column, wanted in (where or {}).items():
        have, wanted = row.get(column), str(wanted if wanted is not None else "").strip().casefold()
        if wanted in ("-", "(blank)", "none", "null"):  # the DATA list writes a blank as "-"
            wanted = ""
        if kind == "rooms" and column == "type":
            lab = "lab" in str(have or "").lower()
            if (wanted == "lab") != lab:
                return False
        elif isinstance(have, (list, tuple)):
            if wanted not in {str(x).strip().casefold() for x in have}:
                return False
        elif str(have if have is not None else "").strip().casefold() != wanted:
            return False
    return True


def _value(kind, column, value):
    """The value as the sheet keeps it, or raises ValueError with a reason."""
    how = {**SHEETS, "time_grid": TIMES}[kind][column]
    if how == "number":
        number = float(str(value).strip())
        if number < 0 or number != int(number):
            raise ValueError(f"{column.replace('_', ' ')} must be a whole number, not {value}")
        return int(number)
    if how == "list":
        items = value if isinstance(value, (list, tuple)) else re.split(r"[,;]", str(value))
        return [str(x).strip() for x in items if str(x).strip()]
    text = str(value).strip()
    if kind == "time_grid" and column in ("start", "end"):
        match = re.fullmatch(r"(\d{1,2})[:.](\d{2})", text)
        if not match or int(match[1]) > 23 or int(match[2]) > 59:
            raise ValueError(f"{value} is not a time such as 08:30")
        return f"{int(match[1]):02d}:{match[2]}"
    if kind == "rooms" and column == "type":
        text = "lab" if "lab" in text.lower() else "classroom"
    if kind == "subjects" and column == "type":
        text = "lab" if "lab" in text.lower() else "theory"
    return text


def _show(value):
    if isinstance(value, (list, tuple)):
        return ", ".join(map(str, value)) or "(blank)"
    return "(blank)" if value is None or value == "" else str(value)


def _for_rooms(shown, rooms, labs):
    """Adds "for" to each shown row: for a room, the labs (with their branch) that use it ("CSE · C lab"), or Classroom, or
    "No lab uses it"; blank for any other sheet."""
    kind = {str(r.get("room")): str(r.get("type") or "").casefold() for r in rooms}
    used = {}
    for lab in labs:
        for room in lab.get("rooms") or []:
            name = f"{lab.get('programme') or 'all'} · {lab.get('lab_name')}"
            if name not in used.setdefault(str(room), []):
                used[str(room)].append(name)
    for r in shown:
        r["for"] = ""
        if r["sheet"] == "rooms":
            room = r["row"]
            r["for"] = ", ".join(used.get(room, [])) or ("Classroom" if kind.get(room) != "lab" else "No lab uses it")


def read_changes(data, reply, columns=None):
    """(rows to show [{sheet, row, column, now, new}], new sheets {kind: rows}, [problem]) from the AI's JSON reply. `columns`: the
    sheets that may change and their columns (SHEETS)."""
    columns = columns or SHEETS
    sheets = {kind: [dict(r) for r in data.get(kind) or []] for kind in columns}
    shown, touched, problems, renamed = [], set(), [], []
    for change in reply.get("changes") or []:
        kind = str((change or {}).get("sheet") or "").strip().lower()
        if kind not in columns:
            problems.append(f"there is no {kind or 'such'} sheet")
            continue
        where = change.get("where") or {}
        bad = [c for c in list(where) + list((change.get("set") or {})) + list((change.get("add") or {})) if c not in columns[kind]]
        if bad:
            problems.append(f"{kind} has no {', '.join(bad)} column")
            continue
        try:
            if change.get("add"):
                row = {c: _value(kind, c, v) for c, v in change["add"].items() if v not in (None, "", [], "-")}  # left out: not given
                missing = [c for c in NEEDS[kind] if row.get(c) in (None, "", [])]
                if missing:
                    problems.append(f"a new {kind} row needs {', '.join(missing)}")
                    continue
                sheets[kind].append({**row, "source": {"file": "chat", "sheet": None, "row": None}})
                touched.add(kind)
                shown.append({"sheet": kind, "row": _label(kind, row), "column": "new row", "now": "", "new": "added"})
                continue
            rows = [r for r in sheets[kind] if _matches(kind, r, where)]
            if not rows:
                problems.append(f"no {kind} row has {', '.join(f'{c} {v}' for c, v in where.items())}")
                continue
            if change.get("remove"):
                sheets[kind] = [r for r in sheets[kind] if not any(r is x for x in rows)]
                touched.add(kind)
                shown += [{"sheet": kind, "row": _label(kind, r), "column": "whole row", "now": "", "new": "removed"} for r in rows]
                continue
            new = {c: _value(kind, c, v) for c, v in (change.get("set") or {}).items()}
        except (ValueError, TypeError) as error:
            problems.append(str(error))
            continue
        for r in rows:
            for column, value in new.items():
                if r.get(column) != value:
                    if (kind, column) == ("subjects", "name"):
                        renamed.append((str(r.get("programme")), str(r.get(column) or ""), value))
                    shown.append({"sheet": kind, "row": _label(kind, r), "column": column.replace("_", " "),
                                  "now": _show(r.get(column)), "new": _show(value)})
                    r[column] = value
                    if r.get("taken_as_zero"):
                        r["taken_as_zero"] = [k for k in r["taken_as_zero"] if k != column]
                    touched.add(kind)
    if renamed and sheets.get("sections"):  # each section keeps to its own subjects (first-year cycles) under the new names
        sheets["sections"] = carry_skips(sheets["sections"], sheets["subjects"], renamed)
        touched.add("sections")
    _for_rooms(shown, sheets.get("rooms") or data.get("rooms") or [], sheets.get("labs") if "labs" in sheets else data.get("labs") or [])
    _for_rooms(shown, sheets.get("rooms") or data.get("rooms") or [], sheets["labs"] if "labs" in sheets else data.get("labs") or [])
    return shown, {kind: sheets[kind] for kind in touched}, problems


def plan_subject_hours(state, subject, hours, more=False):
    """Every teacher of one subject gets `hours` a week of that subject's kind (theory or lab), or `hours` more: kept in
    state["pending_change"] for Save changes like any other change, with no AI (the program finds the teachers, as step 6 does).
    Returns {"ok", "changes", "teachers", "problems", "unclear"}, or {"ok": False, "error"} when the subject is not found."""
    from timetable_builder.agent.steps.common import flow_scope
    from timetable_builder.engine.scheduling.subject_placer import branch_subjects, is_lab, label
    from timetable_builder.engine.scheduling.teacher_placer import faculty_for
    data = state_data = data_of(state)
    subjects = branch_subjects(state_data, flow_scope(state))
    wanted = str(subject or "").strip().casefold()
    exact = [r for r in subjects if wanted in (label(r).casefold(), str(r.get("name") or "").casefold(), str(r.get("subject_code") or "").casefold())]
    close = [r for r in subjects if wanted and wanted in label(r).casefold()]
    found = exact or close
    names = list(dict.fromkeys(label(r) for r in found))
    if len(names) != 1:
        every = ", ".join(dict.fromkeys(label(r) for r in subjects))
        return {"ok": False, "error": (f"'{subject}' fits more than one subject ({', '.join(names)}): say which." if names
                                        else f"There is no subject '{subject}' here. The subjects are: {every}.")}
    try:
        hours = _value("faculty", "theory_hours", hours)
    except (ValueError, TypeError) as error:
        return {"ok": False, "error": str(error)}
    chosen = next(r for r in found if label(r) == names[0])
    column = "lab_hours" if is_lab(chosen) else "theory_hours"
    teachers = faculty_for(data, [chosen])
    changes = []
    for teacher, _ in teachers:
        now = teacher.get(column) if isinstance(teacher.get(column), (int, float)) else 0
        changes.append({"sheet": "faculty", "where": {"faculty_id": teacher.get("faculty_id")}, "set": {column: now + hours if more else hours}})
    rows, sheets, problems = read_changes(data, {"changes": changes}, SHEETS)
    unclear = "" if rows or problems else "Those teachers already have those hours, so there is nothing to change."
    state["pending_change"] = {"request": f"{names[0]}: {'+' if more else '='}{hours} {column.replace('_', ' ')}", "rows": rows, "sheets": sheets,
                               "problems": problems, "unclear": unclear} if sheets else None
    return {"ok": bool(sheets), "changes": len(rows), "teachers": len(teachers), "problems": problems, "unclear": unclear}


def plan_change(state, request):
    """Ask the AI to turn the request into changes; keep the checked ones in state["pending_change"] for Save.
    Returns {"ok", "rows", "problems", "unclear"} (ok is False when nothing can be changed)."""
    from timetable_builder.agent import models
    data = data_of(state)
    times = (state.get("step") or 1) <= 3  # once classes are placed, the periods under them may not move
    extra = ("- time_grid: year, period (\"P1\"), start, end (times such as 08:30): the period times; change only year "
             f"{(state.get('scope') or {}).get('year')}\n") if times else ""
    try:
        text = models.understand(_CHANGE.format(request=request, data=_names(data, times), times=extra))
        reply = json.loads(re.sub(r"^```(?:json)?|```$", "", str(text).strip()).strip())
    except Exception:  # no AI, or not the JSON asked for
        return {"ok": False, "rows": [], "problems": [], "unclear": "I could not read that change. Please say it again more simply."}
    rows, sheets, problems = read_changes(data, reply if isinstance(reply, dict) else {}, {**SHEETS, **({"time_grid": TIMES} if times else {})})
    if "time_grid" in sheets and (wrong := _times_wrong(sheets["time_grid"], (state.get("scope") or {}).get("year"))):
        problems.append(f"the period times were not changed: {wrong}")
        del sheets["time_grid"]
        rows = [r for r in rows if r["sheet"] != "time_grid"]
    unclear = str((reply or {}).get("unclear") or "").strip() if isinstance(reply, dict) else ""
    if not rows and not problems and not unclear:
        unclear = "The data is already like that, so there is nothing to change."
    state["pending_change"] = {"request": request, "rows": rows, "sheets": sheets, "problems": problems, "unclear": unclear} if sheets else None
    return {"ok": bool(sheets), "rows": rows, "problems": problems, "unclear": unclear}


def save_change(state):
    """Save the pending change (Save in the panel). Returns the line to say, or None when there is nothing to save."""
    pending = state.get("pending_change")
    if not pending:
        return None
    state["inputs"] = combine_inputs.replace_kinds(state["inputs"], pending["sheets"], "chat")
    state["pending_change"] = None
    if {"rooms", "labs"} & set(pending["sheets"]):
        state["rooms_ok"] = False  # changed rooms are checked again in step 5
    save_all(state)
    count = len(pending["rows"])
    return f"✅ Saved {count} change{'s' if count != 1 else ''}."


# --- questions ---------------------------------------------------------------------------------------------------------------

def _found(question, names):
    """The names (longest first) written in the question, as whole words."""
    text = f" {str(question).casefold()} "
    out = []
    for name in sorted({str(n) for n in names if str(n).strip()}, key=len, reverse=True):
        if re.search(rf"(?<![a-z0-9]){re.escape(name.casefold())}(?![a-z0-9])", text) and not any(name.casefold() in o.casefold() for o in out):
            out.append(name)
    return out


def look_up(state, question):
    """The facts the question needs, found by the program: {"sections", "rooms", "labs", "teachers", "subjects", "summary"}."""
    from timetable_builder.agent.steps.common import chosen_sections
    from timetable_builder.agent.steps.step5 import lab_room_lines, placed_rooms
    from timetable_builder.engine.reports.grid_view import grid_text, section_grid
    data = data_of(state)
    timetable, problems = placed_rooms(state) if state.get("flow_timetable") or state.get("teacher_timetable") else ({}, [])
    sections = [r["section"] for r in chosen_sections(state)] if state.get("scope") else []
    classes = [(s, c) for s, m in timetable.items() for c in m["classes"]]
    teacher_of = {(s, t["subjectId"]): t["facultyId"] for s, m in timetable.items() for t in m.get("teaching") or []}
    faculty = {str(f.get("faculty_id")): f for f in data.get("faculty") or []}
    out = {}

    def when(c):
        return f"{c['day']} P{c['periods'][0]}" + (f"–P{c['periods'][-1]}" if len(c["periods"]) > 1 else "")

    for code in _found(question, sections)[:6]:
        out.setdefault("sections", {})[code] = {
            "week": grid_text(section_grid(data, timetable, code)) if code in timetable else "not placed yet",
            "own classroom": (state.get("homes") or {}).get(code),
            "lab room problems": lab_room_lines([p for p in problems if p["section"] == code])}
    for name in _found(question, [r.get("room") for r in data.get("rooms") or []])[:6]:
        room = next(r for r in data.get("rooms") or [] if str(r.get("room")) == name)
        out.setdefault("rooms", {})[name] = {
            "type": room.get("type"), "seats": room.get("seats"), "department": room.get("department"),
            "labs listed for it": [f"{l.get('programme') or 'all'} {l.get('lab_name')}" for l in data.get("labs") or [] if name in map(str, l.get("rooms") or [])],
            "used": [f"{when(c)} {s} {c['subjectId']}" + (f" ({r.get('batch')})" if r.get("batch") else "")
                     for s, c in classes for r in c.get("rooms") or [] if str(r.get("roomId")) == name]}
    labels = {c["subjectId"] for _, c in classes} | {str(s.get("name") or "") for s in data.get("subjects") or []}
    for name in _found(question, labels)[:4]:
        mine = [(s, c) for s, c in classes if c["subjectId"].casefold() == name.casefold() or str(c.get("name") or "").casefold() == name.casefold()]
        rows = [s for s in data.get("subjects") or [] if name.casefold() in (str(s.get("name") or "").casefold(), str(s.get("short_name") or "").casefold())]
        out.setdefault("subjects", {})[name] = {
            "rows": [{k: s.get(k) for k in ("programme", "subject_code", "name", "type", "periods_per_week")} for s in rows],
            "classes placed": len(mine), "sections": sorted({s for s, _ in mine}),
            "short of a lab room": lab_room_lines([p for p in problems if p["subject"].casefold() == name.casefold()])}
    for fid in _found(question, list(faculty) + [f.get("name") for f in faculty.values()])[:4]:
        f = faculty.get(fid) or next(f for f in faculty.values() if str(f.get("name")) == fid)
        theirs = [f"{when(c)} {s} {c['subjectId']}" for s, c in classes if teacher_of.get((s, c["subjectId"])) == f.get("faculty_id")]
        out.setdefault("teachers", {})[str(f.get("faculty_id"))] = {
            **{k: f.get(k) for k in ("name", "department", "theory_subjects", "lab_subjects", "theory_hours", "lab_hours")},
            "classes": theirs or "no classes given yet (step 6)"}
    out["summary"] = {
        "step": state.get("step"), "sections": len(sections), "rooms": len(data.get("rooms") or []),
        "lab rooms approved": bool(state.get("rooms_ok")), "teachers given": bool(state.get("teacher_timetable")),
        "lab room problems": lab_room_lines(problems)[:12]}
    if len(out) == 1:
        out["names you can ask about"] = {"sections": sections[:50], "rooms": [r.get("room") for r in data.get("rooms") or []][:120]}
    return out


# --- a pasted table or a file, as changes to the data there is -------------------------------------------------------------------

_BRANCHES = {"cse", "ece", "eee", "aiml", "aids", "das", "ise", "mech", "civil"}  # a room of one of these is that branch's own; any other department shares
_SKIP = {"source", "also_in", "faculty_id", "taken_as_zero"}


def _plain(value):
    return " ".join(re.findall(r"[a-z0-9]+", re.sub(r"\b(mr|mrs|ms|miss|dr|prof)\b\.?", " ", str(value or "").casefold())))


def _is_lab(row):
    return "lab" in str(row.get("type") or "").lower()


def _same_thing(kind, old, new):
    """Whether an incoming row is about the same thing as a row there is."""
    if kind == "rooms":
        return re.sub(r"[\s-]", "", str(old.get("room"))).casefold() == re.sub(r"[\s-]", "", str(new.get("room"))).casefold()
    if kind == "sections":
        return str(old.get("section")).casefold() == str(new.get("section")).casefold()
    if kind == "time_grid":
        return (str(old.get("year")), str(old.get("period")).casefold()) == (str(new.get("year")), str(new.get("period")).casefold())
    if kind == "faculty":
        return bool(_plain(new.get("name"))) and _plain(old.get("name")) == _plain(new.get("name"))
    names = ("subject_code", "name", "short_name") if kind == "subjects" else ("lab_name", "short_name")
    if str(old.get("programme") or "").casefold() != str(new.get("programme") or "").casefold() or (kind == "subjects" and _is_lab(old) != _is_lab(new)):
        return False
    if kind == "subjects" and old.get("subject_code") and new.get("subject_code") and _plain(old["subject_code"]) == _plain(new["subject_code"]):
        return True
    words = lambda r: {re.sub(r" lab$", "", _plain(r.get(n))) for n in names[1 if kind == "subjects" else 0:] if r.get(n)}  # noqa: E731
    return bool(words(old) & words(new))


def _labs_for(data, labs, branches):
    """The labs of a file that are about these branches, one row per lab: its name in short ("PSCL LAB") is written as the lab
    subject with that code, and the same lab on several lines has all their rooms. Returns (rows, {what was left out})."""
    codes = {}
    for s in data.get("subjects") or []:
        if _is_lab(s):
            codes.setdefault(str(s.get("programme") or "").casefold(), {}).update({_plain(s.get(k)): s["name"] for k in ("subject_code", "short_name") if s.get(k) and s.get("name")})
    mine = {b.casefold(): b for b in branches}
    cycles = {str(r.get("cycle") or "").casefold() for r in data.get("sections") or [] if str(r.get("programme") or "").casefold() in mine} - {""}
    kept, left = {}, set()
    for lab in labs:
        branch, cycle = str(lab.get("programme") or "").strip(), str(lab.get("cycle") or "")
        if branch and branch.casefold() not in mine:
            left.add(branch)
            continue
        if not branch and cycle and cycles and cycle.casefold() not in cycles:
            left.add(f"the {cycle} cycle")
            continue
        branch = mine.get(branch.casefold()) or (branches[0] if len(branches) == 1 else "")
        short = [_plain(lab.get("short_name")), re.sub(r" lab$", "", _plain(lab.get("lab_name")))]
        name = next((codes[branch.casefold()][c] for c in short if c and c in codes.get(branch.casefold(), {})), None)
        row = {k: v for k, v in lab.items() if k != "cycle"}
        if branch:
            row["programme"] = branch
        if name:
            row["lab_name"], row["short_name"] = name, name
        there = kept.setdefault((branch, _plain(row.get("lab_name") or row.get("short_name"))), row)
        if there is not row:
            there["rooms"] = list(dict.fromkeys([*(there.get("rooms") or []), *(row.get("rooms") or [])]))
    return list(kept.values()), left


def plan_rows(state, part, source):
    """`part` ({kind: rows}, read from a file or a pasted table) as changes to the data there is: a row about the same thing is
    updated with what the new one gives, any other row is added, and nothing is removed. Kept in state["pending_change"] for
    Save changes, as plan_change does. Sections and times are taken only in steps 1 to 3, of the chosen year and branches."""
    data, scope, early = data_of(state), state.get("scope") or {}, (state.get("step") or 1) <= 3
    branches = [str(b) for b in scope.get("branches") or []]
    shown, sheets, problems, same, added, renamed, matched = [], {}, [], [], [], [], 0
    others = _BRANCHES | {_plain(r.get("programme")) for k in ("subjects", "sections", "labs") for r in part.get(k) or []}
    others -= {_plain(b) for b in branches} | {""}
    for kind, incoming in part.items():
        if not incoming or (kind not in SHEETS and kind != "time_grid"):
            continue
        if kind in ("sections", "time_grid") and not early:
            problems.append(f"the {'sections' if kind == 'sections' else 'period times'} in it were not used: they can change only in steps 1 to 3")
            continue
        rows, touched, left = [dict(r) for r in data.get(kind) or []], {}, set()
        if kind == "labs" and branches:
            incoming, left = _labs_for(data, incoming, branches)
        for new in incoming:
            new = {k: v for k, v in new.items() if k not in _SKIP and k not in (new.get("taken_as_zero") or []) and v not in (None, "", [])}
            if kind in ("subjects", "sections", "labs") and not new.get("programme") and len(branches) == 1:
                new["programme"] = branches[0]
            if kind in ("subjects", "sections") and str(new.get("programme") or "").casefold() not in {b.casefold() for b in branches}:
                left.add(str(new.get("programme") or "no branch"))
                continue
            if kind == "rooms" and branches and new.get("department") and _plain(new["department"]) in others:
                left.add(str(new["department"]))
                continue
            if kind in ("sections", "time_grid") and str(new.get("year") or scope.get("year")) != str(scope.get("year")):
                left.add(f"year {new.get('year')}")
                continue
            if kind in ("sections", "time_grid"):
                new["year"] = scope.get("year")
            if kind in ("subjects", "sections"):
                new.setdefault("semester", scope.get("semester"))
            found = [r for r in rows if _same_thing(kind, r, new)]
            if kind in ("subjects", "labs"):
                key = "name" if kind == "subjects" else "lab_name"
                alike = [r for r in rows if same_name(r.get(key), new.get(key)) and str(r.get("programme") or "").casefold() == str(
                    new.get("programme") or "").casefold() and (kind == "labs" or _is_lab(r) == _is_lab(new))]
                if not found and len(alike) == 1:
                    found = alike
                if found and any(r is found[0] for r in alike):  # the same name, written another way: the one there is stays
                    if _plain(found[0].get(key)) != _plain(new.get(key)):
                        same.append(f"{new[key]} = {found[0].get(key)}")
                    new.pop(key, None)
                if found and kind == "subjects":
                    new.pop("cycle", None)  # which sections take it is already known
            if kind == "faculty" and len(found) > 1:
                found = [r for r in found if _plain(r.get("department")) == _plain(new.get("department"))]
            if not found:
                if not new.get(NEEDS[kind][0]) and kind != "subjects":
                    problems.append(f"a {kind.replace('_', ' ')} row has no {NEEDS[kind][0].replace('_', ' ')}")
                    continue
                row = {**new, "source": {"file": source, "sheet": None, "row": None}}
                rows.append(row)
                touched[id(row)] = set(new)
                if kind == "subjects":
                    added.append(row)
                shown.append({"sheet": kind, "row": _label(kind, row), "column": "new row", "now": "", "new": "added"})
                continue
            row, matched = found[0], matched + 1
            seen = touched.setdefault(id(row), set())
            for column, value in new.items():
                before = row.get(column)
                if column in seen and isinstance(before, list) and isinstance(value, list):  # the same thing on several lines of one file
                    value = before + [v for v in value if v not in before]
                elif column in seen and column == "used_for" and str(value) not in str(before):
                    value = f"{before}, {value}"
                seen.add(column)
                if isinstance(before, list) and isinstance(value, list) and set(map(str, before)) == set(map(str, value)):
                    continue  # the same names in another order
                if _show(before).casefold() == _show(value).casefold() or (column == "type" and kind != "labs" and _is_lab(row) == _is_lab(new)):
                    continue
                if row.get("taken_as_zero"):
                    row["taken_as_zero"] = [k for k in row["taken_as_zero"] if k != column]
                row[column] = value
                if (kind, column) == ("subjects", "name") and before:
                    renamed.append((str(row.get("programme")), str(before), str(value)))
                if column in ("theory_hours", "lab_hours"):
                    row.pop("hours_from_week", None)
                shown.append({"sheet": kind, "row": _label(kind, row), "column": column.replace("_", " "), "now": _show(before), "new": _show(value)})
        if left:
            problems.append(f"{kind.replace('_', ' ')} of {', '.join(sorted(left))} were not used: this timetable is for {', '.join(branches)}, year {scope.get('year')}")
        if any(r["sheet"] == kind for r in shown):
            sheets[kind] = rows
    if "time_grid" in sheets and (wrong := _times_wrong(sheets["time_grid"], scope.get("year"))):
        problems.append(f"the period times were not used: {wrong}")
        del sheets["time_grid"]
        shown = [r for r in shown if r["sheet"] != "time_grid"]
    if "subjects" in sheets and (added or renamed):  # the first-year cycles: each section keeps to its own subjects
        before = sheets.get("sections") or data.get("sections") or []
        after = carry_skips(before, sheets["subjects"], renamed, added)
        if after != before:
            sheets["sections"] = after
    state["pending_change"] = {"request": source, "source": source, "rows": shown, "sheets": sheets, "problems": problems, "unclear": "",
                               "same": list(dict.fromkeys(same))} if sheets else None
    return {"ok": bool(sheets), "rows": shown, "problems": problems, "unclear": "", "matched": matched}


def _times_wrong(rows, year):
    """Why these period times cannot be used, or ""."""
    mine = sorted((r for r in rows if str(r.get("year")) == str(year)), key=lambda r: str(r.get("start")))
    for r in mine:
        if not re.fullmatch(r"\d{2}:\d{2}", str(r.get("start"))) or not re.fullmatch(r"\d{2}:\d{2}", str(r.get("end"))):
            return f"{r.get('period')} needs a start and an end such as 08:30"
        if str(r["end"]) <= str(r["start"]):
            return f"{r.get('period')} ends before it starts"
    for a, b in zip(mine, mine[1:]):
        if str(b["start"]) < str(a["end"]):
            return f"{a.get('period')} and {b.get('period')} overlap"
    return ""
