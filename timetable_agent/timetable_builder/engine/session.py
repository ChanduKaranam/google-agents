"""The coordinator's session as plain functions: the data collected so far, its doubts, and the setup (scope, sections, pasted
tables), plus the Excel reports.

Every function takes the session `state` first, a plain JSON-friendly dict, and returns a plain dict with `"ok"`. A refused
request returns {"ok": False, "error": ...} so the agent can explain it; nothing here raises for a coordinator's mistake.
State is only ever replaced key by key (`state[key] = value`), which is how ADK saves a session. No AI is asked here except
through the `ask` and `see` functions the caller passes to `read_file`.
"""
import os
import re
import tempfile

from timetable_builder.engine.data import combine_inputs
from timetable_builder.engine.data import doubt_words
from timetable_builder.engine.data import doubts as doubt_module
from timetable_builder.engine.data import setup
from timetable_builder.engine.data.data_format import SHEETS
from timetable_builder.engine.data.review_file import is_review_file, write_review_file
from timetable_builder.engine.reading.file_profiler import profile
from timetable_builder.engine.reading.image_reader import image_reader
from timetable_builder.engine.reading.input_router import convert_file
from timetable_builder.engine.reading.reading_helpers import branch_name, clean_value
from timetable_builder.engine.reading.text_input_reader import text_reader
from timetable_builder.engine.reports.excel_reports import write_reports


def new_state():
    """A new session: no scope, no data. `ignored` holds the doubts the coordinator chose to skip."""
    return {"scope": {}, "inputs": combine_inputs.new_state(), "ignored": {}}


def _error(message):
    return {"ok": False, "error": message}


def _data(state):
    return state["inputs"]["data"]


def _open(state):
    data = _data(state)
    return doubt_module.open_doubts(data, state["ignored"]) if data else []


def status(state):
    """What is still missing and the checklist by branch."""
    return {"missing": combine_inputs.checklist(state["inputs"])["missing"], "checklist": checklist_text(state)}


# --- reading files and settling doubts ----------------------------------------------------------------------------

def read_file(state, path, ask, see=None):
    """Read one file (any route) and merge it into the data collected so far. `ask(prompt)` is for files the program cannot
    read; `see(prompt, path)` for pictures and PDFs."""
    if not os.path.isfile(path):
        return _error(f"file not found: {os.path.basename(str(path))}")
    readers = {"text": text_reader(ask)}
    if see is not None:
        readers.update(image=image_reader(see), pdf=image_reader(see))
    try:
        result = convert_file(path, ask, readers=readers)
    except Exception as error:  # a file we cannot read must not end the session
        return _error(f"could not read {os.path.basename(path)}: {error}")
    review = is_review_file([s["name"] for s in profile(path)["sheets"]])
    _drop_standard_times(state, result["data"])
    if review:  # the coordinator's corrected review file: its sheets are the whole truth for those kinds
        inputs = combine_inputs.replace_kinds(state["inputs"], {k: v for k, v in result["data"].items() if v}, os.path.basename(path))
    else:
        inputs = combine_inputs.add_input(state["inputs"], result["data"], os.path.basename(path))
    state["inputs"] = inputs
    report = inputs["inputs"][-1]
    return {"ok": True, "review_file": review, "asked": result["asked"], "added": report["added"], "merged": report["merged"], "conflicts": report["conflicts"],
            "problems": result["problems"][:10], "notes": result["notes"][:10], "missing": combine_inputs.checklist(inputs)["missing"]}


def show_data(state):
    """What was read, the conflicts to settle, and the doubts in ONE list with a suggestion each: the must-answer ones first,
    the smaller checks once those are settled. `show_this` is the message for the coordinator; `items` numbers the list."""
    found = _open(state)
    if any(d["check"] == "blank_column" and d["sheet"] == "subjects" and d.get("key") == "semester" for d in found):
        found = [d for d in found if d["check"] != "section_without_subjects"]  # they follow from the blank semesters; wait for those
    blocks = [d for d in found if d["severity"] == "blocks"]
    group = blocks or found
    title = "things to settle before building" if blocks else "smaller checks (they do not stop the build)"
    text, items = doubt_words.doubt_list(_data(state), group, state.get("scope"), title) if group else ("No doubts are open.", [])
    return {"ok": True, **{k: v for k, v in combine_inputs.checklist(state["inputs"]).items()}, "conflicts": state["inputs"]["conflicts"],
            "doubts": doubt_module.summary(found), "next_questions": group, "show_this": text, "items": items}


def doubt_details(state, doubt_id, number=None):
    """Every row of one doubt, with file, sheet, row, why it matters and the suggestion."""
    doubt = find_doubt(state, doubt_id)
    if doubt is None:
        return _error("That item is already settled.")
    return {"ok": True, "show_this": doubt_words.card(_data(state), doubt, number, state.get("scope"))}


_SKIP_WORDS = {"skip", "ignore", "later", "leave"}
_OK_WORDS = {"ok", "okay", "yes", "accept", "fine", "agree", "suggestion", "suggested"}


def read_list_reply(items, text):
    """The coordinator's one-message reply to a doubt list, read by the program: {number: reply} for every item it settles,
    and `unclear` for parts it could not read (for the agent to ask about). "ok" takes every suggestion; "2: 25" sets a value;
    "3: skip" skips; numbers not named take the suggestion when the reply named some numbers or said ok."""
    by_number = {str(i["number"]): i for i in items}
    chosen, unclear = {}, []
    lowered = str(text or "").lower()
    parts = [p.strip() for p in re.split(r"[,;\n]+", lowered) if p.strip()]
    named = False
    for part in parts:
        found = re.match(r"^(?:#|item\s*)?(\d+)\s*[:=.)\-]\s*(.+)$", part)
        if not found or found[1] not in by_number:
            continue
        named, number, said = True, found[1], found[2].strip().rstrip(".!")
        item = by_number[number]
        if set(re.findall(r"[a-z]+", said)) & _SKIP_WORDS:
            chosen[number] = doubt_words.SKIP
        elif set(re.findall(r"[a-z]+", said)) & _OK_WORDS and item["suggestion"]:
            chosen[number] = item["suggestion"]
        elif re.fullmatch(r"-?\d+(\.\d+)?", said):
            value = float(said) if "." in said else int(said)
            chosen[number] = {"type": "fill_column", "value": value}
        else:
            unclear.append({"number": int(number), "said": said})
    accept_rest = named or bool(set(re.findall(r"[a-z]+", lowered)) & _OK_WORDS)
    if accept_rest:
        for number, item in by_number.items():
            if number not in chosen and item["suggestion"] and number not in {str(u["number"]) for u in unclear}:
                chosen[number] = item["suggestion"]
    return {"chosen": chosen, "unclear": unclear, "understood": bool(chosen or unclear)}


def answer_list(state, items, text):
    """Apply the coordinator's one-message reply to a doubt list. Says what was done for each item and what was unclear."""
    read = read_list_reply(items, text)
    if not read["understood"]:
        return _error("The reply did not answer the list. Ask: reply ok to accept the suggestions, or for example 1: 25, 3: skip.")
    by_number = {str(i["number"]): i for i in items}
    done, failed = [], []
    for number in sorted(read["chosen"], key=int):
        reply, doubt_id = read["chosen"][number], by_number[number]["id"]
        what = describe_answer(state, doubt_id, reply)
        if what is None:
            done.append({"number": int(number), "what": "already settled by another answer"})
            continue
        result = answer_doubt(state, doubt_id, {**reply, "reason": reply.get("reason") or "settled from the doubt list"}
                              if reply["type"] == "ignore" else reply)
        (done if result.get("ok") else failed).append({"number": int(number), "what": what, **({} if result.get("ok") else
                                                       {"why": result.get("error")})})
    return {"ok": True, "done": done, "failed": failed, "unclear": read["unclear"], "remaining": len(_open(state)),
            "checklist": checklist_text(state)}


REVIEW_NAME = "Timetable data - review.xlsx"


def make_review_file(state, out_dir=None):
    """All the data in one editable Excel file, problems coloured red (must fix) or yellow (check) with a remark each."""
    path = os.path.join(out_dir or tempfile.mkdtemp(prefix="timetable_review_"), REVIEW_NAME)
    missing = combine_inputs.checklist(state["inputs"])["missing"]
    made = write_review_file(path, _data(state), _open(state), state.get("scope"), missing)
    return {"ok": True, "path": path, "file": REVIEW_NAME, "red": made["red"], "yellow": made["yellow"], "sheets": made["sheets"],
            "missing": missing}


def find_doubt(state, doubt_id):
    return next((d for d in _open(state) if d["id"] == doubt_id), None)


def describe_answer(state, doubt_id, reply):
    """What answering `doubt_id` with `reply` would change, in one plain sentence (None if there is no such doubt)."""
    doubt = find_doubt(state, doubt_id)
    return doubt_words.describe(_data(state), doubt, reply) if doubt else None


# --- the coordinator's setup: scope, sections, pasted tables, the checklist by branch ----------------------------------

def _doubts_by_branch(state):
    data, counts = _data(state), {}
    for d in _open(state):
        for n in d["rows"]:
            rows = data.get(d["sheet"]) or []
            branch = rows[n - 1].get("programme") if 1 <= n <= len(rows) else None
            if branch:
                counts[branch] = counts.get(branch, 0) + 1
                break
    return counts


def branch_check(state):
    return setup.branch_checklist(_data(state), state.get("scope") or {}, _doubts_by_branch(state))


def checklist_text(state):
    check = branch_check(state)
    found = _open(state)
    blocks = sum(1 for d in found if d["severity"] == "blocks")
    if check["next"] == "done" and found:
        check["next"] = f"answer the doubts ({blocks} must be answered)" if blocks else "look at the doubts, then approve"
    text = setup.checklist_text(check)
    faculty = _data(state).get("faculty") or []
    zero = {k: sum(1 for r in faculty if k in (r.get(combine_inputs.TAKEN_AS_ZERO) or [])) for k in ("theory_hours", "lab_hours")}
    if any(zero.values()):
        parts = [f"{zero['theory_hours']} teachers with no theory hours will teach no theory" if zero["theory_hours"] else "",
                 f"{zero['lab_hours']} with no lab hours will teach no labs" if zero["lab_hours"] else ""]
        text += "\n**Taken as 0:** " + "; ".join(p for p in parts if p) + " (tell me if any of them should)."
    if found:
        text += f"\n**Doubts:** {len(found)} to answer ({blocks} must be answered before building)."
    return text


def show_checklist(state):
    """What is given and what is still needed, branch by branch, worked out from the data actually loaded."""
    text = checklist_text(state)
    return {"ok": True, "next": text.split("**Next:** ")[1].split("\n")[0], "text": text}


STANDARD_TIMES = "university period times"


def _drop_standard_times(state, part):
    """Period times the coordinator gives replace the standard ones added with the scope, for the same years (no conflict)."""
    years = {int(r.get("year") or 0) for r in part.get("time_grid") or []}
    grid = _data(state).get("time_grid") or []
    keep = [r for r in grid if not ((r.get("source") or {}).get("file") == STANDARD_TIMES and int(r.get("year") or 0) in years)]
    if len(keep) != len(grid):
        state["inputs"] = {**state["inputs"], "data": {**state["inputs"]["data"], "time_grid": keep}}


def set_scope(state, academic_year, year, semester, branches=None, cycle="", standard_times=True):
    """What timetable this is: academic year, year of study, semester, branches (and the cycle in 1st year). Adds the
    university's period times for that year when none were given, unless `standard_times` is False (the 5-step flow asks
    for the times in step 2)."""
    try:
        year, semester = int(year), int(semester)
    except (TypeError, ValueError):
        return _error("year and semester must be numbers")
    names = [branch_name(str(b).strip().upper()) for b in branches or [] if str(b).strip()]
    state["scope"] = {"academic_year": str(academic_year).strip(), "year": year, "semester": semester, "branches": names,
                      "cycle": str(cycle or "").strip()}
    added = []
    if standard_times and not any(int(r.get("year") or 0) == year for r in _data(state).get("time_grid") or []):
        added = [{**r, "source": {"file": STANDARD_TIMES, "sheet": None, "row": None}} for r in setup.standard_time_grid(year)]
        state["inputs"] = combine_inputs.add_input(state["inputs"], {"time_grid": added}, STANDARD_TIMES)
    return {"ok": True, "scope": state["scope"], "period_times_added": [f"{r['period']} {r['start']}-{r['end']}" for r in added],
            "checklist": checklist_text(state)}


def add_sections(state, branch, count, students, lab_batches=2):
    """Make `count` sections of `branch` for the scope's year and semester, named as the university does (1CSE01...)."""
    scope = state.get("scope") or {}
    if not (scope.get("year") and scope.get("semester")):
        return _error("Set the scope first: which year of study and semester.")
    try:
        rows = setup.make_sections(scope["year"], scope["semester"], str(branch).strip().upper(), int(count), int(students),
                                   int(lab_batches), scope.get("cycle", ""))
    except (TypeError, ValueError):
        return _error("count, students and lab batches must be numbers")
    have = {r.get("section") for r in _data(state).get("sections") or []}
    new = [r for r in rows if r["section"] not in have]
    for r in new:
        r["source"] = {"file": "typed in chat", "sheet": None, "row": None}
    if new:
        state["inputs"] = combine_inputs.add_input(state["inputs"], {"sections": new}, "typed in chat")
    return {"ok": True, "added": [r["section"] for r in new], "already_there": sorted(have & {r["section"] for r in rows}),
            "checklist": checklist_text(state)}


def _split(line):
    if "\t" in line:
        return [c.strip() for c in line.split("\t")]
    if "|" in line:
        return [c.strip() for c in line.strip().strip("|").split("|")]
    if "," in line:
        return [c.strip() for c in line.split(",")]
    return [c.strip() for c in re.split(r"\s{2,}|\s", line.strip())]


def _number(text):
    return int(text) if re.fullmatch(r"-?(0|[1-9]\d*)", text) else float(text) if re.fullmatch(r"-?\d+\.\d+", text) else text


def parse_table(text):
    """A table typed or pasted in chat: [header cells, row cells...]. Tabs, | pipes, commas or spaces between cells; blank and
    divider lines (|---|) are dropped."""
    rows = []
    for line in str(text or "").splitlines():
        if not line.strip() or re.fullmatch(r"[\s|:\-]+", line):
            continue
        rows.append(_split(line))
    return rows


def add_table(state, kind, text, name="pasted in chat"):
    """Load a table pasted in chat as `kind` (faculty, subjects, sections, rooms, labs, time_grid). Its first row must name
    the columns with our keys; sections get 2 lab batches when the table has none."""
    if kind not in SHEETS:
        return _error(f"unknown kind {kind!r}; one of {', '.join(SHEETS)}")
    keys = {k for k, _ in SHEETS[kind]}
    rows = parse_table(text)
    start = next((i for i, row in enumerate(rows) if {h.strip().lower().replace(" ", "_") for h in row} & keys), 0)
    rows = rows[start:]  # words before the table ("Here are the rooms:") are not its header
    if len(rows) < 2:
        return _error("No table found in the message: give a header row and at least one row.")
    header = [h.strip().lower().replace(" ", "_") for h in rows[0]]
    known = [h for h in header if h in keys]
    if not known:
        return {"ok": False, "error": f"The table's columns do not match {kind}. Columns needed: {', '.join(k for k, n in SHEETS[kind] if n)}."}
    found = []
    for n, cells in enumerate(rows[1:], start=2):
        item = {}
        for key, cell in zip(header, cells):
            if key in keys and cell != "":
                value = clean_value(kind, key, _number(cell))
                if value is not None:
                    item[key] = value
        if item:
            if kind == "sections":
                item.setdefault("lab_batches", 2)
            item["source"] = {"file": name, "sheet": kind, "row": n}
            found.append(item)
    if not found:
        return _error("The table has a header but no rows.")
    _drop_standard_times(state, {kind: found})
    state["inputs"] = combine_inputs.add_input(state["inputs"], {kind: found}, name)
    report = state["inputs"]["inputs"][-1]
    return {"ok": True, "kind": kind, "added": report["added"], "merged": report["merged"],
            "columns_not_used": [h for h in header if h and h not in keys], "checklist": checklist_text(state)}


def resolve_conflict(state, sheet, who, key, value):
    """Settle a conflict between two files: the cell takes `value`."""
    try:
        state["inputs"] = combine_inputs.resolve(state["inputs"], sheet, who, key, value)
    except KeyError as error:
        return _error(str(error))
    return {"ok": True, "conflicts": len(state["inputs"]["conflicts"])}


def answer_doubt(state, doubt_id, reply):
    """Answer one doubt: fill_column, set_cells, remove, merge, add_rows or ignore (with a reason)."""
    doubt = find_doubt(state, doubt_id)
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


# --- reports --------------------------------------------------------------------------------------------------------

def make_reports(state, timetable, kind, names=None, settings=None, out_dir=None):
    """Write class ("class"), master ("master", by programme) or faculty ("faculty") timetables of `timetable` to an Excel
    file; names=None means all. `settings` fills the header (school, department, academic_year, advisor, starts, ends)."""
    if not timetable:
        return _error("There is no timetable yet; finish step 4 (subjects) first.")
    folder = out_dir or tempfile.mkdtemp(prefix="timetable_reports_")
    path = os.path.join(folder, f"{kind}_timetables.xlsx")
    try:
        write_reports(path, _data(state), timetable, kind, names, settings)
    except KeyError as error:
        return _error(f"{error.args[0]} is not in the timetable or the data.")
    except ValueError:
        return _error(f"Unknown report {kind!r}; use class, master or faculty.")
    return {"ok": True, "path": path, "file": os.path.basename(path)}
