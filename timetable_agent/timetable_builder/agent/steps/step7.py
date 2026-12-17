"""Step 7: the final timetable, saved to the database as a draft and published (storage.versions); and step 1's check of
the database for a version that already has the chosen branches (it is then opened here, filled in).

Only one draft per term: Save draft writes the scope's branches into it (making it from the published version when the
term has none). Publish saves first, then shows what will change against the live version; Confirm publish makes it live.
"""
import json
import re

from timetable_builder.agent.panel import reply, show
from timetable_builder.agent.state import data_of, save_all
from timetable_builder.agent.steps.common import chosen_sections, flow_scope, section_weeks, sections_text
from timetable_builder.agent.steps.people import NOT_CHECKED, new_ids, others, reachable, saved
from timetable_builder.engine.data import combine_inputs
from timetable_builder.storage import term_use
from timetable_builder.ui import screens

SHARED = ("rooms", "labs", "faculty", "time_grid")


def _docs():
    from timetable_builder.storage import docs
    return docs.open_docs()


def step7_reply(state, name, context):
    from timetable_builder.agent.steps.guard import earlier_steps_missing
    back = earlier_steps_missing(state)
    if back is not None:
        return back
    if name == "step7_export":
        from timetable_builder.agent.steps.export import step7_export
        return step7_export(state)
    if name == "step7_edit":
        return _edit(state, str(context.get("what") or ""))
    if name == "step7_undo":
        return step7_screen(state, undo(state) or "There is no change to undo.")
    if name == "step7_over":  # they agreed to replace this timetable in the draft
        state["start"] = {**(state.get("start") or {}), "over": (state.get("start") or {}).get("asked")}
        name = (state["start"].get("then") or "step7_save")
    if name in ("step7_save", "step7_publish"):
        number = _in_draft(state)
        if number:
            return _ask_over(state, number, name)
    if name == "step7_save":
        return step7_screen(state, _save(state))
    if name == "step7_publish":
        said = _save(state)
        if said.startswith("❌") or not (state.get("version") or {}).get("number"):
            return step7_screen(state, said)
        return _confirm(state)
    if name == "step7_confirm":
        return _publish(state)
    return step7_screen(state)


def _in_draft(state):
    """The draft's number when a NEW timetable is about to be saved over the same one in the term's draft, and they have not
    agreed to that yet; else None."""
    from timetable_builder.storage import versions
    start = state.get("start") or {}
    if not start or (state.get("version") or {}).get("number"):  # opened to change, or this chat already saved it
        return None
    try:
        found = versions.find(_docs(), flow_scope(state))
    except Exception:
        return None  # saving says what is wrong
    return found["draft"] if found["draft"] and found["branches"] and found["draft"] != start.get("over") and _changed_in_draft(found, state) else None


def _changed_in_draft(found, state):
    """Whether the draft holds its own work on the scope's branches, not just the published copy it started from."""
    from timetable_builder.storage import versions
    if not found["published"]:
        return True
    docs, scope = _docs(), flow_scope(state)
    mine = lambda n: {c: d for c, d in docs.list(f"terms/{found['term']}/versions/{n}/sections") if versions._mine(d, scope)}  # noqa: E731
    return mine(found["draft"]) != mine(found["published"])


def _ask_over(state, number, name):
    state["start"] = {**state["start"], "asked": number, "then": name}
    scope = flow_scope(state)
    return reply(f"⚠️ Draft v{number} already has {_name(scope)}. Saving this new one replaces it there. Is that right?",
                 show(state, lambda sid: screens.over_panel(sid, _name(scope), number, "step7_over")))


def saved_note(state):
    """For a new timetable: remember the term's versions, and say when the same branch, year and semester is already saved."""
    from timetable_builder.storage import versions
    scope = flow_scope(state)
    try:
        found = versions.find(_docs(), scope)
    except Exception:
        state["version"] = None
        return ""
    state["version"] = {"term": found["term"], "number": None, "status": None, "based_on": found["published"]}
    if not found["branches"]:
        return ""
    if found["draft"] and _changed_in_draft(found, state):
        return f"⚠️ Draft v{found['draft']} already has {', '.join(found['branches'])} for this year and semester. I will ask before saving over it."
    return (f"This is for the same year and semester as published v{found['published']}, so it replaces {', '.join(found['branches'])} there once "
            "you publish it. Until then the live timetable stays as it is.")


def _final(state):
    """(weeks with rooms and teachers, [lab room problem])."""
    from timetable_builder.agent.steps.step5 import placed_rooms
    return placed_rooms(state)


def _edit(state, what):
    """The Edit menu: the screen of what they picked, with the way back on it. Nothing changes until they save there."""
    from timetable_builder.agent.steps.router import step_reply
    action = {"subjects": "step4_change", "rooms": "step5_change", "teachers": "step6_start"}.get(what)
    return step_reply(state, action, {}) if action else step7_screen(state)


def _clash_line(state, problem):
    """"Dr. A is in 1CSE01 and 1CSE02 at the same time (Mon P3)"."""
    data = data_of(state)
    year = str((state.get("scope") or {}).get("year") or "")
    starts = sorted(str(r["start"]) for r in data.get("time_grid") or [] if str(r.get("year") or "") == year)
    at = f"{problem['day']} " + (f"P{starts.index(problem['start']) + 1}" if problem["start"] in starts else problem["start"])
    where = sections_text(problem["sections"])
    if problem["kind"] == "section_clash":
        return f"{where} has two classes at the same time ({at})"
    if problem["kind"] == "room_clash":
        return f"Room {problem['who']} is used by {where} at the same time ({at})" if len(problem["sections"]) > 1 else \
               f"Room {problem['who']} is used twice by {where} at the same time ({at})"
    name = next((str(f.get("name") or "").strip() for f in data.get("faculty") or [] if str(f.get("faculty_id")) == problem["who"]), "")
    return f"{name or problem['who']} is in {where} at the same time ({at})" if len(problem["sections"]) > 1 else \
           f"{name or problem['who']} has two classes in {where} at the same time ({at})"


def clashes_of(state, timetable):
    """Every clash of these weeks, with each other and with the term's other saved branches and years."""
    from timetable_builder.engine.scheduling.checker import check, types_and_limits
    types, limits = types_and_limits(data_of(state))
    away = others(state) or {"weeks": {}, "types": {}}
    rest = {code: week for code, week in away["weeks"].items() if code not in timetable}
    return [p for p in check({**timetable, **rest}, {**types, **away["types"]}, limits) if p["kind"].endswith("_clash") and set(p["sections"]) & set(timetable)]


def room_clash_lines(state, timetable):
    """Step 5: the rooms another saved timetable has at the same time, because no listed room is free then."""
    lines = [_clash_line(state, p) for p in clashes_of(state, timetable) if p["kind"] == "room_clash"] if others(state) else []
    more = f" There are {len(lines) - 6} more." if len(lines) > 6 else ""
    return [f"⚠️ {'. '.join(lines[:6])}. No other listed room is free then: add a room, or move the class in step 7.{more}"] if lines else []


def _same_clash(a, b):
    """The same clash, or one that only lost a section."""
    return all(a[k] == b[k] for k in ("kind", "who", "day", "start")) and set(a["sections"]) <= set(b["sections"])


def live_clashes(state):
    """The clashes between this timetable's branches and the others that are in the published version already: said, but they do
    not stop publishing a change that did not make them."""
    book = saved(state, published=True)
    if not book:
        return []
    scope = flow_scope(state)
    key = (str(scope.get("year")), str(scope.get("semester")), tuple(sorted(map(str, scope["branches"]))))
    if key not in book.setdefault("_live", {}):
        from timetable_builder.engine.scheduling.checker import check
        from timetable_builder.storage.versions import _mine
        groups = {fid for fid, p in book["people"].items() if p["group"]}
        ours = {code for code, s in book["sections"].items() if _mine(s, scope)}
        types = {c["subjectId"]: c["type"] for s in book["sections"].values() for c in s["classes"]}
        book["_live"][key] = [p for p in check(book["sections"], types, groups=groups) if p["kind"] in ("teacher_clash", "room_clash")
                              and set(p["sections"]) & ours and set(p["sections"]) - ours]
    return book["_live"][key]


def problems_of(state, timetable, lab_problems):
    """(blocking lines, warning lines): clashes block publishing, with the other saved branches and years too; rooms and teachers
    missing are warnings."""
    from timetable_builder.agent.steps.step5 import lab_room_lines
    live = live_clashes(state)
    blocking, known = [], []
    for p in clashes_of(state, timetable):
        (known if any(_same_clash(p, q) for q in live) else blocking).append(_clash_line(state, p))
    warnings = [f"⚠️ {line}. The published timetable already has this clash." for line in known] + lab_room_lines(lab_problems)
    if not reachable(state):
        warnings.append(NOT_CHECKED)
    if state.get("teacher_timetable"):
        missing = sorted({(s, c["subjectId"]) for s, m in timetable.items() for c in m["classes"]
                          if c.get("type") != "activity" and not any(t["subjectId"] == c["subjectId"] for t in m.get("teaching") or [])})
        if missing:
            groups = {}
            for s, subject in missing:
                groups.setdefault(subject, []).append(s)
            warnings += [f"⚠️ {subject} has no teacher in {sections_text(names)}." for subject, names in sorted(groups.items())]
    else:
        warnings.append("⚠️ Teachers are not given yet (step 6).")
    return blocking, warnings


def _print(state):
    """The timetable as one text, to see whether anything changed since it was opened or saved."""
    parts = snapshot(state)
    for part in parts.values():
        for key in ("lab_aliases", "rooms_ok", "class_changes"):
            part.pop(key, None)
        part["inputs"] = {kind: [{k: v for k, v in row.items() if k not in ("source", "linked")} for row in rows] for kind, rows in part["inputs"].items()}
    import hashlib
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def not_saved(state):
    """True when this chat holds a timetable with something that is not in the database."""
    return bool(state.get("flow_timetable")) and (state.get("version") or {}).get("saved_as") != _print(state)


def _name(scope):
    return f"{', '.join(scope['branches'])}, Year {scope['year']}, Semester {scope['semester']}"


def _count(n, one, many):
    return f"{n} {one if n == 1 else many}"


def step7_screen(state, said=""):
    """The timetable: its weeks with rooms and teachers, a few pills, and Save draft / Publish once there is something to
    save or publish. What needs checking is listed under the weeks."""
    state["step"] = 7
    scope = flow_scope(state)
    timetable, lab_problems = _final(state)
    blocking, warnings = problems_of(state, timetable, lab_problems)
    version = state.get("version") or {}
    changed = not_saved(state)
    number = version.get("number") or version.get("from")
    weeks = section_weeks(state, timetable)
    clashes = _count(len(blocking), "clash", "clashes")
    pills = [("Not saved", "warn") if changed else (f"Draft v{number}", "warn") if version.get("status") == "draft" else (f"Published v{number}", "good"),
             (clashes, "bad") if blocking else ("No clashes", "good")] + ([(f"{len(warnings)} to check", "warn")] if warnings else []) \
        + [(_count(len(weeks), "section", "sections"), "plain")]
    checks = [("Clash", line) for line in blocking] + [
        ("Check", w.removeprefix("⚠️").strip().replace("with Change rooms", "with Edit, Rooms")) for w in warnings]
    text = said or "**The timetable is beside the chat.**"
    if blocking:
        text += f" It has {clashes}, listed under the week. They must be fixed before publishing."
    text += (" Press **Save draft** to keep your changes." if changed else "") + \
        " To change something, press **Edit** or tell me, e.g. \"move Maths to Wednesday P3 in " + (weeks[0]["section"] if weeks else "1CSE01") + "\"."
    return reply(text, show(state, lambda sid: screens.final_panel(
        sid, weeks, "Timetable" if version.get("opened") else "Step 7 · Final timetable", _name(scope), pills, checks, changed=changed,
        can_publish=changed or version.get("status") == "draft", can_undo=bool(state.get("edits")),
        current=None if version.get("opened") else 7, active=state.get("open_tab") or "")))


# --- changing one class of a finished timetable ------------------------------------------------------------------------

def _fit_rooms(state, code, before, after, others, away=()):
    """Rooms for the classes of `code` that are at a new time in `after`: a theory class stays in its room when it is free then,
    else another room this section uses; a lab keeps its rooms when they are free, else lab_room_placer gives it some."""
    home = (state.get("homes") or {}).get(code)
    busy = {(r["roomId"], c["day"], p) for other, week in others.items() if other != code
            for c in week["classes"] if c.get("type") != "activity" for r in c.get("rooms") or [] for p in c["periods"]} | set(away)
    slot = lambda c: (c["subjectId"], c.get("batch") or "", c["day"], tuple(c["periods"]))  # noqa: E731
    was = {slot(c) for c in before}
    mine = [r["roomId"] for c in others[code]["classes"] if c.get("type") not in ("lab", "activity") for r in c.get("rooms") or []]
    for c in after:
        if slot(c) in was or c.get("type") == "activity":
            continue
        free = lambda room, c=c: all((room, c["day"], p) not in busy for p in c["periods"])  # noqa: E731
        if c.get("type") == "lab":
            old = c.get("rooms") or next((b["rooms"] for b in before if b["subjectId"] == c["subjectId"] and b.get("rooms")), [])
            c["rooms"] = [dict(r) for r in old] if old and all(free(r["roomId"]) for r in old) else []
            continue
        wanted = [r["roomId"] for r in c.get("rooms") or []] + [home] + sorted(set(mine), key=lambda r: -mine.count(r))
        room = next((r for r in wanted if r and free(r)), None)
        c["rooms"], c["own_rooms"] = ([{"roomId": room}], True) if room and room != home else ([], False)


def _issues(state):
    """(clashes, lab room problems) of the whole timetable as it stands: {key: problem}, {key: problem}."""
    placed, short = _final(state)
    return placed, clashes_of(state, placed), {(p["code"], p["section"], p["subject"], p["day"], tuple(p["periods"])): p for p in short}


def _new_lines(state, before, after):
    """What is wrong in `after` that was not in `before`, in words. A clash that only lost a section is not a new one."""
    from timetable_builder.agent.steps.step5 import lab_room_lines
    _, old, old_short = before
    _, now, short = after
    return [_clash_line(state, p) for p in now if not any(_same_clash(p, q) for q in old)] + _long_days(state, before[0], after[0]) + \
        lab_room_lines([p for key, p in short.items() if key not in old_short])


def _long_days(state, before, after):
    """Teachers who, with their classes in the other saved timetables, now teach more periods or labs on a day than they may."""
    from timetable_builder.engine.scheduling.rules import faculty_problems
    away = others(state)
    if not away:
        return []
    names = {str(f.get("faculty_id")): str(f.get("name") or "").strip() for f in data_of(state).get("faculty") or []}
    lines = lambda weeks: {w for key, w in faculty_problems(weeks) if key in ("day", "labs")}  # noqa: E731
    rest = {code: w for code, w in away["weeks"].items() if code not in after}
    new = lines({**rest, **after}) - lines({**rest, **before}) - lines(after)  # its own weeks' days are said by class_mover
    return [re.sub(r"^\S+", lambda m: names.get(m[0]) or m[0], line) + ", counting the other saved timetables" for line in sorted(new)]


class Mover:
    """One section's classes tried at other times in a finished timetable, every other section, teacher and room left as it is.
    Nothing is changed until `keep`."""

    def __init__(self, state, row):
        from timetable_builder.agent.steps.step5 import lab_rooms_of
        from timetable_builder.engine.scheduling.lab_room_placer import LabRooms
        self.state, self.row, self.code = state, row, row["section"]
        self.given = "teacher_timetable" if state.get("teacher_timetable") else "flow_timetable"
        self.weeks = json.loads(json.dumps(state[self.given]))
        self.data, self.scope, self.before = data_of(state), flow_scope(state), _issues(state)
        self.teachers = {}
        for t in (self.weeks.get(self.code) or {}).get("teaching") or []:
            self.teachers.setdefault(t["subjectId"], set()).add(t["facultyId"])
        self.busy = {(t["facultyId"], c["day"], p) for other, week in self.weeks.items() if other != self.code for t in week.get("teaching") or []
                     for c in week["classes"] if c["subjectId"] == t["subjectId"] for p in c["periods"]}
        self.away = others(state) or {"teachers": set(), "rooms": set()}
        self.busy |= self.away["teachers"]
        self.rooms = LabRooms(self.data, lab_rooms_of(state) if state.get("rooms_ok") else {}, self.away["rooms"])
        for other, week in self.before[0].items():
            if other != self.code:
                self.rooms.busy.update({(r["roomId"], c["day"], p): other for c in week["classes"] if c.get("type") != "activity"
                                        for r in c.get("rooms") or [] for p in c["periods"]})

    def taken(self, c):
        """How badly this class fits there: its periods with a busy teacher, and its batches with no free lab room."""
        return sum((t, c["day"], p) in self.busy for t in self.teachers.get(c["subjectId"], ()) for p in c["periods"]) + (
            self.rooms.shortfall(self.row, c["subjectId"], c["day"], c["periods"]) if c.get("type") == "lab" else 0)

    def quick(self, subject, day, period, mode="move", from_day=""):
        """class_mover.put_class on these weeks: the section's rules and the teachers, without the rooms."""
        from timetable_builder.engine.scheduling.class_mover import put_class
        done = put_class(self.data, self.row, self.weeks, subject, day, period, mode, from_day, self.scope, self.taken)
        return {**done, "broken": [self.named(b) for b in done["broken"]]} if done["ok"] else done

    def named(self, line):
        """Teachers by name, not by ID ("F021 teaches 7 periods on Tue")."""
        names = {str(f.get("faculty_id")): str(f.get("name") or "").strip() for f in self.data.get("faculty") or []}
        return re.sub(r"^\S+(?= (teaches|has) )", lambda m: names.get(m[0]) or m[0], line)

    def full(self, subject, day, period, mode="move", from_day=""):
        """The same with rooms given and every clash and missing room of the whole timetable in `broken`."""
        done = self.quick(subject, day, period, mode, from_day)
        if not done["ok"]:
            return done
        week = done["timetable"][self.code]
        _fit_rooms(self.state, self.code, self.weeks[self.code]["classes"], week["classes"], self.before[0], self.away["rooms"])
        trial = {**self.state.to_dict(), self.given: {**self.state[self.given], self.code: week}}
        said = [b for b in done["broken"] if not re.search(r" teaches \S+ and \S+ on \w+ P\d", b)]  # the same clash is in the lines below, with names
        return {**done, "broken": said + _new_lines(self.state, self.before, _issues(trial))}

    def find(self, subject, day="", mode="move", from_day="", most=1):
        """Times with no clash: (times [((day, "P6", from day), result)], {slot: why not}, error). See class_mover.open_slots."""
        from timetable_builder.engine.scheduling.class_mover import best_slots, open_slots
        slots, error = open_slots(self.data, self.row, self.weeks, subject, day, mode, from_day, self.scope, self.is_wrong(subject, day))
        go = lambda how: lambda s: how(subject, s[0], s[1], mode, s[2])  # noqa: E731
        found, why = best_slots(slots, go(self.quick), go(self.full), most)
        return found, why, error

    def is_wrong(self, subject, day):
        """Whether this subject's class on `day` is in a clash, or short of a lab room, as it stands."""
        from timetable_builder.engine.scheduling.class_mover import _day, _is
        _, clashes, short = self.before
        mine = [c for c in (self.weeks.get(self.code) or {}).get("classes", []) if _is(c, subject) and c["day"] == _day(day)]
        return any(c["day"] == p["day"] and c["start"] <= p["start"] < c["end"] and self.code in p["sections"] for c in mine for p in clashes) or \
            any((s, sub, d) == (self.code, c["subjectId"], c["day"]) for c in mine for _, s, sub, d, _ in short)

    def keep(self, done):
        """Make this result (of `full`) the timetable."""
        state, code, given = self.state, self.code, self.given
        week, first = done["timetable"][code], done["moved"][0]
        state["edits"] = ((state.get("edits") or []) + [{"section": code, "what": f"{first[0]} on {first[2]} in {code}", "given": given, "week": self.weeks[code],
                                                         "flow": (state.get("flow_timetable") or {}).get(code)}])[-20:]
        state[given] = {**state[given], code: week}
        if given == "teacher_timetable":
            state["flow_timetable"] = {**(state.get("flow_timetable") or {}), code: {"classes": week["classes"], "teaching": []}}
        state["open_tab"] = code


def move_class(state, row, subject, day, period, mode="move", from_day=""):
    """Move (or add) one class in a finished timetable: class_mover.put_class's result, with every new clash or missing room in
    `broken`, and then up to 3 times that day with none in `free_times`. With no `period` the program picks the time: one that
    breaks nothing, moving the fewest other classes; when there is none nothing changes and `error` says why."""
    mover = Mover(state, row)
    if str(period or "").strip() and str(day or "").strip():
        done = mover.full(subject, day, period, mode, from_day)
        if done["ok"]:
            if done["broken"]:
                done["free_times"] = [f[1]["moved"][0][2] for f in mover.find(subject, day, mode, from_day, most=3)[0]]
            mover.keep(done)
        return done
    found, why, error = mover.find(subject, day, mode, from_day)
    if found:
        mover.keep(found[0][1])
        return found[0][1]
    return {"ok": False, "error": error or none_free(subject, row["section"], day, why),
            "free_times": [f[1]["moved"][0][2] for f in mover.find(subject, "", mode, from_day, most=3)[0]] if why and day else []}


def none_free(subject, code, day, why):
    """Why no time works, one reason per time: "Tue P1: Dr. A is in 1CSE01 and 1CSE07 at the same time (Tue P1)"."""
    reasons = list(dict.fromkeys(f"{d} {p}: {re.split(r'[.] (?=A room is free|No |Add )', re.sub('^⚠️ ', '', reason))[0].rstrip('.')}" for (d, p, _), reason in sorted(why.items(), key=lambda x: x[0][:2])))
    return (f"No time {'on ' + str(day) if day else 'in the week'} works for {subject} in {code} without a problem, so nothing was moved. "
            + "; ".join(reasons[:7]) + ("; …" if len(reasons) > 7 else "") + ".")


def undo(state):
    """Take back the last move_class; the line to say, or None when there is none."""
    edits = list(state.get("edits") or [])
    if not edits:
        return None
    last = edits.pop()
    state["edits"], state["open_tab"] = edits, last["section"]
    state[last["given"]] = {**state[last["given"]], last["section"]: last["week"]}
    if last["flow"] is not None:
        state["flow_timetable"] = {**state["flow_timetable"], last["section"]: last["flow"]}
    return f"↩️ Undone: {last['what']}."


# --- saving ----------------------------------------------------------------------------------------------------------------

def snapshot(state):
    """What the agent saves with a version so it opens again exactly as it is: {document name: JSON-able}."""
    from timetable_builder.storage.versions import _key
    scope, data = flow_scope(state), data_of(state)
    out = {}  # each branch keeps its own rooms, labs, faculty and times: another branch's save never changes them
    for branch in scope["branches"]:
        codes = {r["section"] for r in chosen_sections(state) if str(r.get("programme")).casefold() == str(branch).casefold()}
        out[_key(scope, branch)] = {
            "inputs": {"sections": [r for r in data.get("sections") or [] if r.get("section") in codes],
                       "subjects": [s for s in data.get("subjects") or [] if str(s.get("programme")).casefold() == str(branch).casefold()],
                       **{k: data.get(k) or [] for k in SHARED}},
            "lab_aliases": state.get("lab_aliases") or {}, "rooms_ok": bool(state.get("rooms_ok")),
            "flow": {c: w for c, w in (state.get("flow_timetable") or {}).items() if c in codes},
            "teacher": {c: w for c, w in (state.get("teacher_timetable") or {}).items() if c in codes},
            "homes": {c: r for c, r in (state.get("homes") or {}).items() if c in codes},
            "class_changes": [c for c in state.get("class_changes") or [] if c.get("section") in codes]}
    return out


def _save(state):
    """Save the scope's branches as the term's draft; the line to say."""
    from timetable_builder.storage import versions
    scope = flow_scope(state)
    try:
        book = term_use.read(_docs(), scope)
        if book:  # a teacher another branch has keeps that ID, and nobody gets an ID another branch uses
            new_ids(state, term_use.match(data_of(state).get("faculty") or [], book, scope)[0])
    except Exception as error:
        return f"❌ Could not save to the database ({type(error).__name__}). Nothing was saved."
    timetable, lab_problems = _final(state)
    blocking, warnings = problems_of(state, timetable, lab_problems)
    data = data_of(state)
    try:
        docs = _docs()
        number = versions.save_draft(docs, scope, versions.section_docs(data, scope, timetable), versions.copies(data, scope),
                                     snapshot(state), {"sections": len(timetable), "blockingIssues": len(blocking),
                                                       "openIssues": len(blocking) + len(warnings),
                                                       "classes": sum(len(m["classes"]) for m in timetable.values())},
                                     note=f"{', '.join(scope['branches'])} year {scope['year']} semester {scope['semester']}")
    except Exception as error:  # no database (or no access): nothing saved, and said so
        return f"❌ Could not save to the database ({type(error).__name__}). Nothing was saved."
    term = versions.term_id(scope)
    state["version"] = {**(state.get("version") or {}), "term": term, "number": number, "status": "draft", "saved_as": _print(state)}
    save_all(state)
    return f"💾 Saved as draft v{number} of term {term}."


def _confirm(state):
    """Before publishing: what changes against the live version, branch by branch, and Confirm publish."""
    from timetable_builder.storage import versions
    version = state["version"]
    docs = _docs()
    live = docs.get("meta/published") or {}
    base = f"terms/{version['term']}/versions"
    new = dict(docs.list(f"{base}/{version['number']}/sections"))
    old = dict(docs.list(f"terms/{live['termId']}/versions/{live['versionNo']}/sections")) if live.get("termId") == version["term"] else {}
    rows = {}
    for code in set(new) | set(old):
        branch = str((new.get(code) or old.get(code) or {}).get("programme") or "?")
        what = "added" if code not in old else "removed" if code not in new else "changed" if new[code] != old[code] else "same"
        rows.setdefault(branch, {"added": 0, "changed": 0, "same": 0, "removed": 0})[what] += 1
    table = {"title": f"Draft v{version['number']} against the live version" + (f" v{live['versionNo']}" if old else " (none live in this term)"),
             "columns": [{"header": h, "field": h.lower()} for h in ("Branch", "Added", "Changed", "Same", "Removed")],
             "rows": [{"branch": b, **{k: str(v) for k, v in n.items()}} for b, n in sorted(rows.items())]}
    timetable, lab_problems = _final(state)
    blocking, _ = problems_of(state, timetable, lab_problems)
    scope = flow_scope(state)
    lines = [f"🟥 {len(blocking)} clash{'es' if len(blocking) != 1 else ''} must be fixed first: go back to see them."
             if blocking else f"Everyone will see draft v{version['number']}" + (f" instead of v{live['versionNo']}." if live.get("versionNo") else ".")]
    buttons = [("Back", "step7_start", False)] + ([] if blocking else [("Confirm publish", "step7_confirm", True)])
    text = ("Check what changes beside the chat, then press **Confirm publish**." if not blocking else
            f"{len(blocking)} clash{'es' if len(blocking) != 1 else ''} must be fixed before publishing.")
    return reply(text, show(state, lambda sid: screens.timetable_panel(
        sid, [], "Publish", f"{', '.join(scope['branches'])}, Year {scope['year']}, Semester {scope['semester']} · draft v{version['number']}",
        buttons, current=None if version.get("opened") else 7, lines=lines, table=table)))


def _publish(state):
    from timetable_builder.storage import versions
    version = state.get("version") or {}
    if version.get("status") != "draft" or not version.get("number"):
        return step7_screen(state, "Save it as a draft first.")
    try:
        done = versions.publish(_docs(), flow_scope(state), version["number"])
    except Exception as error:
        return step7_screen(state, f"❌ Could not publish ({type(error).__name__}). Nothing changed.")
    if not done["ok"]:
        return step7_screen(state, f"❌ Not published: {done['error']}.")
    state["version"] = {**version, "status": "published", "saved_as": _print(state)}
    save_all(state)
    return step7_screen(state, f"✅ Published v{version['number']}: it is now the live timetable.")


# --- opening a saved version at step 1 ----------------------------------------------------------------------------------

def open_saved(state, version=None):
    """After step 1's details: the line to say about the database, and whether a saved version was opened (every chosen
    branch found in the term's draft, else its published version; `version`: that number instead, to read a version for export). An opened version fills every step; the coordinator
    lands on step 7. A published one is never changed: saving makes the term's draft."""
    from timetable_builder.storage import versions
    scope = flow_scope(state)
    try:
        docs = _docs()
        found = versions.find(docs, scope)
    except Exception:
        state["version"] = None
        return "(The saved timetables could not be checked, so we start fresh.)", False
    term, number = found["term"], version or found["open"]
    state["version"] = {"term": term, "number": found["draft"], "status": "draft" if found["draft"] else None,
                        "based_on": found["published"]}
    if not number:
        return f"There is no saved timetable for term {term} yet, so we start fresh.", False
    kind = "draft" if number == found["draft"] else "published"
    held = found if number == found["open"] else dict(zip(("branches", "others"), versions.branches_of(docs, scope, number)))
    missing = [b for b in scope["branches"] if b.casefold() not in {x.casefold() for x in held["branches"]}]
    if missing:
        have = ", ".join(sorted(set(held["branches"] + held["others"]))) or "no branches"
        where = f"draft v{number}" if kind == "draft" else f"published v{number}"
        return (f"Term {term} has {where} ({have}). {', '.join(missing)} {'is' if len(missing) == 1 else 'are'} not in it, so we "
                f"build {'it' if len(missing) == 1 else 'them'} now; saving adds {'it' if len(missing) == 1 else 'them'} to "
                f"{'that draft' if kind == 'draft' else 'a new draft'}, and the other branches stay as they are."), False
    loaded = versions.load(docs, scope, number)
    _restore(state, loaded)
    if kind == "published":
        state["version"]["status"] = "published"
    state["version"].update({"opened": True, "from": number, "saved_as": _print(state)})
    return f"📂 Opened {', '.join(scope['branches'])}, year {scope['year']} ({kind} v{number}).", True


def _restore(state, loaded):
    """Put a loaded version into the session: its inputs (for the scope's branches, and the shared rooms, labs, faculty and
    times), its weeks before and after teachers, classrooms and own changes."""
    scope = flow_scope(state)
    data = data_of(state)
    branches = {b.casefold() for b in loaded["branches"]}
    kinds = {"sections": [r for r in data.get("sections") or [] if str(r.get("programme")).casefold() not in branches],
             "subjects": [s for s in data.get("subjects") or [] if str(s.get("programme")).casefold() not in branches]}
    flow, teacher, homes, changes = {}, {}, {}, []

    def who(row):
        """What tells one shared row from another: a room, a teacher, a branch's lab, or a year's period."""
        return (row.get("room"), row.get("faculty_id"), row.get("programme") if row.get("lab_name") else None, row.get("lab_name"),
                row.get("year"), row.get("period"))

    def add(kind, rows):  # rows another of the chosen branches already brought are not added twice
        seen = {who(r) for r in kinds.get(kind) or []}
        kinds[kind] = (kinds.get(kind) or []) + [r for r in rows or [] if who(r) not in seen]
    for saved in loaded["agent"].values():
        for kind in ("sections", "subjects"):
            kinds[kind] += saved["inputs"].get(kind) or []
        for kind in SHARED:
            add(kind, saved["inputs"].get(kind))
        state["lab_aliases"] = {**(state.get("lab_aliases") or {}), **(saved.get("lab_aliases") or {})}
        flow.update(saved.get("flow") or {})
        teacher.update(saved.get("teacher") or {})
        homes.update(saved.get("homes") or {})
        changes += saved.get("class_changes") or []
    imported = loaded.get("imported")
    if imported:
        for kind, rows in imported["inputs"].items():
            if kind in ("sections", "subjects"):
                kinds[kind] += rows
            else:
                add(kind, rows)
        for code, week in imported["timetable"].items():
            teacher[code] = week
            flow[code] = {"classes": week["classes"], "teaching": []}
            rooms = [r["roomId"] for c in week["classes"] if c["type"] != "lab" for r in c["rooms"]]
            if rooms:
                homes[code] = max(set(rooms), key=rooms.count)
    state["inputs"] = combine_inputs.replace_kinds(state["inputs"], {k: v for k, v in kinds.items() if v is not None}, "database")
    state["flow_timetable"], state["teacher_timetable"] = flow, teacher or None
    state["homes"], state["class_changes"], state["rooms_ok"] = homes, changes, True
    state["step6_view"] = "check"
    save_all(state)
