"""Screens in the Gemini Enterprise chat (A2UI v0.9 with Gemini Enterprise's own catalog), built by the program from the saved
data: the AI never draws them, so no number can change on the way. No ADK and no I/O here.

- The data sheet: a Canvas (Gemini Enterprise's side panel beside the chat) holding our spreadsheet page (ui/sheet_page.py)
  in an IFrameSrcdoc. Its Save sends the changed cells back as a `save_data` action.
- Choice buttons: one per numbered choice; a press sends the choice's words back, as if the coordinator had typed them.
"""
import json
import re

from timetable_builder.engine.data.data_format import SHEETS
from timetable_builder.engine.reading.reading_helpers import branch_name

MIME = "application/json+a2ui"
VERSION = "v0.9"
CATALOG = "https://www.gstatic.com/vertexaisearch/a2ui/v0_9/gemini_enterprise_composite_catalog.json"
EXTENSION = "https://a2ui.org/a2a-extension/a2ui/v0.9"  # the A2A extension the server announces (deploy/main.py)


def _msg(kind, body):
    return {"version": VERSION, kind: body}


def choice_buttons(surface_id, options):
    """[A2UI messages] for numbered choices: one button each, sending the option's words back."""
    comps, ids = [], []
    for i, option in enumerate(options, start=1):
        label = re.sub(r"\*+", "", option).replace("(suggested)", "").strip()
        comps.append({"id": f"{surface_id}-{i}-t", "component": "Text", "text": label})
        comps.append({"id": f"{surface_id}-{i}", "component": "Button", "child": f"{surface_id}-{i}-t",
                      "variant": "primary" if i == 1 else "default",
                      "action": {"event": {"name": "say", "context": {"text": label, "prompt": label}}}})
        ids.append(f"{surface_id}-{i}")
    comps.insert(0, {"id": "root", "component": "Column", "children": ids})
    return [_msg("createSurface", {"surfaceId": surface_id, "catalogId": CATALOG}),
            _msg("updateComponents", {"surfaceId": surface_id, "components": comps})]


# --- the way back ----------------------------------------------------------------------------------------------------

def _value(old, text):
    text = (text or "").strip()
    if text == "":
        return None
    if isinstance(old, (list, tuple)):
        return [p.strip() for p in re.split(r"[,;\n]", text) if p.strip()]
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if re.fullmatch(r"-?\d+\.\d+", text):
        return float(text)
    return text


def _shown(value):
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    return "" if value is None else str(value)


def save_edits(data, sheet, edits):
    """(new rows for `sheet`, number of changed cells). edits: {row number: {key: text}}. Only existing rows and known columns."""
    rows = [dict(r) for r in data.get(sheet) or []]
    keys = {k for k, _ in SHEETS[sheet]}
    changed = 0
    for n, values in edits.items():
        if not 1 <= n <= len(rows):
            continue
        row = rows[n - 1]
        for key, text in values.items():
            if key not in keys:
                continue
            new = _value(row.get(key), text)
            if _shown(new) != _shown(row.get(key)):
                row[key] = new
                changed += 1
    return rows, changed


def _action_of(payload):
    """{name, context} from a client message: v0.9 {"version", "action": {name, context}} or v0.8 {"userAction": {...}}.
    An iframe's postMessage may carry its values as `data` instead of `context`."""
    if not isinstance(payload, dict):
        return None
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    action = data.get("action") if isinstance(data.get("action"), dict) else data.get("userAction")
    if not isinstance(action, dict) or not action.get("name"):
        return None
    context = action.get("context") if isinstance(action.get("context"), dict) else {}
    if isinstance(action.get("data"), dict):
        context = {**action["data"], **context}
    return {"name": str(action["name"]), "context": context}


def user_action(parts):
    """The button or sheet action sent with this message, or None. It reaches ADK as an inline text/plain blob holding the
    A2A DataPart between <a2a_datapart_json> tags."""
    for part in parts or []:
        blob = getattr(part, "inline_data", None)
        raw = (blob.data or b"").decode("utf-8", "replace") if blob is not None and blob.data else ""
        found = re.search(r"<a2a_datapart_json>(.*)</a2a_datapart_json>", raw, re.S)
        if not found:
            continue
        try:
            action = _action_of(json.loads(found[1]))
        except ValueError:
            continue
        if action:
            return action
    return None


def is_action_part(part):
    blob = getattr(part, "inline_data", None)
    return blob is not None and bool(blob.data) and blob.data.lstrip().startswith(b"<a2a_datapart_json>")


# --- the data in the side panel: Gemini Enterprise's own table, and a form for one row ---------------------------------

_MARK = {"red": "🟥", "yellow": "🟨"}


def line(n):
    """The line a data row is on in the review Excel file (headings on lines 1 and 2), so the panel and the file agree."""
    return n + 2


def _cell(text, mark):
    """A cell as the Excel file shows it, with its colour as a square in front: 🟥 must fix, 🟨 please check."""
    if not mark:
        return text
    return f"{_MARK[mark[0]]} {text}" if text else f"{_MARK[mark[0]]} missing"


def data_panel(surface_id, page, note="", editable=False):
    """[A2UI messages]: the side panel as a copy of the review Excel file. One tab per sheet, every column in the file's order
    with the file's headings (* = required), every row in file order, a red or yellow square in each marked cell, and the Remark
    column saying what to change. `page` is sheet_page.page_data(..., every_column=True). With `editable`, an Edit button per row."""
    comps, tabs = [], []
    for sheet in page["sheets"]:
        key = sheet["key"]
        table_rows = []
        for r in sheet["rows"]:
            row = {"n": str(line(r["n"])), "remark": r["remark"] or ""}  # the line number in the Excel file (data starts on line 3)
            row.update({k: _cell(v, r["marks"].get(k)) for k, v in r["cells"].items()})
            table_rows.append(row)
        columns = [{"header": "Row", "field": "n"}] + \
                  [{"header": c["label"] + (" *" if c["needed"] else ""), "field": c["key"]} for c in sheet["cols"]] + \
                  [{"header": "Remark — what to change", "field": "remark"}]
        if editable:
            columns.insert(0, {"header": "", "field": "edit", "actions": [{"label": "Edit", "leadingIcon": "edit", "action": {"event": {
                "name": "edit_row", "context": {"sheet": key, "row": "$row.n", "prompt": f"Edit {sheet['title'].lower()} row $row.n"}}}}]})
        table = f"{surface_id}-{key}"
        comps.append({"id": table, "component": "DataTable", "columns": columns, "rows": table_rows, "searchable": True,
                      "searchPlaceholder": "Search"})
        marks = " · ".join(x for x in (sheet["red"] and f"🟥 {sheet['red']}", sheet["yellow"] and f"🟨 {sheet['yellow']}") if x)
        tabs.append({"title": sheet["title"] + (f" ({marks})" if marks else " ✅"), "child": table})
    red = sum(s["red"] for s in page["sheets"])
    yellow = sum(s["yellow"] for s in page["sheets"])
    summary = (f"🟥 {red} must fix · 🟨 {yellow} please check. The Remark column says what to change." if red or yellow
               else "✅ No problems found.")
    head = [f"{surface_id}-note"] if note else []
    if note:
        comps.append({"id": f"{surface_id}-note", "component": "Text", "text": note})
    comps += [{"id": f"{surface_id}-sum", "component": "Text", "text": summary},
              {"id": f"{surface_id}-tabs", "component": "Tabs", "tabs": tabs},
              {"id": f"{surface_id}-col", "component": "Column", "children": head + [f"{surface_id}-sum", f"{surface_id}-tabs"]},
              {"id": "root", "component": "Canvas", "cardTitle": "Timetable data", "cardDescription": summary, "cardIcon": "table_chart",
               "autoOpen": True, "children": [f"{surface_id}-col"]}]
    return [_msg("createSurface", {"surfaceId": surface_id, "catalogId": CATALOG}),
            _msg("updateComponents", {"surfaceId": surface_id, "components": comps})]


def edit_form(surface_id, sheet, row):
    """[A2UI messages]: one row as a form in the side panel: a labelled box per column (problems written under the title),
    Save and Back. Save sends every box's value; the program keeps what changed. `sheet` and `row` come from page_data."""
    comps, body, model = [], [], {}
    title = f"{sheet['title']} — row {line(row['n'])}"
    comps.append({"id": f"{surface_id}-title", "component": "Text", "text": title, "variant": "h3"})
    body.append(f"{surface_id}-title")
    for i, (key, (severity, remark)) in enumerate(row["marks"].items()):
        label = next((c["label"] for c in sheet["cols"] if c["key"] == key), key)
        word = "⚠️ Must fix" if severity == "red" else "🔎 Check"
        comps.append({"id": f"{surface_id}-m{i}", "component": "Text", "text": f"{word} — {label}: " + remark.split("\n")[0]})
        body.append(f"{surface_id}-m{i}")
    context = {"sheet": sheet["key"], "row": str(line(row["n"])), "prompt": f"Save {sheet['title'].lower()} row {line(row['n'])}"}
    for c in sheet["cols"]:
        key = c["key"]
        model[key] = row["cells"].get(key, "")
        comps.append({"id": f"{surface_id}-f-{key}", "component": "MaterialInput", "label": c["label"] + (" *" if c["needed"] else ""),
                      "value": {"path": f"/form/{key}"}})
        body.append(f"{surface_id}-f-{key}")
        context[f"f_{key}"] = {"path": f"/form/{key}"}
    comps += [{"id": f"{surface_id}-save-t", "component": "Text", "text": "Save"},
              {"id": f"{surface_id}-save", "component": "Button", "child": f"{surface_id}-save-t", "variant": "primary",
               "action": {"event": {"name": "save_row", "context": context}}},
              {"id": f"{surface_id}-back-t", "component": "Text", "text": "Back to the table"},
              {"id": f"{surface_id}-back", "component": "Button", "child": f"{surface_id}-back-t",
               "action": {"event": {"name": "open_sheet", "context": {"prompt": "Back to the table"}}}},
              {"id": f"{surface_id}-buttons", "component": "Row", "children": [f"{surface_id}-save", f"{surface_id}-back"]}]
    body.append(f"{surface_id}-buttons")
    comps += [{"id": f"{surface_id}-col", "component": "Column", "children": body},
              {"id": "root", "component": "Canvas", "cardTitle": title, "cardDescription": "Change the boxes, then press Save",
               "cardIcon": "edit", "autoOpen": True, "children": [f"{surface_id}-col"]}]
    return [_msg("createSurface", {"surfaceId": surface_id, "catalogId": CATALOG}),
            _msg("updateComponents", {"surfaceId": surface_id, "components": comps}),
            _msg("updateDataModel", {"surfaceId": surface_id, "path": "/", "value": {"form": model}})]


def form_values(context):
    """{key: text} from a save_row press (the boxes arrive as f_<key>)."""
    return {k[2:]: "" if v is None else str(v) for k, v in (context or {}).items() if k.startswith("f_")}


# --- the five steps (step 1: academic details) -------------------------------------------------------------------------

STEPS = ("Academic details", "Time slots", "Empty timetable", "Subjects", "Rooms", "Teachers", "Final timetable")
YEARS = ("1", "2", "3", "4")
MAX_SECTIONS = 99  # section names have two digits: 1CSE01 to 1CSE99
PAD = {"paddingInline": "24px", "paddingBlock": "8px", "gap": "12px"}  # the panel's own margins (MaterialColumn style)


def academic_years(today=None):
    """The academic year now and the next one, e.g. ('2026-27', '2027-28'); a new year starts in June."""
    import datetime
    today = today or datetime.date.today()
    first = today.year if today.month >= 6 else today.year - 1
    return tuple(f"{y}-{str(y + 1)[-2:]}" for y in (first, first + 1))


def semester_of(year, half):
    """Year of study + odd/even half -> the semester number (year 2, odd -> 3)."""
    return 2 * int(year) - (1 if half == "odd" else 0)


def step_bar(current):
    """One short line saying where the coordinator is: "Step 4 of 7 · Subjects"."""
    return f"Step {current} of {len(STEPS)} · {STEPS[current - 1]}"


def as_edit(messages, note=""):
    """A step's screen while a saved timetable is being edited: "Back to timetable" where the step line was, `note` (what
    saving there changes) under it, and no step number in the title. Screens without a step line are left as they are."""
    for message in messages:
        comps = (message.get("updateComponents") or {}).get("components") or []
        bar = next((c for c in comps if c["id"].endswith("-bar")), None)
        if bar is None:
            continue
        bid = bar["id"]
        comps.remove(bar)
        comps += _button(bid, "← Back to timetable", "step7_start", {"prompt": "Back to timetable"}, primary=False)
        if note:
            comps.append({"id": f"{bid}-note", "component": "Text", "text": note})
            column = next(c for c in comps if bid in (c.get("children") or []))
            column["children"] = [bid, f"{bid}-note"] + [c for c in column["children"] if c != bid]
        root = next(c for c in comps if c["id"] == "root")
        root["cardTitle"] = re.sub(r"^Step \d · ", "", root["cardTitle"])
    return messages


def _panel(surface_id, title, description, body_ids, comps, model=None, current=1):
    """One side-panel screen. `current` is the step shown in the bar on top; None: no bar (the list of timetables)."""
    bar = [{"id": f"{surface_id}-bar", "component": "Text", "text": step_bar(current)}] if current else []
    comps = bar + [
             {"id": f"{surface_id}-col", "component": "MaterialColumn", "style": dict(PAD),
              "children": [b["id"] for b in bar] + body_ids},
             {"id": "root", "component": "Canvas", "cardTitle": title, "cardDescription": description, "cardIcon": "event_note",
              "autoOpen": True, "children": [f"{surface_id}-col"]}] + comps
    messages = [_msg("createSurface", {"surfaceId": surface_id, "catalogId": CATALOG}),
                _msg("updateComponents", {"surfaceId": surface_id, "components": comps})]
    if model is not None:
        messages.append(_msg("updateDataModel", {"surfaceId": surface_id, "path": "/", "value": model}))
    return messages


def _button(cid, label, name, context, primary=True):
    return [{"id": f"{cid}-t", "component": "Text", "text": label},
            {"id": cid, "component": "Button", "child": f"{cid}-t", "variant": "primary" if primary else "default",
             "action": {"event": {"name": name, "context": context}}}]


# One look for every screen: the buttons on top, then short lines, then tables (a search box on long ones). Only forms that are
# typed into keep their button at the end, where the typing ends.
LONG = 10  # a table with more rows than this gets a search box (a table shows 10 rows a page)
ALL_BRANCHES = "all"  # the Branch dropdown's first choice


def home_panel(surface_id, rows, note="", branches=(), branch="", pick=False, export=None):
    """The saved timetables (versions.listing rows), each with an Open button, under Create new timetable and a Branch
    dropdown: picking one sends `home_branch` at once ("" is every branch). `branch`: the one shown now.
    `pick`: choosing the one a new timetable is filled in from, so each has Use this (`home_use`) and the way back on top.
    `export` (agent.steps.export.export_bar) adds a line under them: a Semester, a Published/Draft and a Branch dropdown, and
    an Export button (the file is Excel), which sends the three (`home_export`)."""
    s = surface_id
    head = f"{len(rows)} timetable{'s' if len(rows) != 1 else ''}" + (f" · {branch}" if branch else "")
    comps = [_flat_button(f"{s}-new", "Back", "home_new", icon="arrow_back")] if pick else \
        _button(f"{s}-new", "➕ Create new timetable", "home_new", {"prompt": "Create a new timetable"})
    top = [f"{s}-new"]
    if len(branches) > 1:
        comps.append({"id": f"{s}-branch", "component": "MaterialMenu", "label": f"Branch: {branch or 'All'}", "icon": "filter_list",
                      "ariaLabel": "Show one branch", "value": {"path": "/home/branch"},
                      "options": [{"label": "All branches", "value": ALL_BRANCHES}] + [{"label": b, "value": b} for b in branches],
                      "action": {"event": {"name": "home_pick" if pick else "home_branch", "context": {"branch": {"path": "/home/branch"}, "prompt": "Show this branch"}}}})
        top.append(f"{s}-branch")
    if not pick:
        comps.append(_flat_button(f"{s}-people", "Teachers", "home_teachers", icon="groups"))
        top.append(f"{s}-people")
    comps.append({"id": f"{s}-top", "component": "Row", "align": "center", "children": top})
    body = [f"{s}-top"]
    model = {"home": {"branch": branch or ALL_BRANCHES}}
    if export and not pick:
        model["export"] = {"semester": export["semester"], "status": export["status"], "branch": ALL_BRANCHES}
        pick_from = lambda key, label, options: {"id": f"{s}-x{key}", "component": "MaterialSelect", "label": label, "options": options,  # noqa: E731
                                                  "value": {"path": f"/export/{key}"}}
        comps += [pick_from("semester", "Semester", export["semesters"]),
                  pick_from("status", "Version", [{"label": "Published", "value": "published"}, {"label": "Draft", "value": "draft"}]),
                  pick_from("branch", "Branch", [{"label": "All branches", "value": ALL_BRANCHES}] + [{"label": b, "value": b} for b in export["branches"]])]
        comps += _button(f"{s}-export", "Export", "home_export", {"prompt": "Export to Excel", **{k: {"path": f"/export/{k}"} for k in ("semester", "status", "branch")}})
        comps.append({"id": f"{s}-xrow", "component": "MaterialRow", "align": "start", "style": {"gap": "16px"},  # the button has space above it that already puts it level with the boxes (measured in the app)
                      "children": [f"{s}-xsemester", f"{s}-xstatus", f"{s}-xbranch", f"{s}-export"]})
        body.append(f"{s}-xrow")
    if note:
        comps.append({"id": f"{s}-note", "component": "Text", "text": note})
        body.append(f"{s}-note")
    comps.append({"id": f"{s}-t", "component": "DataTable", "searchable": True, "searchPlaceholder": "Search, e.g. CSE",
                  "columns": [{"header": "", "field": "open", "actions": [{"label": "Use this", "leadingIcon": "content_copy", "action": {"event": {
                      "name": "home_use", "context": {"key": "$row.key", "status": "$row.status", "prompt": "Use $row.branch, $row.year, $row.semester"}}}}
                      if pick else {"label": "Open", "leadingIcon": "open_in_new", "action": {"event": {
                          "name": "home_open", "context": {"key": "$row.key", "prompt": "Open $row.branch, $row.year, $row.semester"}}}}]}]
                  + [{"header": h, "field": f} for h, f in (("Branch", "branch"), ("Year", "year"), ("Semester", "semester"),
                     ("Sections", "sections"), ("Status", "status"), ("Academic year", "academic_year"))],
                  "rows": [{"key": r["key"], "branch": r["branch"], "year": f"Year {r['year']}", "semester": f"Semester {r['semester']}",
                            "sections": str(r["sections"]), "academic_year": r["academic_year"],
                            "status": f"✏️ Draft v{r['version']}" if r["draft"] else f"✅ Published v{r['version']}"} for r in rows]})
    return _panel(s, "Choose a timetable" if pick else "Timetables", head, body + [f"{s}-t"], comps, model, current=None)


def teachers_panel(surface_id, people, branches=(), branch="", head="", lines=(), back=False):
    """Every teacher (term_use.people rows) with where they teach and their periods a week, under the way back and a Branch
    dropdown (`home_teachers`). Department and the most hours a week are shown only when some are known."""
    s = surface_id
    comps = [_flat_button(f"{s}-back", "Back to the timetable", "home_back", icon="arrow_back") if back else
             _flat_button(f"{s}-back", "All timetables", "home_list", icon="arrow_back")]
    top = [f"{s}-back"]
    if len(branches) > 1:
        comps.append({"id": f"{s}-branch", "component": "MaterialMenu", "label": f"Branch: {branch or 'All'}", "icon": "filter_list",
                      "ariaLabel": "Show the teachers of one branch", "value": {"path": "/home/branch"},
                      "options": [{"label": "All branches", "value": ALL_BRANCHES}] + [{"label": b, "value": b} for b in branches],
                      "action": {"event": {"name": "home_teachers", "context": {"branch": {"path": "/home/branch"}, "prompt": "Show this branch's teachers"}}}})
        top.append(f"{s}-branch")
    comps.append({"id": f"{s}-top", "component": "Row", "align": "center", "children": top})
    comps += [{"id": f"{s}-n{i}", "component": "Text", "text": line} for i, line in enumerate(lines)]
    most = lambda p: " + ".join(f"{p[k]:g} {word}" for k, word in (("theory_hours", "theory"), ("lab_hours", "lab")) if isinstance(p.get(k), (int, float)))  # noqa: E731
    columns = [("ID", "id"), ("Teacher", "name")] + ([("Department", "department")] if any(p["department"] for p in people) else []) + [
        ("Teaches in", "where"), ("Subjects", "subjects"), ("Theory", "theory"), ("Lab", "lab"), ("Total periods", "week"), ("Occupied periods", "total")] + (
        [("Most hours", "most")] if any(most(p) for p in people) else [])
    comps.append({"id": f"{s}-t", "component": "DataTable", "searchable": True, "searchPlaceholder": "Search a name, subject or branch",
                  "columns": [{"header": h, "field": f} for h, f in columns],
                  "rows": [{f: v for f, v in {"id": p["id"], "name": p["name"], "department": p["department"],
                                              "where": ", ".join(f"{b} Year {y} ({n})" for b, y, n in p["where"]) or "—", "subjects": ", ".join(p["subjects"]) or "—",
                                              "theory": str(p["theory"]), "lab": str(p["lab"]), "week": str(p["week"] or "—"), "total": str(p["total"]), "most": most(p) or "—"}.items()
                            if f in {f for _, f in columns}} for p in people]})
    return _panel(s, "Teachers", head, [f"{s}-top"] + [f"{s}-n{i}" for i in range(len(lines))] + [f"{s}-t"], comps,
                  {"home": {"branch": branch or ALL_BRANCHES}}, current=None)


def start_panel(surface_id, note=""):
    """A new timetable: "How do you want to start?" with the two ways, what each does under its button."""
    s = surface_id
    comps = [_flat_button(f"{s}-all", "All timetables", "home_list", icon="arrow_back"),
             {"id": f"{s}-h", "component": "Text", "variant": "h2", "text": "How do you want to start?"},
             _flat_button(f"{s}-use", "Use an existing timetable", "home_existing", "filled", "content_copy"),
             {"id": f"{s}-use-t", "component": "Text", "text": "Pick a published or draft timetable. Its data is filled in, and you check it step by step."},
             _flat_button(f"{s}-new", "Start fresh", "home_fresh", "outlined", "add"),
             {"id": f"{s}-new-t", "component": "Text", "text": "Everything is empty. You give all the data, starting from step 1."}]
    rows = [{"id": f"{s}-{k}-r", "component": "MaterialRow", "align": "center", "children": [f"{s}-{k}"]} for k in ("all", "use", "new")]  # a button keeps its own width
    body = [f"{s}-all-r", f"{s}-h"] + ([f"{s}-note"] if note else []) + [f"{s}-use-r", f"{s}-use-t", f"{s}-new-r", f"{s}-new-t"]
    if note:
        comps.append({"id": f"{s}-note", "component": "Text", "text": note})
    return _panel(s, "New timetable", "How do you want to start?", body, comps + rows, current=None)


def check_panel(surface_id, step, name, source, lines, table, keep, change):
    """Data filled in from a saved timetable (`source`), to check: Keep and continue / Change on top, then what it is, anything
    missing in it, and the table."""
    s = surface_id
    comps = [_flat_button(f"{s}-keep", "Keep and continue", keep, "filled"), _flat_button(f"{s}-change", "Change", change, "outlined", "edit"),
             {"id": f"{s}-top", "component": "MaterialRow", "align": "center", "style": {"gap": "8px", "flexWrap": "wrap"},
              "children": [f"{s}-keep", f"{s}-change"]},
             {"id": f"{s}-h", "component": "Text", "variant": "h2", "text": name}, _pill(f"{s}-from", f"From {source}", "plain"),
             {"id": f"{s}-from-r", "component": "MaterialRow", "children": [f"{s}-from"]}]
    comps += [{"id": f"{s}-n{i}", "component": "Text", "text": line} for i, line in enumerate(lines)]
    comps.append({"id": f"{s}-t", "component": "DataTable", "searchable": len(table["rows"]) > LONG, **table})
    body = [f"{s}-top", f"{s}-h", f"{s}-from-r"] + [f"{s}-n{i}" for i in range(len(lines))] + [f"{s}-t"]
    return _panel(s, f"Step {step} · {STEPS[step - 1]}", name, body, comps, current=step)


def over_panel(surface_id, name, number, then):
    """Before saving over the same timetable in the term's draft."""
    s = surface_id
    comps = [_flat_button(f"{s}-no", "Go back", "step7_start", "outlined"), _flat_button(f"{s}-yes", f"Replace it in draft v{number}", then, "filled"),
             {"id": f"{s}-top", "component": "MaterialRow", "align": "center", "style": {"gap": "8px", "flexWrap": "wrap"},
              "children": [f"{s}-no", f"{s}-yes"]},
             {"id": f"{s}-h", "component": "Text", "variant": "h2", "text": f"Draft v{number} already has {name}"},
             {"id": f"{s}-l", "component": "Text", "text": "Replacing it removes the week saved there now. It cannot be brought back. Other timetables in the draft stay as they are."}]
    return _panel(s, "Replace the saved draft?", name, [f"{s}-top", f"{s}-h", f"{s}-l"], comps, current=7)


def change_panel(surface_id, request, rows, problems=(), unclear="", current=1, source="", same=()):
    """A change asked for in the chat, to check before it is saved: what was asked, one row per value that changes (sheet,
    row, column, now, new), anything that could not be done, then Save changes / Cancel."""
    s = surface_id
    lines = [f"From {source}. Nothing is removed." if source else f"You asked: \u201c{request}\u201d", f"{len(rows)} change{'s' if len(rows) != 1 else ''} below. Nothing is saved until you press Save changes."]
    if same:
        lines.append(f"Same subject, written another way, so not added again: {'; '.join(same)}.")
    lines += [f"⚠️ Not done: {p}." for p in problems] + ([f"❓ {unclear}"] if unclear else [])
    comps = [{"id": f"{s}-l{i}", "component": "Text", "text": line} for i, line in enumerate(lines)]
    comps.append({"id": f"{s}-t", "component": "DataTable", "searchable": True,
                  "columns": [{"header": h, "field": f} for h, f in (("Sheet", "sheet"), ("Row", "row"), ("For", "for"), ("Column", "column"),
                                                                       ("Now", "now"), ("New", "new"))],
                  "rows": [{**{k: str(r[k]) for k in ("row", "column", "now", "new")}, "for": str(r.get("for") or ""), "sheet": {"time_grid": "Period times", "faculty": "Teachers"}.get(
                      r["sheet"], str(r["sheet"]).capitalize())} for r in rows]})
    comps += _button(f"{s}-cancel", "Cancel", "change_cancel", {"prompt": "Cancel the change"}, primary=False)
    comps += _button(f"{s}-save", "Save changes", "change_save", {"prompt": "Save the changes"})
    comps.append({"id": f"{s}-buttons", "component": "Row", "children": [f"{s}-cancel", f"{s}-save"]})
    body = [f"{s}-buttons"] + [f"{s}-l{i}" for i in range(len(lines))] + [f"{s}-t"]
    return _panel(s, "Check the change", lines[1], body, comps, current=current)


def details_form(surface_id, scope=None, note="", today=None):
    """Step 1a: academic year (dropdown), year of study and odd/even semester (buttons), branches (typed). Next sends them
    as `step1_details`. `scope` fills in what was chosen before (Change)."""
    scope = scope or {}
    years = academic_years(today)
    chosen_year = str(scope.get("academic_year") or years[0])
    if chosen_year not in years:
        years = (chosen_year,) + years
    year = str(scope.get("year") or "")
    half = ("odd" if int(scope["semester"]) % 2 else "even") if scope.get("semester") else ""
    model = {"step1": {"academic_year": chosen_year, "year": year, "half": half,
                       "branches": ", ".join(scope.get("branches") or [])}}
    s = surface_id
    comps, body = [], []
    if note:
        comps.append({"id": f"{s}-note", "component": "Text", "text": note})
        body.append(f"{s}-note")
    comps += [
        {"id": f"{s}-ay", "component": "MaterialSelect", "label": "Academic year", "value": {"path": "/step1/academic_year"},
         "options": [{"label": y, "value": y} for y in years]},
        {"id": f"{s}-y-l", "component": "Text", "text": "Year of study"},
        {"id": f"{s}-y", "component": "MaterialButtonToggle", "value": {"path": "/step1/year"},
         "options": [{"label": f"Year {y}", "value": y} for y in YEARS]},
        {"id": f"{s}-h-l", "component": "Text", "text": "Semester"},
        {"id": f"{s}-h", "component": "MaterialButtonToggle", "value": {"path": "/step1/half"},
         "options": [{"label": "Odd (1, 3, 5, 7)", "value": "odd"}, {"label": "Even (2, 4, 6, 8)", "value": "even"}]},
        {"id": f"{s}-b", "component": "MaterialInput", "label": "Branches (for example: CSE, ECE)", "value": {"path": "/step1/branches"}},
    ]
    comps += _button(f"{s}-next", "Next", "step1_details", {
        "academic_year": {"path": "/step1/academic_year"}, "year": {"path": "/step1/year"}, "half": {"path": "/step1/half"},
        "branches": {"path": "/step1/branches"}, "prompt": "Next"})
    body += [f"{s}-ay", f"{s}-y-l", f"{s}-y", f"{s}-h-l", f"{s}-h", f"{s}-b", f"{s}-next"]
    return _panel(s, "Step 1 · Academic details", "Choose the year, semester and branches", body, comps, model)


def sections_form(surface_id, scope, counts=None, note=""):
    """Step 1b: for each branch, how many sections and students in each. Next sends them as `step1_sections`, the boxes as
    count_<BRANCH> and students_<BRANCH>. `counts` ({branch: (count, students)}) fills in earlier answers."""
    counts = counts or {}
    s = surface_id
    comps, body, model, context = [], [], {}, {"prompt": "Next"}
    head = f"{scope['academic_year']} · Year {scope['year']} · Semester {scope['semester']}"
    comps.append({"id": f"{s}-head", "component": "Text", "text": head + " — how many sections does each branch have?"})
    body.append(f"{s}-head")
    if note:
        comps.append({"id": f"{s}-note", "component": "Text", "text": note})
        body.append(f"{s}-note")
    for i, branch in enumerate(scope["branches"]):
        count, students = counts.get(branch, ("", ""))
        key = _field(branch)
        model[f"count_{key}"], model[f"students_{key}"] = str(count or ""), str(students or "")
        comps += [{"id": f"{s}-r{i}", "component": "Row", "children": [f"{s}-c{i}", f"{s}-s{i}"]},
                  {"id": f"{s}-c{i}", "component": "MaterialInput", "type": "number", "label": f"{branch}: sections",
                   "value": {"path": f"/step1b/count_{key}"}},
                  {"id": f"{s}-s{i}", "component": "MaterialInput", "type": "number", "label": f"{branch}: students in each",
                   "value": {"path": f"/step1b/students_{key}"}}]
        body.append(f"{s}-r{i}")
        context[f"count_{key}"] = {"path": f"/step1b/count_{key}"}
        context[f"students_{key}"] = {"path": f"/step1b/students_{key}"}
    comps += _button(f"{s}-next", "Next", "step1_sections", context)
    body.append(f"{s}-next")
    return _panel(s, "Step 1 · Sections", "How many sections each branch has", body, comps, {"step1b": model})


def details_card(surface_id, scope, sections):
    """Step 1 done: what was chosen, the sections made, and Change / Next."""
    s = surface_id
    by_branch = {}
    for row in sections:
        by_branch.setdefault(row["programme"], []).append(row)
    head, table = f"✅ {scope['academic_year']} · Year {scope['year']} · Semester {scope['semester']}", []
    for branch in scope["branches"]:
        rows = by_branch.get(branch, [])
        if rows:
            names = [r["section"] for r in rows]
            shown = ", ".join(names) if len(names) <= 4 else f"{names[0]} … {names[-1]}"
            table.append({"branch": branch, "count": str(len(rows)), "names": shown, "students": str(rows[0]["students"])})
    comps = [{"id": f"{s}-h", "component": "Text", "text": head},
             {"id": f"{s}-t", "component": "DataTable", "rows": table, "columns": [{"header": h, "field": f} for h, f in (
                 ("Branch", "branch"), ("Sections", "count"), ("Names", "names"), ("Students in each", "students"))]}]
    comps += _button(f"{s}-change", "Change", "step1_change", {"prompt": "Change the academic details"}, primary=False)
    comps += _button(f"{s}-go", "Next: time slots", "step2_start", {"prompt": "Next: time slots"})
    comps.append({"id": f"{s}-buttons", "component": "Row", "children": [f"{s}-change", f"{s}-go"]})
    body = [f"{s}-buttons", f"{s}-h", f"{s}-t"]
    return _panel(s, "Step 1 · Done", head[2:], body, comps, current=2)


def _field(branch):
    """A branch name as a safe box name (letters, digits, _)."""
    return re.sub(r"\W", "_", str(branch).upper())


def read_details(context):
    """(scope-like dict, [problems]) from a step1_details press. Nothing is guessed: a missing choice is a problem."""
    ay = str(context.get("academic_year") or "").strip()
    year = str(context.get("year") or "").strip()
    half = str(context.get("half") or "").strip().lower()
    branches = parse_branches(context.get("branches"))
    problems = []
    if not re.fullmatch(r"20\d\d-\d\d", ay):
        problems.append("choose the academic year")
    if year not in YEARS:
        problems.append("choose the year of study")
    if half not in ("odd", "even"):
        problems.append("choose odd or even semester")
    if not branches:
        problems.append("type the branches, for example CSE, ECE")
    scope = {"academic_year": ay, "year": int(year) if year in YEARS else None,
             "semester": semester_of(year, half) if year in YEARS and half in ("odd", "even") else None, "branches": branches}
    return scope, problems


def parse_branches(text):
    """'cse, ece / mech' -> ['CSE', 'ECE', 'MECH'] (in order, no repeats)."""
    names = [branch_name(b.strip().upper()) for b in re.split(r"[,;/\n]|\s+and\s+|\s+", str(text or "")) if b.strip()]
    return list(dict.fromkeys(n for n in names if n != "AND"))


def read_sections(context, branches):
    """({branch: (count, students)}, [problems]) from a step1_sections press. Sections 1-99 (names have two digits,
    1CSE01 to 1CSE99), students 1-300."""
    counts, problems = {}, []
    for branch in branches:
        key = _field(branch)
        count, students = _whole(context.get(f"count_{key}")), _whole(context.get(f"students_{key}"))
        if count is None or not 1 <= count <= MAX_SECTIONS:
            problems.append(f"{branch}: sections must be a number from 1 to {MAX_SECTIONS}")
        if students is None or not 1 <= students <= 300:
            problems.append(f"{branch}: students must be a number from 1 to 300")
        counts[branch] = (count, students)
    return counts, problems


def _whole(value):
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return int(number) if number == int(number) else None


# --- step 2: time slots -------------------------------------------------------------------------------------------------

MAX_SLOTS = 16  # rows in the step 2 form: periods and breaks together
DAY_CHOICES = ("Mon-Fri", "Mon-Sat")


def break_name(start, end, names=None):
    """The name of the break from `start` to `end`: the coordinator's own name for it, else Lunch for 30 minutes or more and
    Tea break for less."""
    named = (names or {}).get(start)
    if named:
        return named
    return "Lunch" if _clock(end) - _clock(start) >= 30 else "Tea break"


def break_line(start, end, names=None):
    name = break_name(start, end, names)
    return f"{'🍽' if 'lunch' in name.lower() else '☕'} {name} {start}–{end}"


def day_slots(periods, names=None):
    """The day as rows for the form: [(start, end, is_break, name)], a break row in every gap between periods."""
    slots = []
    for n, (start, end) in enumerate(periods):
        if n and periods[n - 1][1] != start:
            slots.append((periods[n - 1][1], start, True, break_name(periods[n - 1][1], start, names)))
        slots.append((start, end, False, ""))
    return slots


def _checked(value):
    return value is True or str(value).strip().lower() in ("true", "1", "yes", "on")


def times_form(surface_id, year, periods, days="Mon-Fri", note="", typed=None, names=None):
    """Step 2: the working days, then one row per period or break: start, end, a Break tick and the break's name (Tea break,
    Lunch ...). `periods` ([(start, end)]) and `names` ({break start: name}) fill the rows, a break row in each gap;
    `typed` ({s1, e1, b1, n1, ...}) keeps what the coordinator typed when something needs fixing. Next sends `step2_times`."""
    s = surface_id
    slots = day_slots(periods, names)
    model = {"days": days if days in DAY_CHOICES else "Mon-Fri"}
    for i in range(1, MAX_SLOTS + 1):
        start, end, is_break, name = slots[i - 1] if i <= len(slots) else ("", "", False, "")
        if typed is not None:
            start, end = typed.get(f"s{i}", ""), typed.get(f"e{i}", "")
            is_break, name = _checked(typed.get(f"b{i}")), typed.get(f"n{i}", "")
        model[f"s{i}"], model[f"e{i}"] = str(start or ""), str(end or "")
        model[f"b{i}"], model[f"n{i}"] = bool(is_break), str(name or "")
    comps, body = [], []
    comps.append({"id": f"{s}-head", "component": "Text", "text": f"Year {year}: when does each period and each break start "
                  "and end? Tick Break for a break and give it a name (Tea break, Lunch). Leave rows empty if not needed."})
    body.append(f"{s}-head")
    if note:
        comps.append({"id": f"{s}-note", "component": "Text", "text": note})
        body.append(f"{s}-note")
    comps += [{"id": f"{s}-d-l", "component": "Text", "text": "Working days"},
              {"id": f"{s}-d", "component": "MaterialButtonToggle", "value": {"path": "/step2/days"},
               "options": [{"label": "Mon–Fri", "value": "Mon-Fri"}, {"label": "Mon–Sat", "value": "Mon-Sat"}]}]
    body += [f"{s}-d-l", f"{s}-d"]
    context = {"days": {"path": "/step2/days"}, "prompt": "Next"}
    for i in range(1, MAX_SLOTS + 1):
        comps += [{"id": f"{s}-r{i}", "component": "Row", "children": [f"{s}-s{i}", f"{s}-e{i}", f"{s}-b{i}", f"{s}-n{i}"]},
                  {"id": f"{s}-s{i}", "component": "MaterialInput", "label": "Start", "placeholder": "08:30",
                   "value": {"path": f"/step2/s{i}"}},
                  {"id": f"{s}-e{i}", "component": "MaterialInput", "label": "End", "placeholder": "09:30",
                   "value": {"path": f"/step2/e{i}"}},
                  {"id": f"{s}-b{i}", "component": "MaterialCheckbox", "label": "Break", "checked": {"path": f"/step2/b{i}"}},
                  {"id": f"{s}-n{i}", "component": "MaterialInput", "label": "Break name", "placeholder": "Tea break / Lunch",
                   "value": {"path": f"/step2/n{i}"},  # greyed out until Break is ticked (no component can be hidden)
                   "disabled": {"call": "not", "args": {"value": {"path": f"/step2/b{i}"}}, "returnType": "boolean"}}]
        body.append(f"{s}-r{i}")
        for key in "sebn":
            context[f"{key}{i}"] = {"path": f"/step2/{key}{i}"}
    comps += _button(f"{s}-next", "Next", "step2_times", context)
    body.append(f"{s}-next")
    return _panel(s, "Step 2 · Time slots", f"Periods and breaks for year {year}", body, comps, {"step2": model}, current=2)


def _clock(text):
    """'8:30', '08.30', '0830', '8' -> minutes after midnight; None when it is not a time."""
    text = str(text or "").strip().lower().replace(" ", "")
    pm = text.endswith("pm")
    text = text.removesuffix("am").removesuffix("pm")
    match = re.fullmatch(r"(\d{1,2})(?:[:.]?(\d{2}))?", text)
    if not match:
        return None
    hours, minutes = int(match[1]), int(match[2] or 0)
    if pm and hours < 12:
        hours += 12
    if hours > 23 or minutes > 59:
        return None
    return hours * 60 + minutes


def _hhmm(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def read_times(context):
    """(days, [(start, end)] periods, {break start: name}, [problems]) from a step2_times press, all times 'HH:MM'. Rows go
    in time order and may not overlap; a ticked row is a break (named Tea break or Lunch when left blank), the others are the
    periods, numbered P1, P2 ... A time from 1:00 to 7:59 that comes after a later time is read as afternoon (1:45 after
    12:45 -> 13:45); classes do not run at night, so nothing else is guessed. A gap with no break row is still a break."""
    days = str(context.get("days") or "").strip()
    problems = [] if days in DAY_CHOICES else ["choose the working days"]
    periods, names, last = [], {}, None
    for i in range(1, MAX_SLOTS + 1):
        raw_start, raw_end = str(context.get(f"s{i}") or "").strip(), str(context.get(f"e{i}") or "").strip()
        is_break = _checked(context.get(f"b{i}"))
        name = str(context.get(f"n{i}") or "").strip()
        if not raw_start and not raw_end:
            continue
        what = "the break" if is_break else f"P{len(periods) + 1}"
        start, end = _clock(raw_start), _clock(raw_end)
        if start is None or end is None:
            problems.append(f"row {i} ({what}): {'start' if start is None else 'end'} is not a time (use 08:30)")
            continue
        if last is not None and start < last and 60 <= start < 8 * 60 and start + 12 * 60 >= last:  # "1:45" after 12:45
            start += 12 * 60
        if end <= start and 60 <= end < 8 * 60 and end + 12 * 60 > start:  # "12:45" to "1:45"
            end += 12 * 60
        if end <= start or end >= 24 * 60:
            problems.append(f"row {i} ({what}): ends before it starts")
            continue
        if last is not None and start < last:
            problems.append(f"row {i} ({what}): starts before the row above ends")
            continue
        if is_break:
            names[_hhmm(start)] = name or break_name(_hhmm(start), _hhmm(end))
        else:
            periods.append((_hhmm(start), _hhmm(end)))
        last = end
    if not periods and not any(p.startswith("row") for p in problems):
        problems.append("give at least one period")
    return days, periods, names, problems


def day_rows(periods, names=None):
    """The day as table rows: each period, and the break in every gap (its own name, else Lunch or Tea break)."""
    rows, n = [], 0
    for start, end, is_break, name in day_slots(periods, names):
        n += not is_break
        what = f"{'🍽' if 'lunch' in name.lower() else '☕'} {name}" if is_break else f"P{n}"
        rows.append({"period": what, "start": start, "end": end})
    return rows


def times_card(surface_id, year, days, periods, names=None):
    """Step 2 done: the day with its breaks, and Change / Next."""
    s = surface_id
    head = f"✅ Year {year} · {days.replace('-', '–')} · {len(periods)} period{'s' if len(periods) != 1 else ''}"
    comps = [{"id": f"{s}-h", "component": "Text", "text": head}]
    comps.append({"id": f"{s}-t", "component": "DataTable", "rows": day_rows(periods, names),
                  "columns": [{"header": h, "field": h.lower()} for h in ("Period", "Start", "End")]})
    comps += _button(f"{s}-change", "Change", "step2_change", {"prompt": "Change the time slots"}, primary=False)
    comps += _button(f"{s}-go", "Next: empty timetable", "step3_start", {"prompt": "Next: empty timetable"})
    comps.append({"id": f"{s}-buttons", "component": "Row", "children": [f"{s}-change", f"{s}-go"]})
    body = [f"{s}-buttons", f"{s}-h", f"{s}-t"]
    return _panel(s, "Step 2 · Done", head[2:], body, comps, current=3)


# --- step 3 on: each section's week -------------------------------------------------------------------------------------

def _slot(cell, room=None, names=None):
    """One cell of a week as two lines: the subject, and under it, smaller, its teachers' names and its rooms ("Dr. A ·
    A101"; a lab's batches each with their room: "B1 A922, B2 A905"). An empty slot is a dash, with the section's room once
    it has one."""
    if cell["kind"] == "free":
        return "—", room or ""
    names = names or {}
    who = ", ".join(names.get(t) or str(t) for t in cell["teachers"])
    where = ", ".join(cell.get("room_labels") or cell["rooms"])
    return ("⚠️ " if cell["kind"] == "clash" else "") + cell["subject"], " · ".join(p for p in (who, where) if p)


def week_columns(grid):
    """The columns of one section's week: Day, then a column for each period (P1 08:30–09:30), with a column for each break
    in its gap (Tea 10:30–10:45). Fields: "day", "P<n>" for a period, "b<n>" for the break before period n."""
    columns = [{"header": "Day", "field": "day"}]
    for n, p in enumerate(grid["periods"]):
        if p.get("break_before"):
            before = grid["periods"][n - 1]["end"]
            name = break_name(before, p["start"], grid.get("break_names"))
            columns.append({"header": f"{'Tea' if name == 'Tea break' else name} {before}–{p['start']}", "field": f"b{p['number']}"})
        columns.append({"header": f"P{p['number']} {p['start']}–{p['end']}", "field": f"P{p['number']}", "subtitleField": f"P{p['number']}_sub"})
    return columns


def week_rows(grid, room=None):
    """The rows of one section's week (from grid_view.section_grid): a row for each day, the periods and breaks across (see
    week_columns). Each value has its small second line under `<field>_sub`. `room`: the section's home room, shown in its
    empty slots."""
    rows = []
    for d in grid["days"]:
        row = {"day": d}
        for n, p in enumerate(grid["periods"]):
            if p.get("break_before"):
                row[f"b{p['number']}"] = ""
            row[f"P{p['number']}"], row[f"P{p['number']}_sub"] = _slot(grid["cells"][d][p["number"]], room, grid.get("teacher_names"))
        rows.append(row)
    return rows


def week_tabs(s, grids, homes=None, active=""):
    """(components, [id]) of the weeks, one tab per section; `active`: the section whose tab is open first."""
    comps, tabs = [], []
    for i, grid in enumerate(grids):
        comps.append({"id": f"{s}-w{i}", "component": "DataTable", "rows": week_rows(grid, (homes or {}).get(grid["section"])),
                      "columns": week_columns(grid)})
        comps.append({"id": f"{s}-tab{i}", "component": "MaterialTab", "label": grid["section"], "children": [f"{s}-w{i}"]})
        tabs.append(f"{s}-tab{i}")
    if not tabs:
        return [], []
    first = next((i for i, g in enumerate(grids) if g["section"] == active), 0)
    comps.append({"id": f"{s}-tabs", "component": "MaterialTabs", "children": tabs, **({"activeTab": first} if first else {})})
    return comps, [f"{s}-tabs"]  # Material tabs scroll with ‹ › arrows


EDITS = (("Subjects", "subjects"), ("Rooms", "rooms"), ("Teachers", "teachers"))


PILLS = {"good": ("#e6f4ea", "#137333"), "bad": ("#fce8e6", "#b3261e"), "warn": ("#fef7e0", "#7a4a00"), "plain": ("#f1f3f4", "#3c4043")}


def _pill(cid, text, tone):
    """A short label on a soft coloured background: green good, red must fix, amber to check or not saved, grey plain facts."""
    back, ink = PILLS[tone]
    return {"id": cid, "component": "MaterialText", "text": text, "usageHint": "body2",
            "style": {"backgroundColor": back, "color": ink, "borderRadius": "999px", "paddingInline": "12px", "paddingBlock": "4px",
                      "margin": "0", "whiteSpace": "nowrap", "fontWeight": "500"}}


def _flat_button(cid, label, name, look="text", icon=""):
    """Gemini Enterprise's own rounded button: "filled" for the main action, "outlined" for the next, "text" for the rest."""
    return {"id": cid, "component": "MaterialButton", "label": label, "appearance": look, **({"leadingIcon": icon} if icon else {}),
            "action": {"event": {"name": name, "context": {"prompt": label}}}}


def final_panel(surface_id, grids, title, name, pills, checks=(), changed=False, can_publish=False, can_undo=False, current=None, active=""):
    """Step 7, and a saved timetable once opened: the way back and the actions on one line, the name, a few pills ([(text,
    tone)]), and the weeks, with what needs checking ([(kind, words)]) in a table under them. Save draft shows only when
    something is not saved, Publish only when something can be published."""
    s = surface_id
    row = lambda cid, children, **more: {"id": cid, "component": "MaterialRow", "align": "center", "children": children,  # noqa: E731
                                         "style": {"gap": "8px", "flexWrap": "wrap"}, **more}
    edit = {"id": f"{s}-edit", "component": "MaterialMenu", "label": "Edit", "icon": "edit", "ariaLabel": "What to edit",
            "value": {"path": "/final/edit"}, "options": [{"label": label, "value": value} for label, value in EDITS],
            "action": {"event": {"name": "step7_edit", "context": {"what": {"path": "/final/edit"}, "prompt": "Edit"}}}}
    actions = [edit]
    if can_undo:
        actions.append(_flat_button(f"{s}-undo", "Undo", "step7_undo", icon="undo"))
    if changed:
        actions.append(_flat_button(f"{s}-save", "Save draft", "step7_save", "outlined"))
    if can_publish:
        actions.append(_flat_button(f"{s}-pub", "Publish", "step7_publish", "filled"))
    actions.append(_flat_button(f"{s}-export", "Export to Excel", "step7_export", icon="download"))
    labels = [_pill(f"{s}-p{i}", text, tone) for i, (text, tone) in enumerate(pills)]
    weeks, tabs = week_tabs(s, grids, active=active)
    comps = [_flat_button(f"{s}-all", "All timetables", "home_list", icon="arrow_back"), *actions, *labels, *weeks,
             row(f"{s}-actions", [c["id"] for c in actions]), row(f"{s}-top", [f"{s}-all", f"{s}-actions"], justify="spaceBetween"),
             {"id": f"{s}-h", "component": "Text", "variant": "h2", "text": name}, row(f"{s}-labels", [c["id"] for c in labels])]
    body = [f"{s}-top", f"{s}-h", f"{s}-labels"] + tabs
    if checks:
        kinds = {kind for kind, _ in checks}
        heading = f"Clashes ({len(checks)})" if kinds == {"Clash"} else f"To check ({len(checks)})"
        comps += [{"id": f"{s}-ct", "component": "Text", "variant": "h3", "text": heading},
                  {"id": f"{s}-c", "component": "DataTable", "searchable": len(checks) > LONG,
                   "searchPlaceholder": "Search, e.g. a section or a teacher", "rows": [{"kind": kind, "what": what} for kind, what in checks],
                   "columns": ([{"header": "Kind", "field": "kind", "badge": True}] if len(kinds) > 1 else []) + [{"header": "What", "field": "what"}]}]
        body += [f"{s}-ct", f"{s}-c"]
    return _panel(s, title, name, body, comps, {"final": {"edit": ""}}, current=current)


def free_slots(grids):
    return sum(1 for g in grids for d in g["days"] for c in g["cells"][d].values() if c["kind"] == "free")


YES_NO = [{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]


def decision_block(surface_id, doubts):
    """The decisions of a step as one block: (components, their ids in order, the data model or None). `doubts` ({"intro", "items",
    "action", "button", "label", "placeholder"}) lists items as (headline, shown answer, options, kind): options [{"label",
    "value"}] make a dropdown with the shown answer picked (the first when none is given); kind "yes_no" is a dropdown of
    Yes/No, "number" a box for a number, and anything else without options a box for free text. One button sends every answer
    as a1, a2 ... with their count, so every conflict, whatever its kind, is drawn the same way."""
    if not doubts or not doubts.get("items"):
        return [], [], None
    s = surface_id
    model = {"doubts": {}}
    context = {"count": str(len(doubts["items"])), "prompt": doubts.get("button", "Save answers")}
    comps = [{"id": f"{s}-q", "component": "Text", "text": doubts["intro"]}]
    top = [f"{s}-q"]
    for i, item in enumerate(doubts["items"], start=1):
        question, typed = item[0], str(item[1] or "")
        options = (item[2] if len(item) > 2 else None) or None
        kind = item[3] if len(item) > 3 else ""
        if kind == "yes_no" and not options:
            options = YES_NO
        if options and not typed:
            typed = options[0]["value"]
        model["doubts"][f"a{i}"] = typed
        label = doubts.get("label", "Answer")
        answer = ({"id": f"{s}-a{i}", "component": "MaterialSelect", "label": label, "options": options, "value": {"path": f"/doubts/a{i}"}} if options else
                  {"id": f"{s}-a{i}", "component": "MaterialInput", "label": label,
                   "placeholder": "A number" if kind == "number" else doubts.get("placeholder", ""), "value": {"path": f"/doubts/a{i}"}})
        comps += [{"id": f"{s}-q{i}", "component": "Text", "text": f"{i}. {question}"}, answer]
        top += [f"{s}-q{i}", f"{s}-a{i}"]
        context[f"a{i}"] = {"path": f"/doubts/a{i}"}
    comps += _button(f"{s}-save", doubts.get("button", "Save answers"), doubts["action"], context)
    top.append(f"{s}-save")
    return comps, top, model


def timetable_panel(surface_id, grids, title, head, buttons, current, homes=None, lines=(), table=None, doubts=None):
    """The weeks of the given sections, one tab each, under a heading line. `buttons` is [(label, action name, primary)].
    `homes` ({section: room}) puts each section's room in its empty slots; `lines` are notes under the heading; `table`
    ({"columns", "rows"}, and an optional "title" line above it) is a small table shown before the weeks, or a list of such
    tables. `doubts` ({"intro", "items": [(question, typed)],
    "label", "action"}) puts each question with a box under it, and one button that sends every answer (a1, a2 ...)."""
    s = surface_id
    comps = [{"id": f"{s}-h", "component": "Text", "text": head}]
    top = [f"{s}-h"]
    for i, line in enumerate(lines):
        comps.append({"id": f"{s}-n{i}", "component": "Text", "text": line})
        top.append(f"{s}-n{i}")
    extra, ids, model = decision_block(s, doubts)
    comps += extra
    top += ids
    for i, one in enumerate([table] if isinstance(table, dict) else table or []):
        one = dict(one)
        if "tabs" in one:  # a tab for each group (a branch), each with its own table
            heading = one.get("title")
            if heading:
                comps.append({"id": f"{s}-tt{i}", "component": "Text", "text": heading})
                top.append(f"{s}-tt{i}")
            ids = []
            for n, part in enumerate(one["tabs"]):
                comps += [{"id": f"{s}-t{i}x{n}", "component": "DataTable", "searchable": len(part["rows"]) > LONG,
                           "columns": part["columns"], "rows": part["rows"]},
                          {"id": f"{s}-t{i}tab{n}", "component": "MaterialTab", "label": part["label"], "children": [f"{s}-t{i}x{n}"]}]
                ids.append(f"{s}-t{i}tab{n}")
            comps.append({"id": f"{s}-t{i}tabs", "component": "MaterialTabs", "children": ids})
            top.append(f"{s}-t{i}tabs")
            continue
        heading = one.pop("title", None)  # not `title`: that is the panel's own title
        if heading:
            comps.append({"id": f"{s}-tt{i}", "component": "Text", "text": heading})
            top.append(f"{s}-tt{i}")
        tid = f"{s}-t" if i == 0 else f"{s}-t{i}"
        comps.append({"id": tid, "component": "DataTable", "searchable": len(one["rows"]) > LONG, **one})
        top.append(tid)
    weeks, tabs = week_tabs(s, grids, homes)
    comps += weeks
    names = []
    for i, (label, name, primary) in enumerate(buttons):
        comps += _button(f"{s}-b{i}", label, name, {"prompt": label}, primary=primary)
        names.append(f"{s}-b{i}")
    comps.append({"id": f"{s}-buttons", "component": "Row", "children": names})
    return _panel(s, title, head, [f"{s}-buttons"] + top + tabs, comps, model, current=current)


# --- step 5: rooms --------------------------------------------------------------------------------------------------------

ROOM_ROWS = 12  # empty rows when there are no rooms yet
ROOM_PAGE = 20  # rooms in one tab of the rooms form
ROOM_MAX = 400  # the most rows the form holds
ROOM_NEW = 10  # empty rows for new rooms, in their own tab


CLASSROOM_WORDS = {"", "classroom", "classrooms", "class", "theory", "lecture"}


def rooms_form(surface_id, note="", rows=(), students=None, new_rows=None, head=None):
    """Step 5: the rooms to check before they are used, one row per department, lab subject and room: Department, Lab
    subject ("Classroom" for a classroom), Room, Seats (blank when not known) and a Remove tick. `rows`
    ([(department, lab subject, room, seats)], a 5th Remove value optional) fills the boxes; `new_rows` empty ones follow
    (ROOM_ROWS when there are none, else ROOM_NEW). More than ROOM_PAGE rows are split into tabs. "Save and next" sends
    every row and their count as `step5_rooms`; "Add 10 more rows" (`step5_add`) sends them too and comes back with more
    empty rows."""
    s = surface_id
    rows = [tuple(r) + (False,) * (5 - len(r)) for r in rows][:ROOM_MAX]
    known = len(rows)
    new_rows = (ROOM_NEW if rows else ROOM_ROWS) if new_rows is None else new_rows
    rows += [("", "", "", "", False)] * max(0, min(new_rows, ROOM_MAX - len(rows)))
    count = len(rows)
    model, context = {}, {"prompt": "Save the rooms", "count": str(count)}
    for i, (dept, lab, room, seats, gone) in enumerate(rows, start=1):
        model.update({f"d{i}": str(dept or ""), f"l{i}": str(lab or ""), f"r{i}": str(room or ""),
                      f"s{i}": "" if seats is None else str(seats), f"x{i}": bool(gone)})
        for key in ("d", "l", "r", "s", "x"):
            context[f"{key}{i}"] = {"path": f"/step5/{key}{i}"}
    need = f" Each section needs its own classroom with at least {students} seats." if students else ""
    comps = [{"id": f"{s}-h", "component": "Text", "text": head or ("Which rooms can these sections use?" + need)},
             {"id": f"{s}-ways", "component": "Text", "text": "One row per department, lab subject and room (Lab subject is "
              "\"Classroom\" for a classroom). Change any box, add rooms in the New rows tab, or tick Remove; every room "
              "needs its seats before you can go on. You can also upload or paste your rooms file in the chat. Nothing is used until you "
              "press Save and next."}]
    body = [f"{s}-h", f"{s}-ways"]
    if note:
        comps.append({"id": f"{s}-note", "component": "Text", "text": note})
        body.append(f"{s}-note")
    row_ids, new_ids = [], []
    for i in range(1, count + 1):
        comps += [{"id": f"{s}-row{i}", "component": "Row",
                   "children": [f"{s}-d{i}", f"{s}-l{i}", f"{s}-r{i}", f"{s}-s{i}", f"{s}-x{i}"]},
                  {"id": f"{s}-d{i}", "component": "MaterialInput", "label": "Department", "placeholder": "CSE",
                   "value": {"path": f"/step5/d{i}"}},
                  {"id": f"{s}-l{i}", "component": "MaterialInput", "label": "Lab subject", "placeholder": "C lab or Classroom",
                   "value": {"path": f"/step5/l{i}"}},
                  {"id": f"{s}-r{i}", "component": "MaterialInput", "label": "Room", "placeholder": "A101",
                   "value": {"path": f"/step5/r{i}"}},
                  {"id": f"{s}-s{i}", "component": "MaterialInput", "type": "number", "label": "Seats", "value": {"path": f"/step5/s{i}"}},
                  {"id": f"{s}-x{i}", "component": "MaterialCheckbox", "label": "Remove", "checked": {"path": f"/step5/x{i}"}}]
        (row_ids if i <= known else new_ids).append(f"{s}-row{i}")
    if row_ids:  # the rows in tabs of ROOM_PAGE, then a tab of empty rows for new ones: tabs switch without a message
        tabs = []
        for n, first in enumerate(range(0, len(row_ids), ROOM_PAGE)):
            part = row_ids[first:first + ROOM_PAGE]
            comps += [{"id": f"{s}-pcol{n}", "component": "MaterialColumn", "children": part},
                      {"id": f"{s}-ptab{n}", "component": "MaterialTab", "label": f"Rows {first + 1}–{first + len(part)}",
                       "children": [f"{s}-pcol{n}"]}]
            tabs.append(f"{s}-ptab{n}")
        if new_ids:
            comps += [{"id": f"{s}-ncol", "component": "MaterialColumn", "children": new_ids},
                      {"id": f"{s}-ntab", "component": "MaterialTab", "label": "New rows", "children": [f"{s}-ncol"]}]
            tabs.append(f"{s}-ntab")
        comps.append({"id": f"{s}-pages", "component": "MaterialTabs", "children": tabs})
        body.append(f"{s}-pages")
    else:
        body += new_ids
    buttons = []
    if count < ROOM_MAX:
        comps += _button(f"{s}-add", f"Add {ROOM_NEW} more rows", "step5_add", {**context, "prompt": "More rows for new rooms"}, False)
        buttons.append(f"{s}-add")
    comps += _button(f"{s}-next", "Save and next", "step5_rooms", context)
    comps.append({"id": f"{s}-buttons", "component": "Row", "children": buttons + [f"{s}-next"]})
    body.append(f"{s}-buttons")
    return _panel(s, "Step 5 · Rooms", "Check the rooms, then Save and next", body, comps, {"step5": model}, current=5)


def typed_rooms(context):
    """The rows as typed, [(department, lab subject, room, seats, remove)], from a rooms form button (`count` rows; without
    it, every r1, r2 ... sent). An older press with a Classroom/Lab toggle (t1 ...) and no lab subject gives "Classroom" or
    "Lab"."""
    count = _whole(str(context.get("count") or ""))
    if count is None:
        count = max([int(k[1:]) for k in context if re.fullmatch(r"r\d+", k)] or [0])
    count = max(0, min(count, ROOM_MAX))
    out = []
    for i in range(1, count + 1):
        lab = str(context.get(f"l{i}") or "").strip()
        if not lab and f"t{i}" in context:
            lab = "Lab" if str(context.get(f"t{i}") or "").strip().lower() == "lab" else "Classroom"
        out.append((str(context.get(f"d{i}") or "").strip(), lab, str(context.get(f"r{i}") or "").strip(),
                    str(context.get(f"s{i}") or "").strip(), _checked(context.get(f"x{i}"))))
    return out


def is_classroom_word(lab):
    return str(lab or "").strip().casefold() in CLASSROOM_WORDS


def read_rooms(context):
    """([{department, lab, room, seats}], [problems], [removed room names]) from a step5_rooms press. A row needs a room;
    seats are blank (not known) or from 1 to 500; one room has one number of seats; a row is not given twice. A row with no
    room and no seats is left out; a row ticked Remove is not kept."""
    rows, problems, seen, removed, seats_of = [], [], set(), [], {}
    for i, (dept, lab, name, raw, gone) in enumerate(typed_rooms(context), start=1):
        if not name and not raw:
            continue
        if gone:
            if name:
                removed.append(name)
            continue
        if not name:
            problems.append(f"row {i}: give the room")
            continue
        seats = _whole(raw) if raw else None
        if raw and (seats is None or not 1 <= seats <= 500):
            problems.append(f"{name}: seats must be a number from 1 to 500, or blank")
            continue
        lab = "Classroom" if is_classroom_word(lab) else lab
        key = (dept.casefold(), lab.casefold(), name.casefold())
        if key in seen:
            problems.append(f"{name} ({lab}{', ' + dept if dept else ''}) is given twice")
            continue
        seen.add(key)
        if seats is not None:
            if seats_of.get(name.casefold(), seats) != seats:
                problems.append(f"{name} has two seat numbers ({seats_of[name.casefold()]} and {seats}): give one")
                continue
            seats_of[name.casefold()] = seats
        rows.append({"department": dept, "lab": lab, "room": name, "seats": seats})
    for r in rows:  # a room's seats given on one of its rows count for all of them
        if r["seats"] is None:
            r["seats"] = seats_of.get(r["room"].casefold())
    if not rows and not removed and not problems:
        problems.append("give at least one room")
    return rows, problems, removed


# --- step 4: subjects -----------------------------------------------------------------------------------------------------

SUBJECT_ROWS = 40  # the most rows the form shows


def subjects_form(surface_id, branches, note="", rows=(), groups=None):
    """Step 4: how to give the subjects (upload, paste, or these boxes), and one row of boxes per subject: name, periods a
    week, theory or lab, the branch when there are several, and Remove. "Add subject" adds an empty row. `rows`
    ([(name, periods, type, branch)]) fills the boxes; with none there is one empty row. Every button sends all the boxes
    and their count: Next as `step4_subjects`, Remove as `step4_remove` (with `remove`: the row), Add as `step4_add`.
    `groups` ({(branch, name): who takes it}, when sections take different subjects) puts a heading above each group."""
    s = surface_id
    branches = list(branches) or [""]
    rows = list(rows)[:SUBJECT_ROWS] or [("", "", "theory", branches[0])]
    count = len(rows)
    model = {}
    for i, (name, periods, kind, branch) in enumerate(rows, start=1):
        model[f"n{i}"], model[f"p{i}"] = str(name or ""), str(periods or "")
        model[f"t{i}"] = kind if kind in ("theory", "lab") else "theory"
        model[f"b{i}"] = branch if branch in branches else branches[0]
    comps = [{"id": f"{s}-h", "component": "Text", "text": f"Which subjects do {', '.join(b for b in branches if b)} study this semester?"},
             {"id": f"{s}-ways", "component": "Text", "text": "Upload your subjects file (Excel or CSV) in the chat, paste the subjects "
              "table in the chat, or type them below. Columns: Programme, Subject code, Name, Type (theory or lab), Periods per "
              "week. Remove takes a subject out; the list you save is the whole list for these branches."}]
    body = [f"{s}-h", f"{s}-ways"]
    if note:
        comps.append({"id": f"{s}-note", "component": "Text", "text": note})
        body.append(f"{s}-note")
    context = {"prompt": "Next", "count": str(count)}
    several, heading = len(branches) > 1, None
    for i in range(1, count + 1):
        for key in ("n", "p", "t", "b"):
            context[f"{key}{i}"] = {"path": f"/step4/{key}{i}"}
    for i in range(1, count + 1):
        row = [f"{s}-n{i}", f"{s}-p{i}", f"{s}-t{i}"] + ([f"{s}-b{i}"] if several else []) + [f"{s}-x{i}"]
        comps += [{"id": f"{s}-row{i}", "component": "Row", "children": row},
                  {"id": f"{s}-n{i}", "component": "MaterialInput", "label": f"Subject {i}", "placeholder": "Mathematics-I",
                   "value": {"path": f"/step4/n{i}"}},
                  {"id": f"{s}-p{i}", "component": "MaterialInput", "type": "number", "label": "Periods a week",
                   "value": {"path": f"/step4/p{i}"}},
                  {"id": f"{s}-t{i}", "component": "MaterialButtonToggle", "value": {"path": f"/step4/t{i}"},
                   "options": [{"label": "Theory", "value": "theory"}, {"label": "Lab", "value": "lab"}]}]
        if several:
            comps.append({"id": f"{s}-b{i}", "component": "MaterialSelect", "label": "Branch", "value": {"path": f"/step4/b{i}"},
                          "options": [{"label": b, "value": b} for b in branches]})
        comps += _button(f"{s}-x{i}", "Remove", "step4_remove", {**context, "prompt": f"Remove subject {i}", "remove": str(i)}, False)
        if groups:
            name, _, _, branch = rows[i - 1]
            group = groups.get((str(branch or branches[0]).casefold(), str(name or "").strip().casefold()), "New subjects, for all sections")
            if group != heading:
                comps.append({"id": f"{s}-g{i}", "component": "Text", "variant": "h3", "text": group})
                body.append(f"{s}-g{i}")
            heading = group
        body.append(f"{s}-row{i}")
    buttons = []
    if count < SUBJECT_ROWS:
        comps += _button(f"{s}-add", "Add subject", "step4_add", {**context, "prompt": "Add a subject"}, False)
        buttons.append(f"{s}-add")
    comps += _button(f"{s}-next", "Save and place", "step4_subjects", context)
    comps.append({"id": f"{s}-buttons", "component": "Row", "children": buttons + [f"{s}-next"]})
    body.append(f"{s}-buttons")
    return _panel(s, "Step 4 · Subjects", "Give the subjects of these branches", body, comps, {"step4": model}, current=4)


def typed_subjects(context):
    """The rows as typed in the boxes, [(name, periods, type, branch)], from any step 4 button press."""
    count = _whole(str(context.get("count") or "")) or 0
    count = max(0, min(count, SUBJECT_ROWS))
    return [(str(context.get(f"n{i}") or ""), str(context.get(f"p{i}") or ""), str(context.get(f"t{i}") or "theory"),
             str(context.get(f"b{i}") or "")) for i in range(1, count + 1)]


def read_subjects(context, branches):
    """([{programme, name, type, periods_per_week}], [problems]) from a step4_subjects press. A row needs a name and 1 to 12
    periods a week; the same name and type is not given twice for one branch."""
    branches = list(branches)
    found, problems, seen = [], [], set()
    for i, (name, raw, kind, branch) in enumerate(typed_subjects(context), start=1):
        name, raw = name.strip(), raw.strip()
        if not name and not raw:
            continue
        periods = _whole(raw)
        if not name:
            problems.append(f"row {i}: give the subject's name")
            continue
        if periods is None or not 1 <= periods <= 12:
            problems.append(f"{name}: periods a week must be a number from 1 to 12")
            continue
        kind = "lab" if kind.strip().lower() == "lab" else "theory"
        branch = branch.strip()
        branch = next((b for b in branches if b.casefold() == branch.casefold()), branches[0] if branches else branch)
        key = (branch.casefold(), name.casefold(), kind)
        if key in seen:
            problems.append(f"{name} ({kind}) is given twice")
            continue
        seen.add(key)
        found.append({"programme": branch, "name": name, "type": kind, "periods_per_week": periods})
    if not found and not problems:
        problems.append("give at least one subject")
    return found, problems


# --- step 6: teachers -----------------------------------------------------------------------------------------------------
def faculty_list(surface_id, head, lines, table=None, ready=True, go="Next: give teachers and check", doubts=None):
    """Step 6a: the faculty who teach the chosen subjects (what they teach, their weekly hours, hours given so far) and how to
    change them. Next (`step6_check`) gives the classes their teachers and checks the rules."""
    s = surface_id
    comps, body = [{"id": f"{s}-h", "component": "Text", "text": head}], [f"{s}-h"]
    for i, line in enumerate(lines):
        comps.append({"id": f"{s}-n{i}", "component": "Text", "text": line})
        body.append(f"{s}-n{i}")
    extra, ids, model = decision_block(s, doubts)
    comps += extra
    body += ids
    if table:
        comps.append({"id": f"{s}-t", "component": "DataTable", "searchable": len(table["rows"]) > LONG, **table})
        body.append(f"{s}-t")
    comps += _button(f"{s}-back", "Change subjects", "step4_change", {"prompt": "Change subjects"}, primary=False)
    comps += _button(f"{s}-edit", "Add or change teachers", "step6_edit", {"prompt": "Add or change teachers"}, primary=False)
    names = [f"{s}-back", f"{s}-edit"]
    if ready:
        comps += _button(f"{s}-go", go, "step6_check", {"prompt": go})
        names.append(f"{s}-go")
    comps.append({"id": f"{s}-buttons", "component": "Row", "children": names})
    body.insert(0, f"{s}-buttons")
    return _panel(s, "Step 6 · Teachers", head, body, comps, model, current=6)


FACULTY_PAGE = 20  # teachers in one tab of the faculty form
FACULTY_MAX = 300  # the most rows the form holds
NEW_ROWS = 10  # empty rows for new teachers, in their own tab


def faculty_form(surface_id, rows, note="", subjects_line="", new_rows=NEW_ROWS):
    """Step 6: one row of boxes per teacher: name, theory subjects and lab subjects (codes or names, comma-separated), theory
    and lab hours a week, and a Remove tick. A row with an ID is that teacher; a row without one is a new teacher, and
    `new_rows` empty ones follow the teachers. More than FACULTY_PAGE rows are split into tabs (1-20, 21-40 ...), which
    switch on the screen without a message. `rows` ([(id, name, theory, labs, theory hours, lab hours, remove)]) fills the
    boxes. Save sends every row as `step6_save`; "Add 10 more rows" (`step6_add`) sends them too and comes back with more
    empty rows."""
    s = surface_id
    rows = [tuple(r) + (False,) * (7 - len(r)) for r in rows][:FACULTY_MAX]
    rows += [("", "", "", "", "", "", False)] * max(0, min(new_rows, FACULTY_MAX - len(rows)))
    count = len(rows)
    model, context = {}, {"prompt": "Save", "count": str(count)}
    for i, (tid, name, theory, labs, th, lh, gone) in enumerate(rows, start=1):
        model.update({f"n{i}": str(name or ""), f"ts{i}": str(theory or ""), f"ls{i}": str(labs or ""),
                      f"th{i}": "" if th is None else str(th), f"lh{i}": "" if lh is None else str(lh), f"x{i}": bool(gone)})
        context[f"i{i}"] = str(tid or "")
        for key in ("n", "ts", "ls", "th", "lh", "x"):
            context[f"{key}{i}"] = {"path": f"/step6/{key}{i}"}
    comps = [{"id": f"{s}-h", "component": "Text", "text": "Add a teacher in the New teachers tab (empty rows are left out), or change what a teacher "
              "teaches and their hours a week. Subjects are codes or names, comma-separated. Tick Remove to take a teacher "
              "out. Nothing is saved until you press Save. You can also upload or paste the whole faculty sheet in the chat."}]
    body = [f"{s}-h"]
    if subjects_line:
        comps.append({"id": f"{s}-subs", "component": "Text", "text": subjects_line})
        body.append(f"{s}-subs")
    if note:
        comps.append({"id": f"{s}-note", "component": "Text", "text": note})
        body.append(f"{s}-note")
    row_ids, new_ids = [], []
    for i, (tid, *_rest) in enumerate(rows, start=1):
        comps += [{"id": f"{s}-row{i}", "component": "Row",
                   "children": [f"{s}-id{i}", f"{s}-n{i}", f"{s}-ts{i}", f"{s}-ls{i}", f"{s}-th{i}", f"{s}-lh{i}", f"{s}-x{i}"]},
                  {"id": f"{s}-id{i}", "component": "Text", "text": tid or "New"},
                  {"id": f"{s}-n{i}", "component": "MaterialInput", "label": "Name", "value": {"path": f"/step6/n{i}"}},
                  {"id": f"{s}-ts{i}", "component": "MaterialInput", "label": "Theory subjects", "placeholder": "26BEPHY101, Maths",
                   "value": {"path": f"/step6/ts{i}"}},
                  {"id": f"{s}-ls{i}", "component": "MaterialInput", "label": "Lab subjects", "value": {"path": f"/step6/ls{i}"}},
                  {"id": f"{s}-th{i}", "component": "MaterialInput", "type": "number", "label": "Theory h/week",
                   "value": {"path": f"/step6/th{i}"}},
                  {"id": f"{s}-lh{i}", "component": "MaterialInput", "type": "number", "label": "Lab h/week",
                   "value": {"path": f"/step6/lh{i}"}},
                  {"id": f"{s}-x{i}", "component": "MaterialCheckbox", "label": "Remove", "checked": {"path": f"/step6/x{i}"}}]
        (row_ids if tid else new_ids).append(f"{s}-row{i}")
    if row_ids:  # the teachers in tabs of FACULTY_PAGE, then a tab of empty rows for new ones: tabs switch without a message
        tabs = []
        for n, start in enumerate(range(0, len(row_ids), FACULTY_PAGE)):
            part = row_ids[start:start + FACULTY_PAGE]
            comps += [{"id": f"{s}-pcol{n}", "component": "MaterialColumn", "children": part},
                      {"id": f"{s}-ptab{n}", "component": "MaterialTab", "label": f"{start + 1}–{start + len(part)}",
                       "children": [f"{s}-pcol{n}"]}]
            tabs.append(f"{s}-ptab{n}")
        if new_ids:
            comps += [{"id": f"{s}-ncol", "component": "MaterialColumn", "children": new_ids},
                      {"id": f"{s}-ntab", "component": "MaterialTab", "label": "New teachers", "children": [f"{s}-ncol"]}]
            tabs.append(f"{s}-ntab")
        comps.append({"id": f"{s}-pages", "component": "MaterialTabs", "children": tabs})
        body.append(f"{s}-pages")
    else:
        body += new_ids
    buttons = []
    if count < FACULTY_MAX:
        comps += _button(f"{s}-add", f"Add {NEW_ROWS} more rows", "step6_add", {**context, "prompt": "More rows for new teachers"}, False)
        buttons.append(f"{s}-add")
    comps += _button(f"{s}-save", "Save", "step6_save", context)
    comps.append({"id": f"{s}-buttons", "component": "Row", "children": buttons + [f"{s}-save"]})
    body.append(f"{s}-buttons")
    return _panel(s, "Step 6 · Teachers", "Add or change teachers", body, comps, {"step6": model}, current=6)


def typed_faculty(context):
    """The rows as typed, [(id, name, theory, labs, theory hours, lab hours, remove)], from a faculty form button."""
    count = max(0, min(_whole(str(context.get("count") or "")) or 0, FACULTY_MAX))
    return [tuple(str(context.get(f"{k}{i}") or "").strip() for k in ("i", "n", "ts", "ls", "th", "lh"))
            + (_checked(context.get(f"x{i}")),) for i in range(1, count + 1)]


def _list(text):
    return [part.strip() for part in re.split(r"[,;\n]", str(text or "")) if part.strip()]


def read_faculty_rows(rows):
    """([{faculty_id, name, theory_subjects, lab_subjects, theory_hours, lab_hours}], [problems]) from typed rows
    [(id, name, theory, labs, theory hours, lab hours, remove)]. A row needs a name and hours a week from 0 to 60 (empty is
    0); a row ticked Remove, or a fully empty new row, is left out."""
    found, problems = [], []
    for i, (tid, name, theory, labs, th, lh, *more) in enumerate(rows, start=1):
        if (more and more[0]) or (not tid and not any((name, theory, labs, th, lh))):
            continue  # ticked Remove, or an empty new row
        who = name or tid or f"row {i}"
        if not name:
            problems.append(f"row {i}: give the teacher's name")
            continue
        hours = {}
        for key, raw in (("theory_hours", th), ("lab_hours", lh)):
            value = _whole(raw) if raw else 0
            if value is None or not 0 <= value <= 60:
                problems.append(f"{who}: {key.replace('_', ' ')} must be a number from 0 to 60")
            hours[key] = value
        if len(problems) and problems[-1].startswith(f"{who}:"):
            continue
        found.append({"faculty_id": tid or None, "name": name, "theory_subjects": _list(theory), "lab_subjects": _list(labs), **hours})
    return found, problems
