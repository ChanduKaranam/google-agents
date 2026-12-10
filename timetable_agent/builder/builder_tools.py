"""The tools of the builder agent (TB-10): one function for each step the coordinator can take.

Every tool takes the session `state` first, a plain JSON-friendly dict, and returns a plain dict with `"ok"`. A refused
step returns {"ok": False, "error": ...} so the agent can explain it; nothing here raises for a coordinator's mistake.
The tools keep no data of their own: change `state` and the next call sees it, and `save_progress` / `load_progress`
write it to a file. State is only ever replaced key by key (`state[key] = value`), which is how ADK saves a session.
No AI is asked here except through the `ask` and `see` functions the caller passes to `read_file`.

Stages: 0 collect data, 1 fill blocks (labs, then theory), 2 teachers and rooms, 3 doubts and approval, 4 finish.
A stage opens only after `approve_stage`; `go_back` reopens an earlier one and clears what came after.

ponytail: approving a stage approves the whole stage; approving single sections comes with the grid (TB-11). Reports and
publishing are not built (TB-12, TB-13), so `finish` says so. Who may use the tools is not checked here (TB-13).
"""
import copy
import json
import os
import tempfile

from builder import combine_inputs, doubts as doubt_module
from builder.fix_options import apply_option, auto_fix, suggest
from builder.image_reader import image_reader
from builder.input_router import convert_file
from builder.lab_placer import place_labs as _place_labs
from builder.room_placer import place_rooms
from builder.grid_view import grid_text, section_grid
from builder.reports import write_reports
from builder.section_edit import affected_sections, move_class as _move_class, redo_sections as _redo_sections
from builder.teacher_report import teacher_report
from builder.text_input_reader import text_reader
from builder.theory_placer import place_theory as _place_theory, types_and_limits
from builder.checker import check

STAGES = ["Collect data", "Fill blocks", "Teachers and rooms", "Doubts and approval", "Finish"]
_NEXT = ["Upload the files, then settle the conflicts and answer the doubts; approve when the data is complete.",
         "Place the labs, then the theory; approve when the grid looks right.",
         "Give the rooms and look at the teacher table; approve when it looks right.",
         "Fix what could not be placed; approve when nothing is left.",
         "Make the reports and publish (not built yet)."]


def new_state():
    return {"stage": 0, "inputs": combine_inputs.new_state(), "ignored": {}, "data": None, "lab_timetable": {}, "theory_timetable": {},
            "timetable": {}, "unplaced": [], "done": {"labs": False, "theory": False, "rooms": False}, "approved_sections": []}


def _error(message):
    return {"ok": False, "error": message}


def _stage_error(state, wanted):
    return _error(f"This step belongs to stage {wanted}; the session is at stage {state['stage']} ({STAGES[state['stage']]}).")


def _data(state):
    return state["data"] if state["data"] is not None else state["inputs"]["data"]


def _open(state):
    data = _data(state)
    return doubt_module.open_doubts(data, state["ignored"]) if data else []


def _types_limits(state):
    return types_and_limits(state["data"])


def status(state):
    """Where the session is: stage, name, what is missing (stage 0) and what to do next."""
    out = {"stage": state["stage"], "name": STAGES[state["stage"]], "next": _NEXT[state["stage"]], "done": dict(state["done"]),
           "unplaced": len(state["unplaced"]), "approved_sections": list(state["approved_sections"])}
    if state["stage"] == 0:
        out["missing"] = combine_inputs.checklist(state["inputs"])["missing"]
    return out


# --- stage 0 --------------------------------------------------------------------------------------------------------

def read_file(state, path, ask, see=None):
    """Read one file (any route) and merge it into the data collected so far. `ask(prompt)` is for files the program cannot
    read; `see(prompt, path)` for pictures and PDFs."""
    if state["stage"] != 0:
        return _stage_error(state, 0)
    if not os.path.isfile(path):
        return _error(f"file not found: {os.path.basename(str(path))}")
    readers = {"text": text_reader(ask)}
    if see is not None:
        readers.update(image=image_reader(see), pdf=image_reader(see))
    try:
        result = convert_file(path, ask, readers=readers)
    except Exception as error:  # a file we cannot read must not end the session
        return _error(f"could not read {os.path.basename(path)}: {error}")
    inputs = combine_inputs.add_input(state["inputs"], result["data"], os.path.basename(path))
    state["inputs"] = inputs
    report = inputs["inputs"][-1]
    return {"ok": True, "asked": result["asked"], "added": report["added"], "merged": report["merged"], "conflicts": report["conflicts"],
            "problems": result["problems"][:10], "notes": result["notes"][:10], "missing": combine_inputs.checklist(inputs)["missing"]}


def show_data(state):
    """What was read, the conflicts to settle, and the doubts: counts, and the next few questions."""
    found = _open(state)
    return {"ok": True, **{k: v for k, v in combine_inputs.checklist(state["inputs"]).items()}, "conflicts": state["inputs"]["conflicts"],
            "doubts": doubt_module.summary(found), "next_questions": doubt_module.next_questions(found)}


def resolve_conflict(state, sheet, who, key, value):
    """Settle a conflict between two files: the cell takes `value`."""
    if state["stage"] != 0:
        return _stage_error(state, 0)
    try:
        state["inputs"] = combine_inputs.resolve(state["inputs"], sheet, who, key, value)
    except KeyError as error:
        return _error(str(error))
    return {"ok": True, "conflicts": len(state["inputs"]["conflicts"])}


def answer_doubt(state, doubt_id, reply):
    """Answer one doubt: fill_column, set_cells, remove, merge, add_rows or ignore (with a reason)."""
    if state["stage"] != 0:
        return _stage_error(state, 0)
    doubt = next((d for d in _open(state) if d["id"] == doubt_id), None)
    if doubt is None:
        return _error(f"no open doubt {doubt_id}")
    try:
        result = doubt_module.answer(_data(state), doubt, reply)
    except (ValueError, KeyError) as error:
        return _error(str(error))
    state["inputs"] = {**state["inputs"], "data": result["data"]}
    state["ignored"] = {**state["ignored"], **result["ignored"]}
    return {"ok": True, "changed_cells": len(result["changed_cells"]), "removed_rows": len(result["removed_rows"]),
            "added_rows": len(result["added_rows"]), "remaining": len(_open(state))}


# --- stages 1 and 2 -------------------------------------------------------------------------------------------------

def place_labs(state, windows=None):
    """Place every section's labs. `windows` ([(start, end)]) limits the times a lab block may use."""
    if state["stage"] != 1:
        return _stage_error(state, 1)
    result = _place_labs(state["data"], windows=[tuple(w) for w in windows] if windows else None)
    state["lab_timetable"] = result["sections"]
    state["theory_timetable"] = {}
    state["timetable"] = result["sections"]
    state["unplaced"] = result["unplaced"]
    state["done"] = {"labs": True, "theory": False, "rooms": False}
    return {"ok": True, "placed": {code: len(s["classes"]) for code, s in result["sections"].items()}, "unplaced": len(result["unplaced"]),
            "problems": len(result["problems"])}


def place_theory(state):
    """Place theory and activities around the labs, with one teacher for each subject of a section."""
    if state["stage"] != 1:
        return _stage_error(state, 1)
    if not state["done"]["labs"]:
        return _error("Place the labs first, so theory can go around them.")
    result = _place_theory(state["data"], fixed=state["lab_timetable"])
    state["theory_timetable"] = result["sections"]
    state["timetable"] = result["sections"]
    state["unplaced"] = [u for u in state["unplaced"] if "batch" in u] + result["unplaced"]
    state["done"] = {**state["done"], "theory": True, "rooms": False}
    return {"ok": True, "unplaced": len(result["unplaced"]), "problems": len(result["problems"]),
            "placed": {code: len(s["classes"]) for code, s in result["sections"].items()}}


def assign_rooms(state):
    """Give every theory class a classroom."""
    if state["stage"] != 2:
        return _stage_error(state, 2)
    result = place_rooms(state["data"], state["theory_timetable"])
    state["timetable"] = {**state["theory_timetable"], **result["sections"]}
    state["unplaced"] = [u for u in state["unplaced"] if "day" not in u] + result["unplaced"]
    state["done"] = {**state["done"], "rooms": True}
    return {"ok": True, "homes": result["homes"], "unplaced": len(result["unplaced"]), "notes": result["notes"], "problems": len(result["problems"])}


def teacher_table(state):
    """One row for each teacher: hours against limits, what they teach, flags."""
    if state["stage"] < 1:
        return _stage_error(state, 1)
    report = teacher_report(state["data"], state["timetable"])
    return {"ok": True, "teachers": report["teachers"], "flagged": [t for t in report["teachers"] if t["flags"]],
            "without_classes": report["without_classes"], "without_teacher": report["without_teacher"]}


# --- stage 3 --------------------------------------------------------------------------------------------------------

def list_problems(state):
    """What could not be placed (numbered), what the clash checker finds, and which teachers are over a limit."""
    if state["stage"] < 1:
        return _stage_error(state, 1)
    types, limits = _types_limits(state)
    report = teacher_report(state["data"], state["timetable"])
    return {"ok": True, "unplaced": [{"number": n, **u} for n, u in enumerate(state["unplaced"], start=1)],
            "problems": check(state["timetable"], types, limits),
            "flags": [{"faculty_id": t["faculty_id"], **f} for t in report["teachers"] for f in t["flags"]]}


def _suggest(state, number):
    if state["stage"] < 1:
        return None, _stage_error(state, 1)
    if not isinstance(number, int) or not 1 <= number <= len(state["unplaced"]):
        return None, _error(f"there is no problem number {number}")
    item = state["unplaced"][number - 1]
    return (item, suggest(state["data"], state["timetable"], [item], state["approved_sections"])), None


def suggest_fixes(state, number):
    """Ranked, checked options for problem `number`; or what is missing when nothing works."""
    found, error = _suggest(state, number)
    if error:
        return error
    item, result = found
    [fix] = result["fixes"]
    return {"ok": True, "item": item, "needs": fix["needs"],
            "options": [{"number": n, **{k: v for k, v in o.items() if k != "id"}} for n, o in enumerate(fix["options"], start=1)]}


def apply_fix(state, number, option, confirmed=False):
    """Apply option `option` for problem `number`. A fix that asks first needs `confirmed=True`, after the coordinator says yes."""
    found, error = _suggest(state, number)
    if error:
        return error
    item, result = found
    options = result["fixes"][0]["options"]
    if not isinstance(option, int) or not 1 <= option <= len(options):
        return _error(f"there is no option number {option}")
    chosen = options[option - 1]
    if chosen["asks_first"] and not confirmed:
        return _error(f"This fix needs the coordinator's yes first ({chosen['why_ask']}). Ask them, then call again with confirmed=True.")
    done = apply_option(result, chosen["id"])
    _unapprove_changed(state, state["timetable"], done["timetable"])
    state["timetable"], state["data"] = done["timetable"], done["data"]
    state["unplaced"] = [u for u in state["unplaced"] if u is not item]
    return {"ok": True, "applied": chosen["summary"], "remaining": len(state["unplaced"]), "problems": len(done["problems"])}


def auto_fix_all(state):
    """Apply every fix that asks nothing; leave the rest for the coordinator."""
    if state["stage"] < 1:
        return _stage_error(state, 1)
    done = auto_fix(state["data"], state["timetable"], state["unplaced"], state["approved_sections"])
    state["timetable"], state["data"], state["unplaced"] = done["timetable"], done["data"], done["left"]
    return {"ok": True, "fixed": len(done["fixed"]), "left": len(done["left"])}


# --- the grid, approving single sections, changing and redoing (stage 3) -------------------------------------------------

def _unapprove_changed(state, before, after):
    """A section whose classes changed is no longer approved."""
    changed = {code for code in set(before) | set(after) if before.get(code, {}).get("classes") != after.get(code, {}).get("classes")}
    state["approved_sections"] = [s for s in state["approved_sections"] if s not in changed]


def show_grid(state, section):
    """One section's week as a coloured grid (data for a screen) and as a text table for the chat."""
    if state["stage"] < 1 or not state["timetable"]:
        return _error("There is no timetable to show yet; place the labs and theory first.")
    try:
        grid = section_grid(state["data"], state["timetable"], section, state["unplaced"])
    except KeyError:
        return _error(f"there is no section {section}")
    return {"ok": True, "grid": grid, "text": grid_text(grid)}


def approve_sections(state, sections=None):
    """Approve sections one by one (all when `sections` is empty). A section with something unplaced, a clash or a teacher over a limit is refused."""
    if state["stage"] != 3:
        return _stage_error(state, 3)
    known = sorted(state["timetable"])
    wanted = known if not sections else list(sections)
    types, limits = _types_limits(state)
    bad = {s for p in check(state["timetable"], types, limits) for s in p.get("sections", [])}
    over = {code for code in known if any(f["faculty_id"] in {t["facultyId"] for t in state["timetable"][code]["teaching"]}
                                          for f in list_problems(state)["flags"])}
    open_ = {u.get("section") for u in state["unplaced"]}
    approved, refused = [], {}
    for code in wanted:
        if code not in state["timetable"]:
            refused[code] = "no such section"
        elif code in open_:
            refused[code] = "something is still unplaced"
        elif code in bad:
            refused[code] = "it has a clash"
        elif code in over:
            refused[code] = "a teacher is over a limit"
        elif code not in state["approved_sections"]:
            approved.append(code)
    state["approved_sections"] = sorted(set(state["approved_sections"]) | set(approved))
    return {"ok": bool(approved) or not refused, "approved": sorted(state["approved_sections"]) if not sections else [c for c in wanted if c in state["approved_sections"]],
            "refused": refused}


def unapprove_sections(state, sections):
    """Take the approval back from sections."""
    if state["stage"] != 3:
        return _stage_error(state, 3)
    state["approved_sections"] = [s for s in state["approved_sections"] if s not in set(sections)]
    return {"ok": True, "approved": list(state["approved_sections"])}


def _asks(state, result, confirmed):
    if result["asks_first"] and not confirmed:
        return _error(f"This change needs the coordinator's yes first ({result['why_ask']}). Ask them, then call again with confirmed=True.")
    return None


def move_class(state, section, subject, from_day, from_start, to_day, to_start, confirmed=False):
    """Move one class to another time. A change to an approved section needs `confirmed=True` and takes the section's approval away."""
    if state["stage"] != 3:
        return _stage_error(state, 3)
    result = _move_class(state["data"], state["timetable"], section, subject, from_day, from_start, to_day, to_start, state["approved_sections"])
    if not result["ok"]:
        return result
    if (refusal := _asks(state, result, confirmed)):
        return refusal
    _unapprove_changed(state, state["timetable"], result["timetable"])
    state["timetable"] = result["timetable"]
    return {"ok": True, "applied": result["summary"], "approved": list(state["approved_sections"])}


def redo_sections(state, sections, confirmed=False):
    """Place the named sections again; the others stay. Redoing an approved section needs `confirmed=True` and takes its approval away."""
    if state["stage"] != 3:
        return _stage_error(state, 3)
    result = _redo_sections(state["data"], state["timetable"], sections, state["approved_sections"])
    if not result["ok"]:
        return result
    if (refusal := _asks(state, result, confirmed)):
        return refusal
    state["timetable"] = result["timetable"]
    state["unplaced"] = [u for u in state["unplaced"] if u.get("section") not in set(sections)] + result["unplaced"]
    state["approved_sections"] = [s for s in state["approved_sections"] if s not in set(sections)]
    return {"ok": True, "unplaced": len(result["unplaced"]), "problems": len(result["problems"]), "affected": affected_sections(state["timetable"], sections)}


# --- moving between stages ------------------------------------------------------------------------------------------

def approve_stage(state):
    """Approve the current stage and open the next, if its work is done."""
    stage = state["stage"]
    if stage == 0:
        missing = combine_inputs.checklist(state["inputs"])["missing"]
        blocks = [d for d in _open(state) if d["severity"] == "blocks"]
        if missing:
            return {"ok": False, "message": f"Still missing: {', '.join(missing)}."}
        if state["inputs"]["conflicts"]:
            return {"ok": False, "message": f"{len(state['inputs']['conflicts'])} conflicts between files are still to settle."}
        if blocks:
            return {"ok": False, "message": f"{len(blocks)} blocking doubts are still open."}
        state["data"] = copy.deepcopy(state["inputs"]["data"])
    elif stage == 1:
        if not (state["done"]["labs"] and state["done"]["theory"]):
            return {"ok": False, "message": "Place the labs and the theory first."}
    elif stage == 2:
        if not state["done"]["rooms"]:
            return {"ok": False, "message": "Give the rooms first."}
    elif stage == 3:
        problems = list_problems(state)
        if state["unplaced"] or problems["problems"] or problems["flags"]:
            return {"ok": False, "message": f"{len(state['unplaced'])} problems are still open."}
        waiting = [c for c in sorted(state["timetable"]) if c not in state["approved_sections"]]
        if waiting:
            return {"ok": False, "message": f"These sections are not approved yet: {', '.join(waiting)}."}
    else:
        return {"ok": False, "message": "This is the last stage."}
    state["stage"] = stage + 1
    return {"ok": True, "stage": stage + 1, "message": f"Stage {stage} approved. Now: {STAGES[stage + 1]}."}


def go_back(state, stage):
    """Reopen an earlier stage; what was built after it is cleared (the data is kept)."""
    if not isinstance(stage, int) or not 0 <= stage < state["stage"]:
        return _error(f"The session is at stage {state['stage']}; it can only go back to an earlier stage.")
    if stage == 0:
        state["data"] = None
    if stage < 3:
        state["approved_sections"] = []
    if stage <= 1:
        state["lab_timetable"], state["theory_timetable"], state["timetable"] = {}, {}, {}
        state["unplaced"], state["done"] = [], {"labs": False, "theory": False, "rooms": False}
    else:
        state["timetable"] = state["theory_timetable"]
        state["unplaced"] = [u for u in state["unplaced"] if "day" not in u]
        state["done"] = {**state["done"], "rooms": False}
    state["stage"] = stage
    return {"ok": True, "stage": stage, "name": STAGES[stage]}


def make_reports(state, kind, names=None, settings=None, out_dir=None):
    """Write class ("class"), master ("master", by programme) or faculty ("faculty") timetables to an Excel file; names=None means all.
    `settings` fills the header (school, department, academic_year, advisor, starts, ends). Says which sections are not approved yet."""
    if not state["timetable"]:
        return _error("There is no timetable yet; place the labs and theory first.")
    folder = out_dir or tempfile.mkdtemp(prefix="timetable_reports_")
    path = os.path.join(folder, f"{kind}_timetables.xlsx")
    try:
        write_reports(path, state["data"], state["timetable"], kind, names, settings)
    except KeyError as error:
        return _error(f"{error.args[0]} is not in the timetable or the data.")
    except ValueError:
        return _error(f"Unknown report {kind!r}; use class, master or faculty.")
    pending = [c for c in sorted(state["timetable"]) if c not in state["approved_sections"] and (kind != "class" or not names or c in names)]
    return {"ok": True, "path": path, "file": os.path.basename(path), "not_approved": pending}


def finish(state):
    """Make the reports and publish."""
    if state["stage"] != 4:
        return _stage_error(state, 4)
    return _error("Publishing is built in TB-13, so the timetable cannot be published yet. Reports can be made now with make_reports.")


def save_progress(state, path):
    """Write the session to a JSON file (for local runs)."""
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(dict(state), handle)


def load_progress(path):
    """The session saved by `save_progress`."""
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)
