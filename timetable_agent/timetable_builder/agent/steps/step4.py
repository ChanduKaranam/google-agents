"""Step 4: the subjects of the chosen branches, placed into each section's week; add, remove, move and undo."""
from timetable_builder.agent.panel import reply, show
from timetable_builder.agent.state import data_of, save_all
from timetable_builder.agent.steps.common import after_lunch_line, chosen_sections, carry_skips, flow_scope, section_weeks, sections_text, subject_groups
from timetable_builder.agent.steps.guard import earlier_steps_missing
from timetable_builder.agent.steps.start import check_screen, keep, waiting
from timetable_builder.engine.data import combine_inputs
from timetable_builder.engine.data.names import same_name
from timetable_builder.ui import screens


def step4_reply(state, name, context):
    """Step 4: the subjects of the chosen branches, put into each section's week (subject_placer), by the program (no AI)."""
    from timetable_builder.engine.scheduling.subject_placer import branch_subjects
    back = earlier_steps_missing(state)
    if back is not None:
        return back
    state["step"] = 4
    scope = flow_scope(state)
    branches = scope["branches"]
    mine, taken, _ = subject_groups(chosen_sections(state), branch_subjects(data_of(state), scope))
    groups = {(str(r.get("programme")).casefold(), str(r.get("name") or r.get("short_name") or "").strip().casefold()): taken[id(r)] for r in mine} if taken else {}
    form = lambda note, rows: show(state, lambda sid: screens.subjects_form(sid, branches, note, rows, groups))  # noqa: E731
    if name == "step4_keep":
        keep(state, 4)
    if name in ("step4_start", "step4_keep") and mine:
        return step4_result(state)
    if name == "step4_undo":
        changes = state.get("class_changes") or []
        if not changes:
            return step4_result(state, "There is no change of yours to undo.")
        last = changes.pop()
        state["class_changes"] = changes
        return step4_result(state, f"↩️ Undone: {last['subject']} on {last['day']} {last['period']} in {last['section']}.")
    if name in ("step4_start", "step4_keep", "step4_change"):
        rows = [(r.get("name") or r.get("short_name"), r.get("periods_per_week"), "lab" if "lab" in str(r.get("type") or "").lower()
                 else "theory", r.get("programme")) for r in mine]
        note = "" if len(mine) <= screens.SUBJECT_ROWS else (f"You have {len(mine)} subjects for {', '.join(branches)}; the boxes "
                                                             f"show the first {screens.SUBJECT_ROWS}. To change them all, upload "
                                                             "the subjects file again.")
        return reply(f"**Step 4:** which subjects do {', '.join(branches)} study? Upload or paste your subjects, or type them "
                      "beside the chat.", form(note, rows))
    typed = screens.typed_subjects(context)
    if name in ("step4_add", "step4_remove"):  # only the boxes change; nothing is saved until Save and place
        if name == "step4_add":
            typed.append(("", "", "theory", branches[0]))
        else:
            gone = screens._whole(str(context.get("remove") or ""))
            typed = [row for i, row in enumerate(typed, start=1) if i != gone]
        return reply("Changed the list beside the chat; press **Save and place** when it is right.",
                      form("", typed))
    found, problems = screens.read_subjects(context, branches)
    if problems:
        note = "Please fix: " + "; ".join(problems) + "."
        return reply(note, form(note, typed))
    if len(mine) > screens.SUBJECT_ROWS:  # the boxes held only some of them: change those, keep the rest
        shown = {id(r) for r in mine[:screens.SUBJECT_ROWS]}
        mine = [r for r in mine if id(r) in shown]
    old = {}
    for r in mine:
        kind = "lab" if "lab" in str(r.get("type") or "").lower() else "theory"
        old.setdefault((str(r.get("programme") or "").casefold(), str(r.get("name") or r.get("short_name") or "").casefold(), kind), r)
    replaced = {id(r) for r in mine}
    others = [r for r in data_of(state).get("subjects") or [] if id(r) not in replaced]
    new, renamed = [], []
    given = {(r["programme"].casefold(), r["name"].casefold(), r["type"]) for r in found}
    for r in found:  # a subject that was there keeps its code and other columns; only what the boxes show changes
        before = old.get((r["programme"].casefold(), r["name"].casefold(), r["type"]))
        if before is None:  # its name was corrected in the box: the same subject still
            close = [k for k in old if k not in given and k[0] == r["programme"].casefold() and k[2] == r["type"] and same_name(k[1], r["name"])]
            if len(close) == 1:
                before = old.pop(close[0])
                renamed.append((r["programme"], str(before.get("name") or before.get("short_name")), r["name"]))
        if before is not None:
            new.append({**before, "name": r["name"], "periods_per_week": r["periods_per_week"]})
        else:
            new.append({**r, "semester": scope.get("semester"), "source": {"file": "step 4", "sheet": None, "row": None}})
    removed = len(mine) - len(renamed) - sum(1 for r in found if (r["programme"].casefold(), r["name"].casefold(), r["type"]) in old)
    what = lambda rows: sorted((str(r.get("programme")).casefold(), str(r.get("name") or r.get("short_name")).casefold(),  # noqa: E731
                                "lab" in str(r.get("type") or "").lower(), str(r.get("periods_per_week"))) for r in rows)
    if (state.get("version") or {}).get("opened") and state.get("teacher_timetable") and what(new) == what(mine):
        from timetable_builder.agent.steps.step7 import step7_screen
        return step7_screen(state, "No subject was changed, so the timetable is as it was.")
    state["inputs"] = combine_inputs.replace_kinds(state["inputs"], {
        "subjects": others + new, "sections": carry_skips(data_of(state).get("sections") or [], others + new, renamed)}, "step 4")
    save_all(state)
    keep(state, 4)
    said = f"✅ Saved {len(new)} subject{'s' if len(new) != 1 else ''}" + (f", removed {removed}" if removed else "") + "."
    return step4_result(state, said)


def _replay_changes(state, data, scope, sections, timetable):
    """The coordinator's own class changes (put_class), done again in order on freshly placed weeks, so a redraw or a subjects
    change keeps them. A change that no longer fits (its subject was removed) is dropped and said."""
    from timetable_builder.engine.scheduling.class_mover import put_class
    rows = {r["section"]: r for r in sections}
    kept, dropped, changed = [], [], set()
    for change in state.get("class_changes") or []:
        section = rows.get(change["section"])
        done = put_class(data, section, timetable, change["subject"], change["day"], change["period"], change.get("mode", "move"),
                         change.get("from_day", ""), scope) if section else {"ok": False}
        if done["ok"]:
            timetable = done["timetable"]
            kept.append(change)
            changed.add(change["section"])
        else:
            dropped.append(change)
    state["class_changes"] = kept
    return timetable, changed, dropped


def _change_lines(state, data, sections, timetable, changed, dropped):
    """Lines for the panel: how many changes are the coordinator's own, and every rule their weeks now break."""
    from timetable_builder.engine.scheduling.class_mover import section_problems
    lines = []
    if state.get("class_changes"):
        last = state["class_changes"][-1]
        lines.append(f"✏️ {len(state['class_changes'])} change{'s' if len(state['class_changes']) != 1 else ''} of yours kept "
                     f"(last: {last['subject']} on {last['day']} {last['period']} in {last['section']}).")
    for change in dropped:
        lines.append(f"⚠️ Your change of {change['subject']} to {change['day']} {change['period']} in {change['section']} was "
                     "dropped: it no longer fits the new weeks.")
    for section in sections:
        if section["section"] in changed:
            problems = section_problems(data, section, (timetable.get(section["section"]) or {}).get("classes", []))
            if problems:
                lines.append(f"⚠️ {section['section']} breaks a rule: {'; '.join(problems[:3])}{' …' if len(problems) > 3 else ''}.")
    return lines


def place_weeks(state):
    """Place every chosen section's week again (subject_placer), with the approved lab rooms once step 5 has them, then the
    coordinator's own changes on top. Step 6 must then be done again. Returns (placing result, changed, dropped)."""
    from timetable_builder.engine.scheduling import subject_placer
    scope, sections, data = flow_scope(state), chosen_sections(state), data_of(state)
    lab_rooms = None
    if state.get("rooms_ok"):
        from timetable_builder.agent.steps.step5 import lab_rooms_of
        lab_rooms = lab_rooms_of(state) or None
    from timetable_builder.agent.steps.people import others
    result = subject_placer.place_subjects(data, scope, sections, lab_rooms, (others(state) or {}).get("rooms") or ())
    timetable, changed, dropped = _replay_changes(state, data, scope, sections, result["timetable"])
    state["flow_timetable"] = timetable
    state["teacher_timetable"] = None  # step 6 must be done again on the new weeks
    state["edits"] = None  # changes made on the old weeks cannot be undone on new ones
    return result, changed, dropped


def step4_result(state, said=""):
    """The branch subjects, the periods they need against the week, what did not fit, and every week with the subjects in. Copied subjects are checked first (start.check_screen)."""
    from timetable_builder.engine.scheduling import subject_placer
    scope = flow_scope(state)
    sections = chosen_sections(state)
    data = data_of(state)
    if waiting(state, 4) and subject_placer.branch_subjects(data, scope):
        return check_screen(state, 4, said)
    result, changed, dropped = place_weeks(state)
    timetable = state["flow_timetable"]
    subjects = result["subjects"]
    lines = []
    for branch in scope["branches"]:
        theirs = [r for r in subjects if str(r.get("programme") or "").casefold() == str(branch).casefold()]
        labs = sum(subject_placer.is_lab(r) for r in theirs)
        if not theirs:
            lines.append(f"⚠️ No subjects found for {branch}. Upload, paste or type them (Change subjects).")
            continue
        loads = [result["load"][r["section"]] for r in sections if str(r.get("programme")).casefold() == str(branch).casefold()]
        need, have = loads[0] if loads else (0, 0)
        lines.append(f"{branch}: {len(theirs)} subjects ({len(theirs) - labs} theory, {labs} lab) · {need} of {have} periods a week"
                     + (" ⚠️ more than the week has" if need > have else ""))
    missing = subject_placer.needs_count(subjects)
    if missing:
        lines.append(f"🟥 Periods a week not given for {', '.join(subject_placer.label(r) for r in missing[:6])}"
                     f"{' …' if len(missing) > 6 else ''}: these are left out.")
    unplaced = [u for u in result["unplaced"] if u["reason"] != "periods a week is not given"]
    if unplaced:  # one line per subject and reason, naming every section
        groups = {}
        for u in unplaced:
            groups.setdefault((u["subject"], u["reason"]), []).append(u["section"])
        for (subject, reason), where in groups.items():
            n = len(where)
            lines.append(f"⚠️ {n} class{'es' if n != 1 else ''} of {subject} did not fit in {sections_text(where)}: {reason}.")
    elif subjects and not missing:
        lines.append("✅ Every subject has its periods in every section's week.")
    status = lines[-1]
    subjects, taken, groups = subject_groups(sections, subjects)
    lines += groups
    lines += after_lunch_line(state, timetable)
    lines += _change_lines(state, data, sections, timetable, changed, dropped)
    table = {"columns": [{"header": "Branch", "field": "branch"}, {"header": "Code", "field": "code"},
                         {"header": "Subject", "field": "name"}, {"header": "Type", "field": "type"},
                         {"header": "Periods", "field": "periods"}] + ([{"header": "Taken by", "field": "taken"}] if taken else []),
             "rows": [{"branch": str(r.get("programme") or ""), "code": str(r.get("subject_code") or ""),
                       "name": str(r.get("name") or r.get("short_name") or ""), "type": "Lab" if subject_placer.is_lab(r) else "Theory",
                       "periods": subject_placer.sessions_text(r), **({"taken": taken[id(r)]} if taken else {})} for r in subjects]}
    weeks = section_weeks(state)
    head = f"Year {scope['year']} · Semester {scope['semester']} · {len(subjects)} subjects in {len(sections)} sections"
    text = (said + " " if said else "") + f"**Step 4:** {status}"
    return reply(text.strip(), show(state, lambda sid: screens.timetable_panel(
        sid, weeks, "Step 4 · Subjects", head, [("Change subjects", "step4_change", False)]
        + ([("Undo my last change", "step4_undo", False)] if state.get("class_changes") else []) + [("Next: rooms", "step5_start", True)],
        current=4, lines=lines, table=table if subjects else None)))
