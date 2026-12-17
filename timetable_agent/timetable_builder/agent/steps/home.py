"""The first screen: every saved timetable with an Open button, and Create new; and what each suggestion on the start page
(deploy/start_page.json) opens. Handled by the program, no AI."""
import re

from timetable_builder.agent.panel import reply, show
from timetable_builder.agent.state import save_all
from timetable_builder.agent.steps.export import export_bar
from timetable_builder.agent.steps.start import fresh, start_reply, start_screen
from timetable_builder.engine import session as tools
from timetable_builder.ui import screens

_WORK = ("flow_timetable", "teacher_timetable", "homes", "class_changes", "rooms_ok", "lab_aliases", "version",
         "step6_view", "break_names", "data", "edits", "open_tab", "start", "pending_change", "teacher_load", "step6_doubts", "step6_same", "step5_fixes")  # what a session holds about one timetable, besides tools.new_state()

NEEDED = ("**What you need to build a timetable**\n\n"
          "| | What | Columns |\n|---|---|---|\n"
          "| 1 | Academic details | Year, semester, branches, number of sections, students in each |\n"
          "| 2 | Period times | Filled in with the university's usual times |\n"
          "| 3 | Subjects | Programme, Subject code, Name, Type, Periods per week, Block periods |\n"
          "| 4 | Rooms | Department, Lab subject, Room, Seats |\n"
          "| 5 | Teachers | Faculty ID, Name, Department, Theory subjects, Lab subjects, Theory hours, Lab hours |\n\n"
          "Excel, CSV, PDF or a photo all work, or type them in. Or use an existing timetable and only change what is different.")


def saved_timetables():
    """[row] from the database (versions.listing), or None when it cannot be reached."""
    from timetable_builder.storage import docs, versions
    try:
        return versions.listing(docs.open_docs())
    except Exception:
        return None


_PEOPLE = re.compile(r"\b(facult\w*|teach\w*|staff|professors?|lecturers?)\b")
_ABOUT = re.compile(r"\b(rooms?|classrooms?|labs?|subjects?|sections?|class(es)?|clash\w*|hours?|"
                    r"periods?|free|who|whom|whose|how many|which|why)\b")


def first_message(state, typed):
    """The reply to the first message of a chat: a suggestion opens its own screen, a question about teachers, rooms or classes is
    for the model (None), and anything else shows the saved timetables."""
    words = typed.casefold()
    timetable = bool(re.search(r"\btime ?tables?\b", words))
    about = bool(_PEOPLE.search(words)) or bool(_ABOUT.search(words)) and not timetable
    if re.search(r"\bget started\b|\bdo i need\b", words):
        return start_screen(state, NEEDED)
    if re.search(r"\b(new|create|build)\b", words) and (timetable or not about):
        return start_screen(state)
    if about and saved_timetables():
        state["home"] = True
        return None
    return home_screen(state, drafts=bool(re.search(r"\bdrafts?\b", words)))


def home_screen(state, said="", drafts=False, branch=""):
    """The saved timetables; with `drafts` only those with changes not published yet, with `branch` only that branch's. With
    none saved: step 1."""
    from timetable_builder.agent.steps.step7 import not_saved
    rows = saved_timetables()
    bar = export_bar(rows or [])
    if not rows:
        why = ("I could not reach the saved timetables just now." if rows is None else "There are no saved timetables yet.")
        if state.get("step"):  # never throw away the work in this chat
            return reply(f"{said} {why}".strip())
        return fresh(state, f"👋 {why} Let's make a new one.")
    state["home"] = True
    if drafts:
        mine = [r for r in rows if r["draft"]]
        if mine:
            rows, said = mine, said or "✏️ These have changes that are not published yet."
        else:
            said = said or "No timetable has unpublished changes right now. Open any of these to start editing it."
    branches = sorted({r["branch"] for r in rows})
    branch = next((b for b in branches if b.casefold() == str(branch or "").strip().casefold()), "")
    if branch:
        rows = [r for r in rows if r["branch"] == branch]
        said = said or f"📅 Here are the {branch} timetables."
    note = "⚠️ Opening another timetable replaces the one in this chat. Save it as a draft first to keep it." if not_saved(state) else ""
    text = (said or "👋 Here are the saved timetables.") + " Press **Open** to see or change one, or **Create new timetable**."
    return reply(text, show(state, lambda sid: screens.home_panel(sid, rows, note, branches, branch, export=bar)))


def home_reply(state, name, context):
    if name in ("home_new", "home_fresh", "home_existing", "home_pick", "home_use"):
        return start_reply(state, name, context)
    if name == "home_list":
        return home_screen(state)
    if name == "home_teachers":
        from timetable_builder.agent.steps.people import teachers_screen
        return teachers_screen(state, branches=[context.get("branch")])
    if name == "home_export":
        from timetable_builder.agent.steps.export import home_export
        return home_export(state, context)
    if name == "home_back":
        from timetable_builder.agent.steps.router import step_screen
        return step_screen(state) if state.get("step") else home_screen(state)
    if name == "home_branch":
        return home_screen(state, branch=context.get("branch"))
    return open_timetable(state, context.get("key"))


def open_timetable(state, key):
    """Open one row of the list (`key`: "2026-27|1|1|CSE") on step 7, as step 1 does when its details match a saved version."""
    from timetable_builder.agent.steps.step7 import step7_screen
    said = load_key(state, key)
    return step7_screen(state, said) if said else home_screen(state, "That timetable could not be opened; it may have been changed or removed.")


def load_key(state, key):
    """Empty the session and fill it with the saved timetable `key`: the line to say, or "" when there is no such one (the
    session is then empty, or untouched when the key itself is not one)."""
    from timetable_builder.agent.steps.step7 import open_saved
    found = re.fullmatch(r"(\d{4}-\d{2})\|(\d)\|(\d)\|([^|]+)", str(key or ""))
    if not found:
        return ""
    clear(state)
    academic_year, year, semester, branch = found.groups()
    tools.set_scope(state, academic_year, year, semester, [branch], standard_times=False)
    save_all(state)
    said, opened = open_saved(state)
    if not opened:
        clear(state)
    return said if opened else ""


def clear(state):
    """Empty the session, so nothing of another timetable is mixed into the one opened or started now."""
    for key, value in tools.new_state().items():
        state[key] = value
    for key in _WORK + ("step",):
        if state.get(key) is not None:
            state[key] = None
