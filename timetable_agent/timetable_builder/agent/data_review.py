"""The data panel (sheets, rows, edits) and the words the agent says after an upload: what was read, what is missing."""
from google.genai import types

from timetable_builder.agent.panel import XLSX, a2ui_parts, next_surface
from timetable_builder.agent.state import data_of
from timetable_builder.engine import session as tools
from timetable_builder.engine.data import combine_inputs
from timetable_builder.ui import screens
from timetable_builder.ui import sheet_page


PANEL_ACTIONS = ("edit_row", "save_row", "open_sheet")


def _page(state):
    return sheet_page.page_data(data_of(state), tools._open(state), state.get("scope"), every_column=True)


def sheet_messages(state, note=""):
    """The data in the side panel (Gemini Enterprise's own table, one tab per sheet), built by the program from the session."""
    return screens.data_panel(next_surface(state, "sheet"), _page(state), note)


def _row_of(page, sheet_key, number):
    for sheet in page["sheets"]:
        if sheet["key"] == sheet_key:
            for row in sheet["rows"]:
                if str(screens.line(row["n"])) == str(number).strip():  # the Excel line number
                    return sheet, row
    return None, None


def panel_reply(state, name, context):
    """A press in the side panel, handled by the program (no AI): Edit opens that row as a form, Save keeps the changed boxes
    and checks again, Back reopens the table."""
    def reply(text, messages):
        return types.Content(role="model", parts=[types.Part(text=text)] + a2ui_parts(messages))
    if name == "open_sheet":
        return reply("The data is open beside the chat.", sheet_messages(state))
    sheet, row = _row_of(_page(state), context.get("sheet"), context.get("row"))
    if row is None:
        return reply("I could not find that row any more — here is the data again.", sheet_messages(state))
    if name == "edit_row":
        return reply(f"Row {screens.line(row['n'])} of {sheet['title'].lower()} is open beside the chat. Change the boxes, then press **Save**.",
                     screens.edit_form(next_surface(state, "row"), sheet, row))
    rows, changed = screens.save_edits(data_of(state), sheet["key"], {row["n"]: screens.form_values(context)})
    if changed:
        state["inputs"] = combine_inputs.replace_kinds(state["inputs"], {sheet["key"]: rows}, "changes in the side panel")
        for key in tools.new_state():
            state[key] = state[key]
    left = len(tools._open(state))
    note = (f"✅ Saved {changed} change{'s' if changed != 1 else ''} in row {screens.line(row['n'])}. " if changed else "Nothing was changed. ") + \
           (f"{left} thing{'s' if left != 1 else ''} still to look at." if left else "No problems left. 🎉")
    return reply(note, sheet_messages(state, note))


def brief(result):
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error")}
    return {"ok": True, "review_file": result.get("review_file"), "added": result.get("added"), "merged": result.get("merged"),
            "conflicts": result.get("conflicts") or 0,
            "problems": len(result.get("problems") or [])}


def _step_words(following) -> str:
    if following == "scope":
        return "Tell you the academic year, year of study, semester and branches"
    if following == "branches":
        return "Tell you which branches we are building"
    for part in ("faculty", "subjects", "sections", "students"):
        if following.startswith(part + " of "):
            return f"Give the {following}"
    return following[0].upper() + following[1:]


def upload_choices(state, summary) -> str:
    return "**What would you like to do?**\n" + "\n".join(f"{n}. {o}" for n, o in enumerate(choice_list(state, summary), start=1))


def choice_list(state, summary) -> list:
    full = {**tools.new_state(), **{key: state[key] for key in tools.new_state() if key in state}}
    following = tools.show_checklist(full)["next"]
    review = summary.get("review") or {}
    if review.get("file"):
        options = ["I'll fix the Excel file and upload it back *(suggested)*", "Show me the problems as a list"]
        if not following.startswith(("answer the doubts", "done", "look at the doubts")):
            options.append(_step_words(following))
    elif following == "done":
        options = ["Carry on with the steps in the panel *(suggested)*", "Show me the checklist again"]
    else:
        options = [f"{_step_words(following)} *(suggested)*", "Show me the checklist again"]
    return options


async def save_review(context, state) -> dict:
    """Make the review file and, when it has anything coloured, attach it to the chat as an Excel file. Returns what to tell
    the coordinator."""
    made = tools.make_review_file(state)
    if not made.get("ok"):
        return {"ok": False}
    problems = bool(made["red"] or made["yellow"])
    if problems:
        with open(made["path"], "rb") as handle:
            await context.save_artifact(made["file"], types.Part.from_bytes(data=handle.read(), mime_type=XLSX))
    return {"ok": True, "file": made["file"] if problems else None, "red": made["red"], "yellow": made["yellow"],
            "missing": made["missing"], "path": made["path"]}


def _n(count, word):
    return f"{count} {word}{'' if count == 1 else 's'}"


def upload_reply(state) -> str:
    """The reply to an upload, written by the program: what was read, the review file, the checklist. Empty when nothing came."""
    report = state.get("upload_report") or []
    if not report:
        return ""
    lines, summary = [], next((r for r in report if r.get("summary")), {})
    read = [r for r in report if not r.get("summary")]
    if summary.get("review_file_back"):
        lines.append("✅ I read your corrected file and checked everything again.")
    else:
        names = ", ".join(r["file"] for r in read if r.get("ok"))
        if names:
            lines.append(f"✅ I read {names}.")
    for r in read:
        if not r.get("ok"):
            lines.append(f"❌ I could not read {r['file']}: {r.get('error')}")
    review = summary.get("review") or {}
    if review.get("file"):
        lines += ["", f"📄 **I put all the data in one Excel file: {review['file']}** (attached).",
                  f"- 🟥 {_n(review['red'], 'red cell')} must be fixed, 🟨 {_n(review['yellow'], 'yellow cell')} should be checked "
                  "(where a cell was blank and I had a safe default, I filled it in yellow).",
                  "- Each coloured cell has a remark saying what is wrong and why.",
                  "- Fix them in the file, upload it back here and say **updated**. I will check it again."]
    elif review.get("ok") and not summary.get("review_file_back"):
        lines += ["", "🎉 I found no problems in the data."]
    elif review.get("ok"):
        lines += ["", "🎉 Nothing is coloured any more: every problem in the data is resolved."]
    full = {**tools.new_state(), **{key: state[key] for key in tools.new_state() if key in state}}
    lines += ["", tools.checklist_text(full)]
    return "\n".join(lines)


def upload_text(state) -> str:
    """For the model, in case it runs in a turn with files (it normally does not: the program replies itself)."""
    reply = upload_reply(state)
    return ("\n\nFiles came with this message and were ALREADY read by the program; it has replied:\n" + reply) if reply else ""
