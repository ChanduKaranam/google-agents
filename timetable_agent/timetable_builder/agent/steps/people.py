"""The other saved timetables, for the steps: their teachers and rooms are kept free while this one is placed and checked; a
teacher given by name is found among the saved ones; and the table of every teacher with what they teach (storage.term_use)."""
import re

from timetable_builder.agent.panel import reply, show
from timetable_builder.agent.state import data_of, save_all
from timetable_builder.agent.steps.common import flow_scope, sections_text
from timetable_builder.engine.data import combine_inputs
from timetable_builder.storage import term_use
from timetable_builder.ui import screens

NOT_CHECKED = "⚠️ I could not reach the other saved timetables just now, so clashes with other branches and years are not checked."


def _docs():
    from timetable_builder.storage import docs
    return docs.open_docs()


def saved(state=None, published=False):
    """The term's saved weeks and people (term_use.read) for the timetable in this chat, else the newest term; None when there is
    none or the database cannot be reached."""
    try:
        return term_use.read(_docs(), flow_scope(state) if state is not None and state.get("scope") else None, published)
    except Exception:
        return None


def reachable(state):
    try:
        term_use.read(_docs(), flow_scope(state))
        return True
    except Exception:
        return False


def others(state, published=False):
    """term_use.others for this chat's timetable, or None when no other branch or year of the term is saved."""
    book = saved(state, published)
    if not book:
        return None
    data, scope = data_of(state), flow_scope(state)
    grid = [r for r in data.get("time_grid") or [] if str(r.get("year") or "") == str(scope.get("year"))]
    rooms = [str(r.get("room")) for r in data.get("rooms") or []]
    key = repr((scope.get("year"), scope.get("semester"), sorted(map(str, scope["branches"])), [(r.get("start"), r.get("end"), r.get("working_days")) for r in grid], rooms))
    if book.get("_key") != key:  # asked many times while one class is moved
        book["_key"], book["_others"] = key, term_use.others(book, scope, grid, rooms)
    return book["_others"] if book["_others"]["weeks"] else None


def checked_line(state):
    """[the warning] when the other saved timetables could not be read, so teachers and rooms were not kept free of them; else nothing."""
    return [] if others(state) is not None or reachable(state) else [NOT_CHECKED]


# --- teachers given by name ----------------------------------------------------------------------------------------------

def new_ids(state, new):
    """Give teachers other IDs ({old: new}) everywhere this chat keeps them."""
    if not new:
        return
    faculty = data_of(state).get("faculty") or []
    state["inputs"] = combine_inputs.replace_kinds(state["inputs"], {"faculty": [
        {**f, "faculty_id": new.get(str(f.get("faculty_id")), f.get("faculty_id"))} for f in faculty]}, "saved teachers")
    state["teacher_timetable"] = {code: {**week, "teaching": [{**t, "facultyId": new.get(str(t["facultyId"]), t["facultyId"])} for t in
                                  week.get("teaching") or []]} for code, week in (state.get("teacher_timetable") or {}).items()} or None
    state["teacher_load"] = {new.get(str(t), t): v for t, v in (state.get("teacher_load") or {}).items()}
    state["edits"] = None  # undo would bring the old IDs back
    save_all(state)


def _filled(row, person):
    """A row of the list with what is saved about that teacher where the list says nothing."""
    out = {**row, "name": person["name"]}  # one spelling in every timetable
    if not str(out.get("department") or "").strip() or (out.get("source") or {}).get("file") == "step 6" and person["department"]:
        out["department"] = person["department"] or out.get("department") or ""
    if not out.get("theory_subjects") and not out.get("lab_subjects"):
        out["theory_subjects"], out["lab_subjects"] = list(person["theory_subjects"]), list(person["lab_subjects"])
    blank = out.get("taken_as_zero") or []
    for key in ("theory_hours", "lab_hours"):
        if key in blank and isinstance(person.get(key), (int, float)):
            out[key], blank = person[key], [k for k in blank if k != key]
    if "taken_as_zero" in out:
        out["taken_as_zero"] = blank
    return out


def link(state):
    """Find the list's teachers among the saved ones by name: they get their saved ID, and what the list leaves out (department,
    subjects, hours). Returns the questions to ask, one for each: {"name", "ids", "headline", "options"} (a choice of the saved
    teachers it may mean, and a new teacher)."""
    book = saved(state)
    faculty = data_of(state).get("faculty") or []
    if not book or not faculty:
        return []
    new, unsure = term_use.match(faculty, book, flow_scope(state))
    new_ids(state, new)
    known = {p["id"]: p for p in term_use.people(book)}
    waiting = {new.get(str(row["faculty_id"]), str(row["faculty_id"])) for row, _ in unsure}
    first_time = lambda f: (str(f.get("faculty_id")) in known and str(f.get("faculty_id")) not in waiting and not f.get("linked")  # noqa: E731
                            and term_use.plain(known[str(f["faculty_id"])]["name"]) == term_use.plain(f.get("name"))
                            and not f.get("new_person") and (f.get("source") or {}).get("file") != "database")
    rows = data_of(state)["faculty"]
    if any(map(first_time, rows)):  # once: what the coordinator empties later stays empty
        state["inputs"] = combine_inputs.replace_kinds(state["inputs"], {"faculty": [
            {**_filled(f, known[str(f["faculty_id"])]), "linked": True} if first_time(f) else f for f in rows]}, "saved teachers")
        save_all(state)
    who = lambda ids: " or ".join(f"{known[f]['name']} ({f}, {_places(known[f])})" for f in ids)  # noqa: E731
    return [{"name": row.get("name"), "ids": ids, "headline": f"Is {row.get('name')} the saved teacher {who(ids)}?",
             "options": [{"label": f"Yes: {known[i]['name']} ({i})", "value": f"same:{i}"} for i in ids] + [{"label": "No: a new teacher", "value": "new"}]}
            for row, ids in unsure]


def pending(state):
    """[(list row, [saved IDs it may mean])]: the questions link asked that are still open."""
    book = saved(state)
    faculty = data_of(state).get("faculty") or []
    return term_use.match(faculty, book, flow_scope(state))[1] if book and faculty else []


def same_teachers(state, answers, accept_all=False):
    """Several answers at once, each as same_teacher: ([done lines], [lines that did not work], open questions left). One that
    does not work never stops the others. `accept_all`: every open question with only one saved teacher it may mean is answered
    yes; a question with two possible people stays for the coordinator (the program cannot know which)."""
    done, failed = [], []

    def one(name, saved_id):
        message, ok = same_teacher(state, name, saved_id)
        (done if ok else failed).append(message)

    for answer in answers or []:
        one(str((answer or {}).get("name") or ""), str((answer or {}).get("saved_id") or ""))
    if accept_all:
        for row, ids in pending(state):
            if len(ids) == 1:
                one(str(row.get("name") or ""), ids[0])
    return done, failed, len(pending(state))


def same_teacher(state, name, saved_id):
    """The coordinator's answer to link's question: the list's `name` is the saved teacher `saved_id`, or a new one (""). (message, ok)."""
    from timetable_builder.engine.scheduling.teacher_placer import find_teacher
    faculty = [dict(f) for f in data_of(state).get("faculty") or []]
    row = find_teacher(faculty, name) or next((f for f in faculty if term_use.plain(f.get("name")) == term_use.plain(name)), None)
    if row is None:
        return f"{name} is not in the faculty list", False
    if not saved_id:
        row["new_person"] = True
        state["inputs"] = combine_inputs.replace_kinds(state["inputs"], {"faculty": faculty}, "step 6")
        save_all(state)
        return f"{row['name']} is a new teacher", True
    book = saved(state)
    person = next((p for p in term_use.people(book) if p["id"].casefold() == str(saved_id).strip().casefold()), None) if book else None
    if person is None:
        return f"{saved_id} is not a saved teacher", False
    if any(str(f.get("faculty_id")) == person["id"] and f is not row for f in faculty):
        return f"{person['id']} is already in the list", False
    old = str(row["faculty_id"])
    row.update({**_filled(row, person), "name": person["name"], "linked": True})
    row.pop("new_person", None)
    state["inputs"] = combine_inputs.replace_kinds(state["inputs"], {"faculty": faculty}, "step 6")
    new_ids(state, {old: person["id"]})
    save_all(state)
    return f"{person['name']} is the saved teacher {person['id']}", True


def saved_rows(state):
    """The saved teachers that are not in this chat's list, as rows of it: anyone can be named when asked who teaches a subject."""
    book = saved(state)
    if not book:
        return []
    have = {str(f.get("faculty_id")) for f in data_of(state).get("faculty") or []}
    rows = []
    for p in term_use.people(book):
        if p["id"] not in have and not p["group"]:
            hours = {k: p[k] if isinstance(p.get(k), (int, float)) else 0 for k in ("theory_hours", "lab_hours")}
            rows.append({"faculty_id": p["id"], "name": p["name"], "department": p["department"], "theory_subjects": [], "lab_subjects": [], **hours, "linked": True,
                         "taken_as_zero": [k for k in hours if not isinstance(p.get(k), (int, float))],
                         "source": {"file": "saved teachers", "sheet": None, "row": None}})
    return rows


def add_row(state, row):
    """Put a saved teacher (one of saved_rows) into this chat's list."""
    faculty = data_of(state).get("faculty") or []
    if not any(str(f.get("faculty_id")) == str(row["faculty_id"]) for f in faculty):
        state["inputs"] = combine_inputs.replace_kinds(state["inputs"], {"faculty": faculty + [row]}, "step 6")
        save_all(state)


def elsewhere(state):
    """{faculty ID: (periods, "CSE Year 1, CSE Year 2")} they teach in the other saved timetables."""
    found, book = others(state), saved(state)
    if not found or not book:
        return {}
    where = {}
    for code in found["weeks"]:
        section = book["sections"][code]
        for t in section["teaching"]:
            where.setdefault(str(t["facultyId"]), set()).add((section["programme"], section["year"]))
    return {fid: (v["theory"] + v["lab"], ", ".join(f"{b} Year {y}" for b, y in sorted(where.get(fid, ())))) for fid, v in found["load"].items()}


# --- every teacher and what they teach -------------------------------------------------------------------------------------

def _places(person):
    return ", ".join(f"{b} Year {y}" for b, y, _ in person["where"]) or "no classes"


def find_people(book, branches=(), year=0, name="", order=""):
    """The saved teachers who teach in ALL of `branches` (and that year), with `name` in their name, ID or subjects; `order` "fewest" turns
    the list round."""
    wanted = [str(b).strip().casefold() for b in branches or [] if str(b).strip()]
    words = term_use.plain(name)
    found = []
    for p in term_use.people(book):
        here = {b.casefold() for b, y, _ in p["where"] if not year or str(y) == str(year)}
        if (wanted and not set(wanted) <= here) or (year and not here) or (words and words not in term_use.plain(" ".join([p["id"], p["name"], "|", *p["subjects"]]))):
            continue
        found.append(p)
    return sorted(found, key=lambda p: (p["total"], p["id"])) if order == "fewest" else found


def _first(found, order):
    """The answer itself, in words: the first few names with their periods a week."""
    none = sum(not p["total"] for p in found)
    if order == "fewest" and none > 5:
        return f" {none} of them have no teaching periods (for example, only meetings)."
    if not found:
        return ""
    few = found if len(found) <= 5 else found[:3]
    return (" " if len(few) == len(found) else f" The {'fewest' if order == 'fewest' else 'busiest'}: ") + ", ".join(f"{p['name']} ({p['total']})" for p in few) + "."


def teachers_screen(state, said="", branches=(), year=0, name="", order=""):
    """Every teacher of the saved timetables, where they teach and their periods a week; with the filters that were asked for."""
    book = saved(state)
    if not book:
        why = "I could not read the saved timetables just now, or none is saved yet, so there are no teachers to show."
        return reply(f"{said} {why}".strip())
    state["home"] = True
    every = sorted({s["programme"] for s in book["sections"].values()})
    branches = [b for b in every if b.casefold() in {str(x).strip().casefold() for x in branches or []}]
    found = find_people(book, branches, year, name, order)
    n = len(found)
    about = (f" who teach in {' and '.join(branches)}" if branches else "") + (f" in Year {year}" if year else "") + (f" for \"{name}\"" if name else "")
    text = said or f"👩‍🏫 {n} teacher{'s' if n != 1 else ''}{about}, {'fewest' if order == 'fewest' else 'most'} periods first." + _first(found, order)
    weeks = ", ".join(f"Year {y} has {n}" for y, n in sorted(book["week"].items()) if n)
    lines = [f"Occupied periods are counted from all the saved timetables of {book['academic_year']}. Total periods are the periods in a week: {weeks}."]
    return reply(text, show(state, lambda sid: screens.teachers_panel(sid, found, every, branches[0] if len(branches) == 1 else "", text, lines, back=bool(state.get("step"))), whole=True))
