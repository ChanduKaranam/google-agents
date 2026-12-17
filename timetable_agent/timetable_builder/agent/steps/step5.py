"""Step 5: the rooms, and each section's own classroom."""
import re

from timetable_builder.agent.panel import reply, show
from timetable_builder.agent.state import data_of, save_all
from timetable_builder.agent.steps.common import chosen_sections, classrooms_of, room_rows, section_weeks, sections_text
from timetable_builder.agent.steps.guard import earlier_steps_missing
from timetable_builder.agent.steps.start import check_screen, keep, waiting
from timetable_builder.engine.data import combine_inputs
from timetable_builder.ui import screens


def step5_reply(state, name, context):
    """Step 5: the rooms, checked by the coordinator before they are used (the form, then Save and next), then each
    section's own classroom (room_model.home_rooms), handled by the program (no AI)."""
    back = earlier_steps_missing(state)
    if back is not None:
        return back
    state["step"] = 5
    if name == "step5_start":
        return step5_screen(state)
    if name == "step5_change":
        return rooms_check(state, form=True)
    if name == "step5_keep":
        return _rooms_kept(state, "")
    if name == "step5_fix":
        return step5_fix(state, context)
    typed = screens.typed_rooms(context)
    filled = [r for r in typed if r[2] or r[3]]
    if name == "step5_add":  # more empty rows, keeping everything typed
        return reply("Here are more rows for new rooms.", show(state, lambda sid: screens.rooms_form(
            sid, "", filled, _students(state), new_rows=len(typed) - len(filled) + screens.ROOM_NEW)))
    rows, problems, removed = screens.read_rooms(context)
    if problems:
        note = "Please fix: " + "; ".join(problems) + "."
        return reply(note, show(state, lambda sid: screens.rooms_form(sid, note, filled, _students(state))))
    return _rooms_kept(state, save_room_rows(state, rows, removed))


def seats_missing(state):
    """The rooms of this step with no seats given, in the order shown (a lab's own seat limit counts as given; a lab room of
    another department's lab that matches no subject here is not this step's)."""
    plan = room_plan(data_of(state), state["scope"], state.get("lab_aliases"))
    return list(dict.fromkeys(r["room"] for r in plan if r["room"] and r["kind"] != "other" and not r["seats"]))


def _seats_needed(names):
    """The line that stops step 5 until every room has its seats."""
    shown = ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")
    count = f"{len(names)} room{'s' if len(names) != 1 else ''}"
    return (f"⚠️ I cannot go on yet: {count} {'have' if len(names) != 1 else 'has'} no seats given ({shown}). The seats decide which "
            "classroom each section gets and how many batches each lab has. Give the seats of every room, then press **Save and next**. "
            "You can also say it in the chat, for example \"30 seats for all labs\".")


def _rooms_kept(state, said):
    """The rooms are right: use them, placing the labs again where their batches have rooms. Not until every room has seats,
    except for a saved timetable being edited (step 7): it is already built, and its rooms may never have had seats."""
    editing = (state.get("version") or {}).get("opened") and state.get("teacher_timetable")
    missing = [] if editing else seats_missing(state)
    if missing:
        state["rooms_ok"] = False
        return rooms_check(state, ((said + "\n\n") if said else "") + _seats_needed(missing), form=True)
    keep(state, 5)
    state["rooms_ok"] = True
    if editing:  # a saved timetable: only its rooms change
        from timetable_builder.agent.steps.step7 import step7_screen
        return step7_screen(state, said)
    from timetable_builder.agent.steps.step4 import place_weeks
    before, teachers = state.get("flow_timetable"), state.get("teacher_timetable")
    place_weeks(state)  # the labs placed again where their batches have rooms
    if teachers and _times(before) == _times(state["flow_timetable"]):
        state["teacher_timetable"] = teachers  # no class moved: the teachers stay
    elif teachers:
        said += " Some labs moved so every batch has a room, so the teachers need to be given again (step 6)."
    return step5_result(state, said)


def _times(timetable):
    """Each class's subject, batch and time, without rooms: to see whether placing again moved anything."""
    return {s: sorted((c["subjectId"], c.get("batch") or "", c["day"], tuple(c["periods"])) for c in m["classes"])
            for s, m in (timetable or {}).items()}


def _students(state):
    return max((r.get("students") or 0) for r in chosen_sections(state)) or None


def step5_screen(state, said=""):
    """Step 5 as it stands: the rooms to check (until the coordinator has pressed Save and next on them), else the result."""
    state["step"] = 5
    if state.get("rooms_ok") and classrooms_of(state):
        return step5_result(state, said)
    return rooms_check(state, said)


def rooms_check(state, said="", form=False):
    """The rooms form filled with every room known so far (room_plan), to check and approve. Copied rooms are first shown as a
    table with Keep and continue (start.check_screen); `form` opens the boxes (Change)."""
    aliases, found = lab_aliases(state)
    if found:
        said = ((said + " ") if said else "") + "🤖 Matched by AI (please check): " + "; ".join(found) + "."
    rows = [(r["department"], r["lab"], r["room"], r["seats"]) for r in room_plan(data_of(state), state["scope"], aliases)]
    if waiting(state, 5) and not form and any(r[2] for r in rows):
        return check_screen(state, 5, said)
    if rows:
        head = (f"Check the rooms: {sum(1 for r in rows if r[1] != 'Classroom')} lab rows and "
                f"{sum(1 for r in rows if r[1] == 'Classroom')} classrooms. Change anything, then press Save and next.")
        text = "**Step 5:** check the rooms beside the chat, then press **Save and next**."
    else:
        head = None
        text = "**Step 5:** which rooms can these sections use? Upload or paste your rooms file, or type them beside the chat."
    return reply(((said + " ") if said else "") + text, show(state, lambda sid: screens.rooms_form(sid, "", rows, _students(state), head=head)))


def _shown_labs(data, scope):
    """The Labs-sheet rows for the chosen branches: of their programme (or none). The cycle is never used."""
    from timetable_builder.engine.scheduling.subject_placer import branch_subjects, is_lab
    subjects = [s for s in branch_subjects(data, scope) if is_lab(s)]
    return [lab for lab in data.get("labs") or [] if any(_same(lab.get("programme"), s.get("programme")) for s in subjects)]


def _alias_key(lab):
    return f"{str(lab.get('programme') or '').strip().casefold()}|{str(lab.get('lab_name') or lab.get('short_name') or '').strip().casefold()}"


def _matches(lab, subject, aliases):
    """The program's match (_names_match), or the AI's (lab_aliases) for a name the program could not match."""
    from timetable_builder.engine.scheduling.subject_placer import label
    if _names_match(lab, subject):
        return True
    said = (aliases or {}).get(_alias_key(lab))
    return bool(said) and said.casefold() == label(subject).casefold()


_LAB_NAMES = """A college's rooms file names its labs in short or different words. Match each LAB NAME below to the lab subject
it means, from the SUBJECTS of the same department only. Short names are often initials ("PSCL": Problem Solving using C
Lab; "BECL": Basic Electronics Lab).
Reply with JSON only: {{"matches": [{{"n": <lab number>, "subject": "<a subject exactly as written in the list, or empty>"}}]}}
Give an empty subject when no subject clearly fits. Never invent a subject.

LAB NAMES (number | department | name | short name):
{labs}

SUBJECTS (department | lab subject):
{subjects}
"""


_FULL_NAMES = """A college's rooms file names some labs in short words ("BECL": Basic Electronics Lab). For each SHORT NAME below, give the
full lab subject name it stands for, from the LAB SUBJECTS list only (it may be a subject of another department: the
same lab is often taken by several).
Reply with JSON only: {{"names": [{{"n": <number>, "subject": "<a subject exactly as written in the list, or empty>"}}]}}
Give an empty subject when none clearly fits. Never invent a name.

SHORT NAMES (number | department | name | short name):
{labs}

LAB SUBJECTS:
{subjects}
"""


def _full_key(lab):
    return "full|" + _alias_key(lab)


def full_names(state, data, scope, aliases):
    """["BECL LAB (CSE) → Basics of Electronic engineering lab", ...] new this time: a Labs-sheet name that no subject of its own
    department stands for is given its full name by the AI, from the lab subjects of any department (the same lab is taken by
    several), once; the answer must be a subject name exactly, and is kept in `aliases` under "full|<key>" (so it is not asked
    again). Names matched to a subject, and names already full, are left. When the AI cannot be asked the names stay short."""
    import json
    from timetable_builder.agent import models
    from timetable_builder.engine.scheduling.subject_placer import branch_subjects, is_lab, label
    subjects = [s for s in branch_subjects(data, scope) if is_lab(s)]
    mine = [lab for lab in _shown_labs(data, scope) if _full_key(lab) not in aliases
            and not any(_same(lab.get("programme"), s.get("programme")) and _matches(lab, s, aliases) for s in subjects)]
    mine = list({_alias_key(lab): lab for lab in mine}.values())
    names = list(dict.fromkeys(label(s) for s in data.get("subjects") or [] if is_lab(s)))
    if not mine or not names:
        return []
    labs = "\n".join(f"{i} | {lab.get('programme') or '-'} | {lab.get('lab_name') or '-'} | {lab.get('short_name') or '-'}"
                     for i, lab in enumerate(mine, start=1))
    try:
        text = models.understand(_FULL_NAMES.format(labs=labs, subjects="\n".join(names)))
        answers = json.loads(re.sub(r"^```(?:json)?|```$", "", str(text).strip()).strip())["names"]
    except Exception:  # no AI, or a reply that is not the JSON asked for: these names stay short this time
        return []
    found = []
    for m in answers if isinstance(answers, list) else []:
        try:
            lab = mine[int(m.get("n")) - 1]
        except (TypeError, ValueError, AttributeError, IndexError):
            continue
        said = str(m.get("subject") or "").strip()
        fit = next((n for n in names if said and n.casefold() == said.casefold()), "")
        aliases[_full_key(lab)] = fit
        if fit:
            found.append(f"{lab.get('lab_name') or lab.get('short_name')} ({lab.get('programme') or 'all'}) → {fit}")
    return found


def lab_aliases(state):
    """({lab key: subject label or "", "full|lab key": full name or ""}, ["BECL LAB → Basics of Electronic engineering lab", ...] new
    this time): the AI matches the Labs-sheet names the program could not to a subject of the same department
    (_department_matches), then gives the full name to the short names no subject of their department stands for (full_names).
    Both are checked against the subject list and kept in state["lab_aliases"], so a name is not asked again."""
    known, found = _department_matches(state)
    before = len(known)
    found = found + full_names(state, data_of(state), state["scope"], known)
    if len(known) != before:
        state["lab_aliases"] = known
    return known, found


def _department_matches(state):
    """({lab key: subject label or ""}, ["BECL LAB → Basic Electronics lab", ...] new this time): the AI matches the
    Labs-sheet names the program could not (_names_match) to this scope's lab subjects of the same department, once; every
    answer is checked against the subject list and kept in state["lab_aliases"], so a name is not asked again. When the AI
    cannot be asked the names stay unmatched (shown as their own rows to fix by hand)."""
    import json
    from timetable_builder.agent import models
    from timetable_builder.engine.scheduling.subject_placer import branch_subjects, is_lab, label
    data, scope = data_of(state), state["scope"]
    known = dict(state.get("lab_aliases") or {})
    subjects = [s for s in branch_subjects(data, scope) if is_lab(s)]
    missed = [lab for lab in _shown_labs(data, scope) if _alias_key(lab) not in known
              and not any(_same(lab.get("programme"), s.get("programme")) and _names_match(lab, s) for s in subjects)]
    missed = list({_alias_key(lab): lab for lab in missed}.values())
    if not missed:
        return known, []
    taken = {(str(s.get("programme") or "").casefold(), label(s).casefold()) for s in subjects
             if any(_same(lab.get("programme"), s.get("programme")) and _names_match(lab, s) for lab in _shown_labs(data, scope))}
    choices = [c for c in dict.fromkeys((str(s.get("programme") or ""), label(s)) for s in subjects)
               if (c[0].casefold(), c[1].casefold()) not in taken]  # a lab the file already names is never matched again
    hopeless = [lab for lab in missed if not any(_same(lab.get("programme"), d) for d, _ in choices)]
    if hopeless:  # nothing of its own department is left to match: unmatched, without asking
        known.update({_alias_key(lab): "" for lab in hopeless})
        state["lab_aliases"] = known
        missed = [lab for lab in missed if lab not in hopeless]
    if not missed:
        return known, []
    labs = "\n".join(f"{i} | {lab.get('programme') or '-'} | {lab.get('lab_name') or '-'} | {lab.get('short_name') or '-'}"
                     for i, lab in enumerate(missed, start=1))
    try:
        text = models.understand(_LAB_NAMES.format(labs=labs, subjects="\n".join(f"{d} | {n}" for d, n in choices)))
        matches = json.loads(re.sub(r"^```(?:json)?|```$", "", str(text).strip()).strip())["matches"]
    except Exception:  # no AI, or a reply that is not the JSON asked for: these names stay unmatched this time
        return known, []
    found = []
    for m in matches if isinstance(matches, list) else []:
        try:
            lab = missed[int(m.get("n")) - 1]
        except (TypeError, ValueError, AttributeError, IndexError):
            continue
        said = str(m.get("subject") or "").strip()
        fit = next((n for d, n in choices if n.casefold() == said.casefold() and _same(lab.get("programme"), d)), "") if said else ""
        known[_alias_key(lab)] = fit
        if fit:
            found.append(f"{lab.get('lab_name') or lab.get('short_name')} → {fit}")
    state["lab_aliases"] = known
    return known, found


def room_plan(data, scope, aliases=None):
    """Every room as rows to check, [{department, lab, room, seats, kind}]: each lab subject of the chosen branches with the
    rooms named for it (a room's Used for, or the Labs sheet rows of its branch whose name matches, by the program or
    by the AI's aliases from lab_aliases), department first; Labs-sheet labs that match no subject ("other"); lab rooms named for no lab ("spare", lab "Lab"); then the classrooms."""
    from timetable_builder.engine.data.data_format import rooms_used_for
    from timetable_builder.engine.scheduling.subject_placer import branch_subjects, is_lab, label
    rooms = {str(r.get("room")): r for r in data.get("rooms") or []}
    sheet = data.get("labs") or []
    sheet_rooms = {str(n) for lab in sheet for n in lab.get("rooms") or []}
    mine = _shown_labs(data, scope)
    out, linked, used, seen = [], set(), set(), set()

    def seats(name, limit=None):
        value = rooms.get(name, {}).get("seats")
        return value if isinstance(value, (int, float)) else limit if isinstance(limit, (int, float)) else None

    for s in sorted((s for s in branch_subjects(data, scope) if is_lab(s)), key=lambda s: str(s.get("programme") or "")):
        key = (str(s.get("programme") or "").casefold(), label(s).casefold())
        if key in seen:
            continue
        seen.add(key)
        labs = [lab for lab in mine if _same(lab.get("programme"), s.get("programme")) and _matches(lab, s, aliases)]
        used |= {id(lab) for lab in labs}
        limit = next((lab.get("batch_limit") for lab in labs if isinstance(lab.get("batch_limit"), (int, float))), None)
        names = list(dict.fromkeys(rooms_used_for(data, s) + [str(n) for lab in labs for n in lab.get("rooms") or []]))
        linked |= set(names)
        dept = str(s.get("programme") or "")
        out += [{"department": dept, "lab": label(s), "room": n, "seats": seats(n, limit), "kind": "subject"} for n in names]
        if not names:  # an empty row to fill in
            out.append({"department": dept, "lab": label(s), "room": "", "seats": None, "kind": "subject"})
    for lab in mine:
        if id(lab) not in used:
            name = (aliases or {}).get(_full_key(lab)) or str(lab.get("lab_name") or lab.get("short_name"))  # its full name when the AI gave it
            out += [{"department": str(lab.get("programme") or ""), "lab": name, "room": str(n),
                     "seats": seats(str(n), lab.get("batch_limit")), "kind": "other"} for n in lab.get("rooms") or []]
            linked |= {str(n) for n in lab.get("rooms") or []}
    for n, r in rooms.items():
        if _is_lab_room(r, sheet_rooms) and n not in linked and n not in sheet_rooms:
            out.append({"department": str(r.get("department") or ""), "lab": "Lab", "room": n, "seats": seats(n), "kind": "spare"})
    for n, r in rooms.items():
        if not _is_lab_room(r, sheet_rooms):
            out.append({"department": str(r.get("department") or ""), "lab": "Classroom", "room": n, "seats": seats(n), "kind": "classroom"})
    return out


def save_room_rows(state, rows, removed):
    """Save the checked rows: every room once (a lab room when any of its rows names a lab, with that row's department and
    the seats given), and the labs of the chosen branches as Labs-sheet rows, one per department and lab subject (the old
    rows of these branches are replaced; other branches' rows are kept). Rooms not in the rows are kept unless removed.
    Returns the line to say."""
    from timetable_builder.ui.screens import is_classroom_word
    data, scope = data_of(state), state["scope"]
    old = {str(r.get("room") or "").casefold(): r for r in data.get("rooms") or []}
    gone = {n.casefold() for n in removed}
    by_room = {}
    for r in rows:
        by_room.setdefault(r["room"].casefold(), []).append(r)
    rooms, changed = [], 0
    for key, group in by_room.items():
        lab_rows = [g for g in group if not is_classroom_word(g["lab"])]
        before = old.get(key)
        dept = next((g["department"] for g in (lab_rows or group) if g["department"]), None)
        room = {**(before or {"source": {"file": "step 5", "sheet": None, "row": None}}), "room": group[0]["room"],
                "type": "lab" if lab_rows else "classroom", "department": dept, "seats": group[0]["seats"]}
        room.pop("used_for", None)  # which lab uses a room is now in the Labs rows below
        if before is None or any(before.get(k) != room.get(k) for k in ("room", "seats")) \
                or ("lab" in str(before.get("type") or "").lower()) != bool(lab_rows):
            changed += 1
        rooms.append(room)
    rooms += [r for key, r in old.items() if key not in by_room and key not in gone]
    sheet = data.get("labs") or []
    shown = _shown_labs(data, scope)
    groups = {}
    for r in rows:
        if not is_classroom_word(r["lab"]) and r["lab"].casefold() != "lab":
            groups.setdefault((r["department"], r["lab"]), []).append(r["room"])
    labs = [lab for lab in sheet if not any(lab is x for x in shown)]
    labs += [{"lab_name": lab, "short_name": lab, "programme": dept or None,
              "rooms": list(dict.fromkeys(names)),
              "source": {"file": "step 5", "sheet": None, "row": None}} for (dept, lab), names in groups.items()]
    state["inputs"] = combine_inputs.replace_kinds(state["inputs"], {"rooms": rooms, "labs": labs}, "step 5")
    save_all(state)
    count = len(gone & set(old))
    return f"✅ Rooms saved: {changed} added or changed" + (f", {count} removed" if count else "") + "."


def with_rooms(state):
    """The timetable as far as the steps have built it: step 6's classes (step 4's if teachers are not done), each theory class
    in its section's own room once step 5 gave one, and each lab split into batches, each in a room of that lab (once the
    rooms are approved). The Excel reports use this too."""
    return placed_rooms(state)[0]


def lab_rooms_of(state):
    """{(department, lab subject), casefold: [rooms]} as the rooms form shows them (room_plan)."""
    out = {}
    for r in room_plan(data_of(state), state["scope"], state.get("lab_aliases")):
        if r["kind"] == "subject" and r["room"]:
            out.setdefault((r["department"].casefold(), r["lab"].casefold()), []).append(r["room"])
    return out


def placed_rooms(state):
    """(timetable with rooms, [lab room problem]) from lab_room_placer; labs get no rooms until the rooms are approved."""
    from timetable_builder.engine.scheduling.lab_room_placer import place_lab_rooms
    timetable = state.get("teacher_timetable") or state.get("flow_timetable") or {}
    labs = lab_rooms_of(state) if state.get("rooms_ok") else {}
    from timetable_builder.agent.steps.people import others
    placed, problems = place_lab_rooms(data_of(state), timetable, labs, state.get("homes") or {}, (others(state) or {}).get("rooms") or (),
                                       keep=bool((state.get("version") or {}).get("opened")))
    return placed, problems if state.get("rooms_ok") else []


def lab_room_lines(problems):
    """One line per lab, time and shortage, sections named; [] when every batch has a room. A class that a free time of its
    section could take (a room for every batch then) gets its own line naming that time; otherwise the line says no time
    has a free room, so only more rooms or seats help."""
    groups = {}
    for p in problems:
        short = p["code"] == "lab_rooms_short"  # a lab with no rooms at all is one line, whatever the day
        free = tuple(p.get("free_times") or ())
        key = (p["code"], p["subject"], p["day"] if short else "", tuple(p["periods"]) if short else (0,),
               p["need"] - p["got"] if short else 0, p["section"] if free else "", free)
        groups.setdefault(key, []).append(p["section"])
    lines = []
    for (code, subject, day, periods, short, _, free), names in sorted(groups.items(), key=lambda g: (g[0][0], g[0][1], g[0][2], g[0][3])):
        when = f"{day} P{periods[0]}" + (f"–P{periods[-1]}" if len(periods) > 1 else "")
        rooms = f"{short} more room{'s' if short != 1 else ''}"
        if code == "lab_without_rooms":
            lines.append(f"⚠️ {subject}: no room named for it ({sections_text(names)}). Add its rooms with Change rooms.")
        elif free:
            lines.append(f"⚠️ {subject} on {when}: {rooms} needed for {sections_text(names)}. A room is free for every batch on "
                         f"{' or '.join(free)}: ask me to move the class there.")
        else:
            lines.append(f"⚠️ {subject} on {when}: {rooms} needed for {sections_text(names)}. No {subject} room is free at any "
                         f"time {'these sections are' if len(names) > 1 else 'this section is'} free: add a room for it, or more seats.")
    return lines


def lab_room_fixes(problems):
    """One entry for each lab that is short of rooms: {"subject", "none" (no room named for it), "sections", "classes", "short" (the most
    rooms missing at once), "when" (that time), "moves" [[section, its class's day, a free day, a free period]]}. A move is only
    listed where a free time of the section has a room for every batch (the problem's free_times)."""
    fixes = {}
    for p in problems:
        f = fixes.setdefault(p["subject"], {"subject": p["subject"], "none": True, "sections": [], "classes": 0, "short": 0, "when": "", "moves": []})
        if p["section"] not in f["sections"]:
            f["sections"].append(p["section"])
        f["classes"] += 1
        if p["code"] == "lab_without_rooms":
            continue
        f["none"] = False
        short = p["need"] - p["got"]
        if short > f["short"]:
            f["short"], f["when"] = short, f"{p['day']} P{p['periods'][0]}" + (f"–P{p['periods'][-1]}" if len(p["periods"]) > 1 else "")
        if p.get("free_times"):
            day, period = str(p["free_times"][0]).split()[:2]
            f["moves"].append([p["section"], p["day"], day, period.split("–")[0]])
    return list(fixes.values())


def lab_fix_question(f):
    """The short line shown for one lab that is short of rooms."""
    n = len(f["sections"])
    if f["none"]:
        return f"{f['subject']}: no room is named for it ({sections_text(f['sections'])})."
    return (f"{f['subject']}: up to {f['short']} more room{'s' if f['short'] != 1 else ''} needed at the busiest time ({f['when']}), "
            f"{f['classes']} class{'es' if f['classes'] != 1 else ''} in {n} section{'s' if n != 1 else ''}.")


def lab_fix_options(f):
    """The fixes to pick from for one lab, the best first: move its classes to a time with a free room, add rooms, or leave it."""
    options = []
    if f["moves"]:
        m = len(f["moves"])
        options.append({"label": f"Move {m} of its {f['classes']} class{'es' if f['classes'] != 1 else ''} to a time when a room is free", "value": "move"})
    options.append({"label": "Add rooms for it (opens Change rooms)", "value": "rooms"})
    return options + [{"label": "Leave it for now", "value": "skip"}]


def step5_fix(state, context):
    """Apply the fixes picked under the labs short of rooms: `move` puts the classes at a time with a free room (as put_class does,
    kept in class_changes), `rooms` opens the rooms form for the labs named, `skip` leaves a lab as it is."""
    from timetable_builder.engine.scheduling.class_mover import put_class as mover
    from timetable_builder.agent.steps.common import flow_scope
    fixes = state.get("step5_fixes") or []
    picks = [str(context.get(f"a{i}") or "") for i in range(1, len(fixes) + 1)]
    rows = {r["section"]: r for r in chosen_sections(state)}
    data, scope = data_of(state), flow_scope(state)
    moved, failed, rooms = 0, [], []
    for f, pick in zip(fixes, picks):
        if pick == "rooms":
            rooms.append(f["subject"])
        elif pick == "move":
            for section, from_day, day, period in f["moves"]:
                done = mover(data, rows[section], state["flow_timetable"], f["subject"], day, period, "move", from_day, scope) if section in rows else {"ok": False}
                if not done["ok"]:
                    failed.append(f"{f['subject']} in {section}")
                    continue
                state["flow_timetable"] = done["timetable"]
                state["class_changes"] = (state.get("class_changes") or []) + [
                    {"section": section, "subject": done["moved"][0][0], "day": done["moved"][0][2].split()[0], "period": period.upper(),
                     "mode": "move", "from_day": from_day}]
                moved += 1
    state["step"] = 5
    said = (f"✅ Moved {moved} class{'es' if moved != 1 else ''} to a time when a room is free." if moved else
            "Nothing changed: those labs are left as they are." if not rooms else "")
    if failed:
        said += f" ⚠️ Could not move: {', '.join(failed[:4])}{' …' if len(failed) > 4 else ''}."
    if rooms:
        return rooms_check(state, (said + " " if said else "") + f"Add rooms for {', '.join(rooms)}: give the rooms and seats beside the chat, then press **Save and next**.", form=True)
    return step5_result(state, said.strip())


def _is_lab_room(room, sheet_rooms):
    from timetable_builder.engine.data.data_format import used_for
    return "lab" in str(room.get("type") or "").lower() or bool(used_for(room)) or str(room.get("room")) in sheet_rooms


def _seats_text(values):
    known = [int(v) for v in values if isinstance(v, (int, float))]
    text = ", ".join(map(str, sorted(set(known))))
    return text + (" (some not known)" if len(known) < len(values) else "") if known else "not known"


def _rooms_text(names, most=10):
    return ", ".join(names[:most]) + (f" … ({len(names) - most} more)" if len(names) > most else "")


_SMALL = {"of", "and", "the", "for", "in", "using", "to", "&"}


def _names_match(lab, subject):
    """Does a Labs-sheet row stand for this lab subject? Same name ("MATHEMATICS LAB" / "Mathematics lab"), its short
    name is the subject's initials ("PSCL": Problem Solving using C Lab), or starts a word of it ("PHYL": Physics)."""
    from timetable_builder.engine.scheduling.subject_placer import label
    def words(text):
        return [w for w in re.findall(r"[a-z0-9]+", str(text or "").casefold()) if w not in _SMALL]
    names = {" ".join(words(subject.get(k))) for k in ("name", "short_name", "subject_code") if subject.get(k)} | {" ".join(words(label(subject)))}
    if {" ".join(words(lab.get(k))) for k in ("lab_name", "short_name") if lab.get(k)} & names:
        return True
    short = re.sub(r"[^a-z0-9]", "", str(lab.get("short_name") or "").casefold())
    full = words(label(subject))
    initials = "".join(w[0] for w in full)
    stem = short[:-1] if short.endswith("l") else short
    return bool(short) and (short in (initials, initials.rstrip("l")) or
                            (len(stem) >= 3 and any(w.startswith(stem) for w in full if w != "lab")))


def _same(value, wanted):
    """A blank programme on a Labs-sheet row counts for all."""
    return not value or not wanted or str(value).strip().casefold() == str(wanted).strip().casefold()


def lab_room_table(data, scope):
    """The rooms list for the result: one row per department and lab with its rooms, how many and their seats (from
    room_plan), then the classrooms."""
    groups = {}
    for r in room_plan(data, scope):
        name = r["lab"] + (" (matches no subject here)" if r["kind"] == "other" else " (no lab named)" if r["kind"] == "spare" else "")
        dept = "" if r["kind"] == "classroom" else r["department"]
        group = groups.setdefault((dept, name), {"rooms": [], "seats": []})
        if r["room"]:
            group["rooms"].append(r["room"])
            group["seats"].append(r["seats"])
    rows = [{"department": dept or ("All" if name == "Classroom" else ""), "lab": "Classrooms" if name == "Classroom" else name,
             "count": str(len(g["rooms"])), "rooms": _rooms_text(g["rooms"]) or "⚠️ no room named for this lab",
             "seats": _seats_text(g["seats"]) if g["rooms"] else ""}
            for (dept, name), g in sorted(groups.items(), key=lambda kv: (kv[0][1] == "Classroom", kv[0][0], kv[0][1]))]
    return {"columns": [{"header": "Department", "field": "department"}, {"header": "Lab", "field": "lab"},
                        {"header": "Count", "field": "count"}, {"header": "Rooms", "field": "rooms"}, {"header": "Seats", "field": "seats"}],
            "rows": rows}


def step5_result(state, said=""):
    """Each section's own classroom, the rooms still needed, and every week with its room in the empty slots."""
    from timetable_builder.engine.scheduling.room_model import home_rooms
    scope = state["scope"]
    sections = chosen_sections(state)
    data = data_of(state)
    from timetable_builder.agent.steps.people import checked_line, others
    homes, problems = home_rooms(data, [r["section"] for r in sections], busy=(others(state) or {}).get("rooms") or (), timetable=state.get("flow_timetable"))
    state["homes"] = homes
    rooms = {str(r.get("room")): r for r in data.get("rooms") or []}
    labs = [str(r.get("room")) for r in data.get("rooms") or [] if "lab" in str(r.get("type") or "").lower()]
    lines = [f"{len(classrooms_of(state))} classroom{'s' if len(classrooms_of(state)) != 1 else ''}, {len(labs)} lab"
             f"{'s' if len(labs) != 1 else ''}" + (f" (used for the lab subjects: {', '.join(labs[:8])}{' …' if len(labs) > 8 else ''})" if labs else "")]
    if problems:
        biggest = max((r.get("students") or 0) for r in sections if r["section"] not in homes)
        lines.append(f"⚠️ {sections_text(p['section'] for p in problems)} {'have' if len(problems) != 1 else 'has'} no classroom: "
                     f"add {len(problems)} more classroom{'s' if len(problems) != 1 else ''}" + (f" with at least {biggest} seats." if biggest else "."))
    else:
        lines.append("✅ Every section has its own classroom.")
    unknown = [room for room in homes.values() if not isinstance(rooms.get(room, {}).get("seats"), (int, float))]
    if unknown:
        lines.append(f"🟨 Seats not known for {', '.join(sorted(set(unknown)))} — taken to fit; please check.")
    table = {"columns": [{"header": "Section", "field": "section"}, {"header": "Students", "field": "students"},
                         {"header": "Room", "field": "room"}, {"header": "Seats", "field": "seats"}],
             "rows": [{"section": r["section"], "students": str(r.get("students") or ""), "room": homes.get(r["section"], "⚠️ none"),
                       "seats": str(rooms.get(homes.get(r["section"]), {}).get("seats") or "")} for r in sections]}
    table["title"] = "Each section's own classroom"
    tables = [lab_room_table(data, scope), table]
    placed, lab_problems = placed_rooms(state)
    fixes = lab_room_fixes(lab_problems)
    state["step5_fixes"] = fixes
    ask = None
    if fixes:
        lines.append(f"⚠️ {len(fixes)} lab{'s are' if len(fixes) != 1 else ' is'} short of rooms: a fix is picked for each beside the chat.")
        ask = {"intro": "❓ Labs short of rooms: each has a fix picked for you. Change any of them, then press Apply fixes.", "action": "step5_fix",
               "button": "Apply fixes", "label": "Fix", "items": [(lab_fix_question(f), lab_fix_options(f)[0]["value"], lab_fix_options(f)) for f in fixes]}
    elif any(c.get("type") == "lab" for m in placed.values() for c in m["classes"]):
        lines.append("✅ Every lab batch has its own lab room.")
    from timetable_builder.agent.steps.step7 import room_clash_lines
    lines += room_clash_lines(state, placed) + checked_line(state)
    weeks = section_weeks(state, placed)
    head = f"Year {scope['year']} · Semester {scope['semester']} · {len(homes)} of {len(sections)} sections have a room"
    text = (said + " " if said else "") + f"**Step 5:** {lines[1]}"
    return reply(text.strip(), show(state, lambda sid: screens.timetable_panel(
        sid, weeks, "Step 5 · Rooms", head, [("Change rooms", "step5_change", False), ("Next: teachers", "step6_start", True)],
        current=5, homes=homes, lines=lines, table=tables, doubts=ask)))
