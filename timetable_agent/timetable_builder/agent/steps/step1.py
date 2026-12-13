"""Step 1: academic details (year, semester, branches), then the sections and students of each branch."""
from timetable_builder.agent.panel import reply, show
from timetable_builder.agent.state import data_of, save_all
from timetable_builder.agent.steps.common import chosen_sections
from timetable_builder.engine import session as tools
from timetable_builder.engine.data import combine_inputs
from timetable_builder.ui import screens


def sections_of(state, branches):
    """{branch: (count, students)} from the sections the session already has."""
    found = {}
    for row in data_of(state).get("sections") or []:
        if row.get("programme") in branches:
            count, students = found.get(row["programme"], (0, row.get("students")))
            found[row["programme"]] = (count + 1, students)
    return found


def _rows(state, scope, branch, count, students):
    """The section rows of one branch. Sections it already has for this year and semester keep their names and their own lab
    batches; more sections carry on the numbering; students change only when the box was changed."""
    import re
    from timetable_builder.engine.data import setup
    new = setup.make_sections(scope["year"], scope["semester"], branch, count, students, 2, scope.get("cycle", ""))
    old = sorted((r for r in data_of(state).get("sections") or [] if r.get("programme") == branch
                  and str(r.get("year")) == str(scope["year"]) and str(r.get("semester")) == str(scope["semester"])), key=lambda r: r["section"])
    same_size = sections_of(state, [branch]).get(branch, (0, None))[1] == students
    made, last = [], re.fullmatch(r"(.*?)(\d+)", old[-1]["section"]) if old else None
    for i, row in enumerate(new):
        if i < len(old):
            row = {**row, **old[i], **({} if same_size and old[i].get("students") else {"students": students})}
        elif last:
            own = {k: old[-1][k] for k in ("cycle", "lab_batches", "lab_batches_of", "skips") if k in old[-1]}
            row = {**row, **own, "section": f"{last[1]}{int(last[2]) + i - len(old) + 1:0{len(last[2])}d}"}
        made.append(row if i < len(old) else {**row, "source": {"file": "step 1", "sheet": None, "row": None}})
    return made


def step1_screen(state, note=""):
    """The step 1 screen that fits what the session has: the details form, the sections form, or the done card."""
    scope = state.get("scope") or {}
    if not (scope.get("academic_year") and scope.get("year") and scope.get("semester") and scope.get("branches")):
        return show(state, lambda sid: screens.details_form(sid, scope, note))
    have = sections_of(state, scope["branches"])
    if note or any(b not in have for b in scope["branches"]):
        return show(state, lambda sid: screens.sections_form(sid, scope, have, note))
    return show(state, lambda sid: screens.details_card(sid, scope, chosen_sections(state)))


def step1_reply(state, name, context):
    """Step 1: the academic details, then the sections and students of each branch."""
    if name == "step1_change":
        state["step"] = 1
        return reply("Change what you need and press **Next**.", show(state, lambda sid: screens.details_form(sid, state.get("scope"))))
    if name == "step1_details":
        scope, problems = screens.read_details(context)
        if problems:
            note = "Please " + "; ".join(problems) + "."
            kept = {**(state.get("scope") or {}), **{k: v for k, v in scope.items() if v}}
            return reply(note, show(state, lambda sid: screens.details_form(sid, kept, note)))
        before = state.get("scope") or {}
        result = tools.set_scope(state, scope["academic_year"], scope["year"], scope["semester"], scope["branches"],
                                 before.get("cycle", "") if before.get("year") == scope["year"] else "", standard_times=False)
        if not result.get("ok"):
            return reply(f"❌ {result.get('error', 'That could not be saved.')}")
        save_all(state)
        state["step"] = 1
        from timetable_builder.agent.steps.step7 import open_saved, saved_note, step7_screen
        if state.get("start"):  # making a new one: a saved timetable is never opened in its place
            if state["start"]["mode"] == "copy":  # other details may need other data: every step is checked again
                state["start"], state["rooms_ok"] = {**state["start"], "kept": []}, False
            said, opened = saved_note(state), False
        else:
            said, opened = open_saved(state)
        if opened:
            return step7_screen(state, said)
        have = sections_of(state, scope["branches"])
        return reply((said + " " if said else "") + f"Got it: {scope['academic_year']} · Year {scope['year']} · Semester {scope['semester']} · "
                      f"{', '.join(scope['branches'])}. Now tell me how many sections each branch has.",
                      show(state, lambda sid: screens.sections_form(sid, state["scope"], have)))
    # step1_sections
    scope = state.get("scope") or {}
    if not scope.get("branches"):
        return reply("Please choose the academic details first.", show(state, lambda sid: screens.details_form(sid)))
    counts, problems = screens.read_sections(context, scope["branches"])
    if problems:
        note = "Please fix: " + "; ".join(problems) + "."
        return reply(note, show(state, lambda sid: screens.sections_form(sid, scope, counts, note)))
    keep = [r for r in data_of(state).get("sections") or [] if r.get("programme") not in scope["branches"]]
    made = []
    for branch in scope["branches"]:
        count, students = counts[branch]
        made += _rows(state, scope, branch, count, students)
    state["inputs"] = combine_inputs.replace_kinds(state["inputs"], {"sections": keep + made}, "step 1")
    save_all(state)
    state["step"] = 1
    return reply(f"✅ Step 1 done: {len(made)} section{'s' if len(made) != 1 else ''} made. Press **Next: time slots** when ready, "
                  "or **Change** to fix anything.", show(state, lambda sid: screens.details_card(sid, scope, made)))
