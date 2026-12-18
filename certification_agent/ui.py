"""Screens in the Gemini Enterprise chat: A2UI v0.9 with Gemini Enterprise's own catalog.

Built by the program from saved data, never by the model, so no value can change on the
way. No ADK and no I/O here. The pattern is copied from the timetable builder
(timetable_agent/timetable_builder/ui/screens.py, branch feature/timetable-builder):

- the course list is a Canvas (Gemini Enterprise's side panel beside the chat) holding a
  DataTable, with Enroll and Unenroll buttons on every row;
- confirmations are inline buttons in the chat.

A button press reaches the agent as an inline text/plain blob that holds the A2A DataPart
between <a2a_datapart_json> tags; `user_action` reads it back.
"""

import json
import re

MIME = "application/json+a2ui"
VERSION = "v0.9"
CATALOG = "https://www.gstatic.com/vertexaisearch/a2ui/v0_9/gemini_enterprise_composite_catalog.json"
EXTENSION = "https://a2ui.org/a2a-extension/a2ui/v0.9"  # announced in agent_card.json

# Gemini Enterprise's own words that travel next to a button press.
ACTION_PLACEHOLDER = "User action triggered."


def _msg(kind: str, body: dict) -> dict:
    return {"version": VERSION, kind: body}


def surface(surface_id: str, components: list[dict]) -> list[dict]:
    """[A2UI messages] that create a surface and fill it. One component must have id `root`."""
    return [_msg("createSurface", {"surfaceId": surface_id, "catalogId": CATALOG}),
            _msg("updateComponents", {"surfaceId": surface_id, "components": components})]


def a2ui_parts(messages: list[dict]):
    """A2UI messages as parts that ADK turns into A2A DataParts."""
    from google.genai import types

    parts = []
    for message in messages:
        payload = json.dumps({"data": message, "metadata": {"mimeType": MIME}}).encode()
        parts.append(types.Part(inline_data=types.Blob(
            mime_type="text/plain", data=b"<a2a_datapart_json>" + payload + b"</a2a_datapart_json>")))
    return parts


# --- the way back: a button press -------------------------------------------------------------------------------------

def _action_of(payload) -> dict | None:
    """{name, context} from a client message: v0.9 {"version", "action": {...}} or v0.8 {"userAction": {...}}."""
    if not isinstance(payload, dict):
        return None
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    action = data.get("action") if isinstance(data.get("action"), dict) else data.get("userAction")
    if not isinstance(action, dict) or not action.get("name"):
        return None
    context = action.get("context") if isinstance(action.get("context"), dict) else {}
    return {"name": str(action["name"]), "context": context}


def user_action(parts) -> dict | None:
    """The button action sent with this message, or None."""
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


def is_action_part(part) -> bool:
    blob = getattr(part, "inline_data", None)
    return blob is not None and bool(blob.data) and blob.data.lstrip().startswith(b"<a2a_datapart_json>")


# --- screens --------------------------------------------------------------------------------------------------------------

# The look of the timetable builder's panels: Gemini Enterprise's own Material components, with the same margins
# (paddingInline 24px, paddingBlock 8px, gap 12px), rounded buttons and soft coloured pills.
PAD = {"paddingInline": "24px", "paddingBlock": "8px", "gap": "12px"}
CARD_PAD = {"paddingInline": "20px", "paddingBlock": "16px", "gap": "10px"}
PILLS = {"good": ("#e6f4ea", "#137333"), "warn": ("#fef7e0", "#7a4a00"), "plain": ("#f1f3f4", "#3c4043")}


def _text(cid: str, text: str, hint: str = "body1") -> dict:
    return {"id": cid, "component": "MaterialText", "text": text, "usageHint": hint}


def _pill(cid: str, text: str, tone: str) -> dict:
    """A short label on a soft coloured background: green good, amber in progress, grey plain facts."""
    back, ink = PILLS[tone]
    return {"id": cid, "component": "MaterialText", "text": text, "usageHint": "body2",
            "style": {"backgroundColor": back, "color": ink, "borderRadius": "999px", "paddingInline": "12px",
                      "paddingBlock": "4px", "margin": "0", "whiteSpace": "nowrap", "fontWeight": "500"}}


def _button(cid: str, label: str, event: str, context: dict, look: str = "outlined", icon: str = "") -> dict:
    """Gemini Enterprise's rounded button: "filled" for the main action, "outlined" for the next, "text" for the rest.
    The label is also sent as `prompt`, the words Gemini Enterprise shows for the press."""
    return {"id": cid, "component": "MaterialButton", "label": label, "appearance": look,
            **({"leadingIcon": icon} if icon else {}),
            "action": {"event": {"name": event, "context": {**context, "prompt": label}}}}


def _button_row(surface_id: str, options: list[tuple[str, str, dict]], stacked: bool = False) -> tuple[list[dict], str]:
    comps, ids = [], []
    for i, (label, event, context) in enumerate(options, start=1):
        comps.append(_button(f"{surface_id}-b{i}", label, event, context, "filled" if i == 1 else "outlined"))
        ids.append(f"{surface_id}-b{i}")
    row = {"id": f"{surface_id}-row", "component": "MaterialColumn" if stacked else "MaterialRow",
           "align": "start" if stacked else "center", "style": {"gap": "12px"}, "children": ids}
    return comps + [row], row["id"]


def buttons(surface_id: str, text: str, options: list[tuple[str, str, dict]], stacked: bool = False) -> list[dict]:
    """[A2UI messages]: one rounded button per option, inline in the chat, with `text` above them when given.
    Leave `text` empty when the same sentence is already sent as chat text, or it shows twice.
    options: (label, event name, event context). The first button is the main one.
    `stacked`: one under the other, for long labels that would not fit side by side."""
    comps, row = _button_row(surface_id, options, stacked)
    body = []
    if text:
        comps.append(_text(f"{surface_id}-text", text))
        body.append(f"{surface_id}-text")
    comps.append({"id": "root", "component": "MaterialColumn", "align": "start", "style": {"gap": "12px"},
                  "children": body + [row]})
    return surface(surface_id, comps)


def question_card(surface_id: str, heading: str, title: str, detail: str = "",
                  options: list[tuple[str, str, dict]] | None = None, stacked: bool = False) -> list[dict]:
    """[A2UI messages]: one question (or result) as an outlined card in the chat. A small heading, the subject as a
    title, an optional detail line, then the buttons under a divider. With no `options` it is a result card.
    The card carries the whole question, so send no chat text beside it or it shows twice."""
    comps = [_text(f"{surface_id}-head", heading, "caption"), _text(f"{surface_id}-title", title, "h4")]
    body = [f"{surface_id}-head", f"{surface_id}-title"]
    if detail:
        comps.append(_text(f"{surface_id}-detail", detail))
        body.append(f"{surface_id}-detail")
    if options:
        row_comps, row = _button_row(surface_id, options, stacked)
        comps += row_comps + [{"id": f"{surface_id}-line", "component": "MaterialDivider"}]
        body += [f"{surface_id}-line", row]
    comps.append({"id": f"{surface_id}-col", "component": "MaterialColumn", "align": "start",
                  "style": dict(CARD_PAD), "children": body})
    comps.append({"id": "root", "component": "MaterialCard", "appearance": "outlined", "children": [f"{surface_id}-col"]})
    return surface(surface_id, comps)


def _open_url(url: str) -> dict:
    """An action that opens a page in the browser. Google Skills refuses to be shown inside another site
    (X-Frame-Options), so the student opens it in a new tab, where they are already signed in."""
    return {"functionCall": {"call": "openUrl", "args": {"url": url}}}


def _tab(surface_id: str, key: str, paths: list[dict], actions: list[dict], empty: str) -> tuple[list[dict], str]:
    """A tab's components and the id of its content: a table of `paths` with the `actions` on each row,
    or a sentence when there is nothing to list."""
    cid = f"{surface_id}-{key}"
    if not paths:
        return [_text(cid, empty)], cid
    rows = [{"id": str(p["id"]), "course": p["name"], "activities": str(p.get("activities") or ""),
             "url": p.get("url") or ""} for p in paths]
    columns = [
        {"header": "Path", "field": "id"},
        {"header": "Certification", "field": "course"},
        {"header": "Courses", "field": "activities"},
        {"header": "", "field": "act", "actions": actions},
        {"header": "Google Skills", "field": "link",
         "actions": [{"label": "View", "leadingIcon": "open_in_new", "action": _open_url("$row.url")}]},
    ]
    return [{"id": cid, "component": "DataTable", "columns": columns, "rows": rows,
             "searchable": len(rows) > 6, "searchPlaceholder": "Search a certification"}], cid


def course_panel(surface_id: str, paths: list[dict], enrolled: set[str], note: str = "") -> list[dict]:
    """[A2UI messages]: the side panel. Two tabs act as the filter: "Not enrolled" (first, so the default) with
    Enroll on each row, and "Enrolled" with Open and Unenroll. A row only shows the buttons that apply to it."""
    mine = [p for p in paths if str(p["id"]) in enrolled]
    others = [p for p in paths if str(p["id"]) not in enrolled]
    enroll = {"label": "Enroll", "leadingIcon": "add",
              "action": {"event": {"name": "enroll", "context": {"path_id": "$row.id"}}}}
    unenroll = {"label": "Unenroll", "leadingIcon": "remove",
                "action": {"event": {"name": "unenroll", "context": {"path_id": "$row.id"}}}}
    open_ = {"label": "Open", "leadingIcon": "open_in_new",
             "action": {"event": {"name": "open", "context": {"path_id": "$row.id"}}}}
    comps_a, id_a = _tab(surface_id, "open", others, [enroll], "You are enrolled in every certification.")
    comps_b, id_b = _tab(surface_id, "mine", mine, [open_, unenroll],
                         "You are not enrolled in anything yet. Open Not enrolled to pick one.")
    summary = f"{len(mine)} enrolled · {len(others)} not enrolled"
    comps, body = comps_a + comps_b, []
    if note:
        comps.append(_pill(f"{surface_id}-note", note, "good"))
        comps.append({"id": f"{surface_id}-note-r", "component": "MaterialRow", "children": [f"{surface_id}-note"]})
        body.append(f"{surface_id}-note-r")  # a pill keeps its own width inside a row
    comps += [
        _text(f"{surface_id}-sum", summary, "h2"),
        {"id": f"{surface_id}-tabs", "component": "Tabs", "tabs": [
            {"title": f"Not enrolled ({len(others)})", "child": id_a},
            {"title": f"Enrolled ({len(mine)})", "child": id_b}]},
        {"id": f"{surface_id}-col", "component": "MaterialColumn", "style": dict(PAD),
         "children": body + [f"{surface_id}-sum", f"{surface_id}-tabs"]},
        {"id": "root", "component": "Canvas", "cardTitle": "Certifications", "cardDescription": summary,
         "cardIcon": "school", "autoOpen": True, "children": [f"{surface_id}-col"]},
    ]
    return surface(surface_id, comps)


_STATUS_TEXT = {"not_started": "Not started", "in_progress": "In progress", "completed": "✅ Completed"}
_SOURCE_TEXT = {"none": "—", "screenshot": "Student-shown"}


def _shown_date(iso: str | None) -> str:
    """'2026-12-17' as '17 Dec'; anything else as it is."""
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    try:
        year, month, day = (iso or "").split("-")
        return f"{int(day)} {months[int(month) - 1]}"
    except (ValueError, IndexError):
        return iso or ""


def progress_panel(surface_id: str, path: dict, rows: list[dict], summary: str, note: str = "") -> list[dict]:
    """[A2UI messages]: one certification's courses with the student's progress, in the side panel.
    `rows` come from progress.course_rows. Top: Back and Update progress. Then the certification's name, pills with
    the counts, and the table."""
    table_rows = []
    for r in rows:
        source = _SOURCE_TEXT.get(r["source"], r["source"])
        if r["source"] != "none" and r["as_of"]:
            source += f" · {_shown_date(r['as_of'])}"
        table_rows.append({"url": f"{path.get('url', '')}/course_templates/{r['id']}", "n": str(r["n"]), "course": r["name"], "status": _STATUS_TEXT.get(r["status"], r["status"]),
                           "percent": f"{r['percent']}%" if r["status"] != "not_started" else "—", "source": source})
    columns = [{"header": "#", "field": "n"}, {"header": "Course", "field": "course"},
               {"header": "Status", "field": "status"}, {"header": "Progress", "field": "percent"},
               {"header": "Source", "field": "source"},
               {"header": "Google Skills", "field": "link",
                "actions": [{"label": "Open", "leadingIcon": "open_in_new", "action": _open_url("$row.url")}]}]
    total = len(rows) or 1
    done = sum(1 for r in rows if r["status"] == "completed")
    started = sum(1 for r in rows if r["status"] == "in_progress")
    pills = [_pill(f"{surface_id}-p1", f"{done} of {len(rows)} completed", "good" if rows and done == len(rows) else "plain"),
             _pill(f"{surface_id}-p2", f"{round(100 * done / total)}%", "plain")]
    if started:
        pills.append(_pill(f"{surface_id}-p3", f"{started} in progress", "warn"))
    pid = str(path["id"])
    comps = [_button(f"{surface_id}-back", "Back", "back", {"path_id": pid}, "text", "arrow_back"),
             _button(f"{surface_id}-upd", "Update progress", "update_help", {"path_id": pid}, "filled", "add_photo_alternate"),
             {"id": f"{surface_id}-go", "component": "MaterialButton", "label": "Open on Google Skills",
              "appearance": "outlined", "leadingIcon": "open_in_new", "action": _open_url(path.get("url", ""))},
             {"id": f"{surface_id}-actions", "component": "MaterialRow", "align": "center",
              "style": {"gap": "12px", "flexWrap": "wrap"},
              "children": [f"{surface_id}-back", f"{surface_id}-upd", f"{surface_id}-go"]},
             _text(f"{surface_id}-h", path["name"], "h2"),
             {"id": f"{surface_id}-pills", "component": "MaterialRow", "align": "center",
              "style": {"gap": "8px", "flexWrap": "wrap"}, "children": [p["id"] for p in pills]},
             {"id": f"{surface_id}-table", "component": "DataTable", "columns": columns, "rows": table_rows,
              "searchable": len(table_rows) > 8, "searchPlaceholder": "Search a course"}] + pills
    body = [f"{surface_id}-actions", f"{surface_id}-h", f"{surface_id}-pills"]
    if note:
        comps += [_pill(f"{surface_id}-note", note, "good"),
                  {"id": f"{surface_id}-note-r", "component": "MaterialRow", "children": [f"{surface_id}-note"]}]
        body.append(f"{surface_id}-note-r")
    comps += [{"id": f"{surface_id}-col", "component": "MaterialColumn", "style": dict(PAD),
               "children": body + [f"{surface_id}-table"]},
              {"id": "root", "component": "Canvas", "cardTitle": path["name"], "cardDescription": summary,
               "cardIcon": "school", "autoOpen": True, "children": [f"{surface_id}-col"]}]
    return surface(surface_id, comps)
