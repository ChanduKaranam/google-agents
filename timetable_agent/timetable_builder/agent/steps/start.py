"""Starting a new timetable: "How do you want to start?", either fresh (every step empty) or from a saved timetable. From a
saved one only its DATA is copied (sections, times, subjects, rooms, teachers), never its week: each data step opens filled
in and asks whether it is right, with Keep and continue / Change. The saved timetable itself is never touched.

state["start"]: {"mode": "fresh" | "copy", "from": "CSE, Year 1 (Published v3)", "kept": [steps the coordinator said ok to],
"over": the draft number they agreed to save over}. Handled by the program, no AI."""
import re

from timetable_builder.agent.panel import reply, show
from timetable_builder.agent.state import data_of, save_all
from timetable_builder.agent.steps.common import break_names, chosen_sections, flow_scope, sections_text, subject_groups
from timetable_builder.ui import screens

ASK = "**Are you okay with this data, or do you want to give new data?** Press **Keep and continue**, or press **Change**, type the " \
      "change here, paste a table, or upload a file."
KEEP = {1: "step2_start", 2: "step3_start", 4: "step4_keep", 5: "step5_keep", 6: "step6_check"}  # Keep and continue, by step


def copying(state):
    return (state.get("start") or {}).get("mode") == "copy"


def waiting(state, step):
    """True while the copied data of `step` has not been said ok to."""
    return copying(state) and step not in (state["start"].get("kept") or [])


def keep(state, step):
    if waiting(state, step):
        state["start"] = {**state["start"], "kept": (state["start"].get("kept") or []) + [step]}


# --- how to start -------------------------------------------------------------------------------------------------------

def start_screen(state, said=""):
    """"How do you want to start?" Nothing in this chat is cleared until one is chosen. With nothing saved: step 1, empty."""
    from timetable_builder.agent.steps.home import saved_timetables
    from timetable_builder.agent.steps.step7 import not_saved
    if not not_saved(state) and not saved_timetables():
        return fresh(state, said)
    state["home"] = True
    note = "⚠️ This replaces the timetable in this chat. Save it as a draft first to keep it." if not_saved(state) else ""
    text = (said + "\n\n" if said else "") + "**How do you want to start?** Use an existing timetable, published or draft, and I fill in its " \
        "data for you to check step by step; or start fresh, and I ask for everything from the beginning."
    return reply(text, show(state, lambda sid: screens.start_panel(sid, note), whole=True))


def pick_screen(state, said="", branch=""):
    """The saved timetables with "Use this" on each."""
    from timetable_builder.agent.steps.home import saved_timetables
    rows = saved_timetables()
    if not rows:
        return reply("I could not reach the saved timetables just now. You can start fresh, or try again." if rows is None else
                     "There are no saved timetables yet. Start fresh instead.", show(state, lambda sid: screens.start_panel(sid), whole=True))
    state["home"] = True
    branches = sorted({r["branch"] for r in rows})
    branch = next((b for b in branches if b.casefold() == str(branch or "").strip().casefold()), "")
    rows = [r for r in rows if not branch or r["branch"] == branch]
    text = (said + " " if said else "") + "Which timetable should I fill in from? Press **Use this** on one. It stays as it is."
    return reply(text, show(state, lambda sid: screens.home_panel(sid, rows, "", branches, branch, pick=True), whole=True))


def fresh(state, said=""):
    """Step 1, empty."""
    from timetable_builder.agent.steps.home import clear
    clear(state)
    state["step"], state["start"] = 1, {"mode": "fresh"}
    return reply((said + "\n\n" if said else "") + "**Step 1:** choose the academic year, year of study, semester and branches beside the chat "
                 "(or just tell me here). Next come the time slots, subjects, rooms and teachers, one step at a time.",
                 show(state, lambda sid: screens.details_form(sid)))


def use(state, key, status=""):
    """Fill a new timetable in with the data of the saved one `key` ("2026-27|1|1|CSE"), and show step 1 to check."""
    from timetable_builder.agent.steps.home import clear, load_key
    from timetable_builder.agent.steps.step7 import saved_note
    if not load_key(state, key):
        return pick_screen(state, "That timetable could not be read; it may have been changed or removed.")
    scope, version = state["scope"], state["version"]
    found = re.search(r"(Draft|Published) v\d+", str(status or ""))
    label = found[0] if found else f"{str(version.get('status') or 'saved').capitalize()} v{version.get('from')}"
    for one in ("flow_timetable", "teacher_timetable", "homes", "class_changes", "edits", "open_tab", "step6_view", "teacher_load"):
        state[one] = None  # the week is made new; only the data is kept
    state["rooms_ok"] = False
    state["step"], state["start"] = 1, {"mode": "copy", "from": f"{', '.join(scope['branches'])}, Year {scope['year']} ({label})", "kept": []}
    note = saved_note(state)
    save_all(state)
    return check_screen(state, 1, f"📋 I filled in the data of {state['start']['from']}. {note}".strip())


def start_reply(state, name, context):
    """home_new, home_fresh, home_existing, home_pick (a branch) and home_use."""
    if name == "home_fresh":
        return fresh(state)
    if name in ("home_existing", "home_pick"):
        return pick_screen(state, branch=context.get("branch") if name == "home_pick" else "")
    if name == "home_use":
        return use(state, context.get("key"), context.get("status"))
    return start_screen(state)


# --- the filled-in data of one step, to check ------------------------------------------------------------------------------

def keep_screen(state):
    """"Yes, I'm okay with it" said in the chat: what Keep and continue does in this step."""
    from timetable_builder.agent.steps.router import step_reply, step_screen
    action = KEEP.get(state.get("step") or 0)
    if not copying(state) or not action or (state["step"] in (4, 5) and not waiting(state, state["step"])):
        return step_screen(state, "Press the button beside the chat to go on.")
    return step_reply(state, action, {})


def _columns(*pairs):
    return [{"header": h, "field": f} for h, f in pairs]


def _step1(state):
    scope, rows, lines = flow_scope(state), [], []
    for branch in scope["branches"]:
        mine = [r for r in chosen_sections(state) if r.get("programme") == branch]
        sizes = sorted({r["students"] for r in mine if r.get("students")})
        rows.append({"branch": branch, "count": str(len(mine)), "names": sections_text(r["section"] for r in mine),
                     "students": "not given" if not sizes else str(sizes[0]) if len(sizes) == 1 else f"{sizes[0]} to {sizes[-1]}"})
        if any(not r.get("students") for r in mine):
            lines.append(f"⚠️ The number of students was not saved for {branch}. Press Change to give it; it is used to choose rooms that fit.")
    name = f"{scope['academic_year']}, Year {scope['year']}, Semester {scope['semester']}"
    return name, lines, {"columns": _columns(("Branch", "branch"), ("Sections", "count"), ("Names", "names"), ("Students in each", "students")),
                         "rows": rows}


def _step2(state):
    from timetable_builder.agent.steps.step2 import _year_times
    year = state["scope"]["year"]
    days, periods = _year_times(state, year)
    return f"Year {year}: {days.replace('-', ' to ')}, {len(periods)} periods a day", [], {
        "columns": _columns(("Period", "period"), ("Start", "start"), ("End", "end")), "rows": screens.day_rows(periods, break_names(state, year))}


def _step4(state):
    from timetable_builder.engine.scheduling.subject_placer import branch_subjects, is_lab, needs_count, sessions_text
    scope = flow_scope(state)
    mine = branch_subjects(data_of(state), scope)
    lines = [f"⚠️ There are no subjects for {b} yet. Press Change to add them." for b in scope["branches"]
             if not any(str(r.get("programme")).casefold() == b.casefold() for r in mine)]
    if needs_count(mine):
        lines.append("⚠️ Some subjects have no periods a week. Press Change to give them.")
    mine, taken, groups = subject_groups(chosen_sections(state), mine)
    lines += groups
    return f"{len(mine)} subject{'s' if len(mine) != 1 else ''}", lines, {
        "columns": _columns(("Branch", "branch"), ("Code", "code"), ("Subject", "name"), ("Type", "type"), ("Periods", "periods"),
                            *([("Taken by", "taken")] if taken else [])),
        "rows": [{"branch": str(r.get("programme") or ""), "code": str(r.get("subject_code") or ""), "name": str(r.get("name") or r.get("short_name") or ""),
                  "type": "Lab" if is_lab(r) else "Theory", "periods": sessions_text(r), **({"taken": taken[id(r)]} if taken else {})} for r in mine]}


def _step5(state):
    from timetable_builder.agent.steps.step5 import room_plan
    plan = [r for r in room_plan(data_of(state), state["scope"], state.get("lab_aliases")) if r["kind"] != "other"]
    rooms = {r["room"] for r in plan if r["room"]}
    labs = {r["room"] for r in plan if r["room"] and r["lab"] != "Classroom"}
    empty = [f"{r['department']} {r['lab']}" for r in plan if not r["room"]]
    lines = [f"⚠️ No room is given for {', '.join(empty)}. Press Change to add one."] if empty else []
    if any(r["room"] and not r["seats"] for r in plan):
        lines.append("⚠️ Some rooms have no seats given. Press Change to give them: I cannot go on without the seats.")
    count = lambda n, word: f"{n} {word}{'s' if n != 1 else ''}"  # noqa: E731
    return f"{count(len(rooms - labs), 'classroom')}, {count(len(labs), 'lab room')}", lines, {
        "columns": _columns(("Room", "room"), ("Used for", "lab"), ("Department", "department"), ("Seats", "seats")),
        "rows": [{"room": r["room"] or "not given", "lab": r["lab"], "department": r["department"], "seats": str(r["seats"] or "not given")} for r in plan]}


CHECKS = {1: (_step1, "step1_change"), 2: (_step2, "step2_change"), 4: (_step4, "step4_change"), 5: (_step5, "step5_change")}


def check_screen(state, step, said=""):
    """Step `step`'s copied data as a table, with Keep and continue / Change."""
    state["step"] = step
    build, change = CHECKS[step]
    name, lines, table = build(state)
    text = f"{said + chr(10) + chr(10) if said else ''}**Step {step}, {screens.STEPS[step - 1].lower()}:** {name}.\n\n{ASK}"
    return reply(text, show(state, lambda sid: screens.check_panel(sid, step, name, state["start"]["from"], lines, table, KEEP[step], change)))
