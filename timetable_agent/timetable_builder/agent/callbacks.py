"""ADK callbacks: read uploaded files before the model runs, draw the panel after it, and turn a button press into words."""
import re
import tempfile

from google.genai import types

from timetable_builder.agent import models  # models.ask / models.see: tests replace them
from timetable_builder.agent.data_review import PANEL_ACTIONS, brief, choice_list, panel_reply, save_review, sheet_messages, upload_choices, upload_reply
from timetable_builder.agent.panel import XLSX, a2ui_parts, new_tab, next_surface, reply, show
from timetable_builder.agent.state import data_of, save_all
from timetable_builder.agent.steps.common import chosen_sections, classrooms_of
from timetable_builder.agent.steps.home import first_message, home_screen, open_timetable
from timetable_builder.agent.steps.router import STEP_ACTIONS, step_reply, step_screen
from timetable_builder.agent.steps.start import check_screen, copying, fresh, keep_screen, pick_screen, start_screen
from timetable_builder.agent.steps.step1 import step1_screen
from timetable_builder.agent.steps.step4 import step4_result
from timetable_builder.agent.steps.step6 import clear_faculty, step6_result
from timetable_builder.agent.steps.step5 import rooms_check, step5_screen
from timetable_builder.agent.uploads import collect
from timetable_builder.agent.uploads import materialize
from timetable_builder.engine import session as tools
from timetable_builder.engine.data import combine_inputs
from timetable_builder.ui import screens
from timetable_builder.ui import sheet_page


ACTION_PLACEHOLDER = "User action triggered."   # Gemini Enterprise's own words next to a button press


async def read_uploads(callback_context):
    """Runs before the model on every turn: any file attached to this message is read at once, by code. When files came, the
    program also writes the whole reply (what was read, the review file, the checklist, numbered choices) and returns it, so
    ADK sends it without calling the model: the numbers are exact. A turn without files clears the report and the model answers."""
    state = callback_context.state
    for key, value in tools.new_state().items():
        if key not in state:
            state[key] = value
    content = getattr(callback_context, "user_content", None)
    typed = " ".join(p.text for p in (content.parts if content and content.parts else []) if getattr(p, "text", None))
    action = screens.user_action(content.parts if content else None) or sheet_page.flat_action(typed)
    files = collect(content.parts if content else None)
    if action is not None and action.get("name") in PANEL_ACTIONS + STEP_ACTIONS:
        name = action["name"]
        answer = (panel_reply if name in PANEL_ACTIONS else step_reply)(state, name, action.get("context") or {})
        if not files:
            return answer
        # a file left in the message box goes out with the next button press (seen live on 13 Dec 2026): do both
        if name in PANEL_ACTIONS or name in _NO_FILE or name.startswith("step7_") or (state.get("step") or 7) >= 7:
            return _with_words(answer, f"📎 I did not read {_file_names(files)} here. Send it in the chat in the step that needs it.")
        read = await read_files(callback_context, state, files)
        if read is None:
            return _with_words(answer, f"❌ I could not open {_file_names(files)}. Please attach it again.")
        done = (answer.parts[0].text or "").split("\n")[0]
        return _with_words(read, done, first=True) if done.startswith(("✅", "Please fix", "Nothing was changed")) else read
    new_chat = not state.get("step") and not state.get("home")
    if action is None and new_chat and not files and not re.search(r"\d", typed):
        state["upload_report"] = []  # a new chat opens on the saved timetables; details typed in words go to the model instead
        return first_message(state, typed)  # None: a question, for the model
    return await read_files(callback_context, state, files)


_NO_FILE = ("home_list", "home_branch", "home_new", "home_existing", "home_pick", "home_open", "home_export")  # screens with nothing to put a file into


def _file_names(files):
    return ", ".join(dict.fromkeys(f["original"] or f["name"] for f in files))


def _with_words(answer, words, first=False):
    text = answer.parts[0].text or ""
    answer.parts[0].text = f"{words}\n\n{text}" if first else f"{text}\n\n{words}"
    return answer


async def read_files(callback_context, state, files):
    """Read the attached files and write the reply; None when there is none to read."""
    for f in files:
        if f["data"] is None:
            part = await callback_context.load_artifact(f["name"])
            if part is not None and part.inline_data is not None:
                f["data"], f["mime"] = part.inline_data.data, part.inline_data.mime_type or ""
    files = [f for f in files if f["data"] is not None]
    folder = tempfile.mkdtemp(prefix="timetable_upload_")
    if not files:
        state["upload_report"] = []
        return None
    paths = materialize(files, folder)
    if copying(state):  # filled-in data is never replaced by a file at once: what would change is shown first
        return files_as_change(state, paths)
    in_flow = (state.get("step") or 0) >= 4
    if in_flow:  # the steps own the sections and times: a file may not change them
        before = data_of(state)
        kept = {"sections": [dict(r) for r in before.get("sections") or []], "time_grid": [dict(r) for r in before.get("time_grid") or []]}
    old_faculty = clear_faculty(state) if in_flow and state.get("step") == 6 else None
    report = []
    for path, label in paths:
        report.append({"file": label, **brief(tools.read_file(state, path, models.ask, models.see))})
    if in_flow:
        if old_faculty is not None and not data_of(state).get("faculty"):
            kept["faculty"] = old_faculty  # the files had no faculty: keep the list there was
        state["inputs"] = combine_inputs.replace_kinds(state["inputs"], kept, "steps 1-2")
        save_all(state)
        state["upload_report"] = []
        read = [r["file"] for r in report if r.get("ok")]
        failed = [f"{r['file']} ({r.get('error')})" for r in report if not r.get("ok")]
        said = (f"✅ I read {', '.join(read)}." if read else "") + (f" ❌ Could not read {', '.join(failed)}." if failed else "")
        if state.get("step") == 4:
            return step4_result(state, said)
        if state.get("step") == 6:
            return step6_result(state, said)
        if state.get("step") == 5:
            if not classrooms_of(state):
                return reply(said + " I found no classrooms in it. Please give the rooms: Room, Type, Department, Seats.",
                              show(state, lambda sid: screens.rooms_form(sid, "No classrooms found in the file.")))
            state["rooms_ok"] = False  # new rooms are checked before they are used
            return rooms_check(state, said)
        return reply(said.strip() or "Nothing could be read.")
    for key in tools.new_state():
        state[key] = state[key]
    after = tools.show_data(state)
    summary = {"summary": True, "missing": after.get("missing"), "doubts": after.get("doubts"),
               "conflicts": len(after.get("conflicts") or []), "review_file_back": any(r.get("review_file") for r in report)}
    if any(r.get("ok") for r in report):
        summary["review"] = await save_review(callback_context, state)
    state["upload_report"] = report + [summary]
    text = upload_reply(state) + "\n\n" + upload_choices(state, summary)
    parts = [types.Part(text=text)]
    review = summary.get("review") or {}
    if review.get("path") and review.get("file"):  # the Excel file too, for big changes
        with open(review["path"], "rb") as handle:
            parts.append(types.Part(inline_data=types.Blob(data=handle.read(), mime_type=XLSX, display_name=review["file"])))
    parts += a2ui_parts(sheet_messages(state) + screens.choice_buttons(next_surface(state, "choices"), choice_list(state, summary)))
    return types.Content(role="model", parts=parts)


def files_as_change(state, paths):
    """Files given while a new timetable is being filled in from a saved one: read on their own, then shown as changes to the
    data there is (data_change.plan_rows), with Save changes / Cancel."""
    from timetable_builder.agent.data_change import plan_rows
    apart = {**tools.new_state(), "scope": state.get("scope") or {}}
    read, failed = [], []
    for path, label in paths:
        done = tools.read_file(apart, path, models.ask, models.see)
        if done.get("ok"):
            read.append(label)
        else:
            failed.append(f"{label} ({done.get('error')})")
    state["upload_report"] = []
    said = (f"✅ I read {', '.join(read)}." if read else "") + (f" ❌ Could not read {', '.join(failed)}." if failed else "")
    result = plan_rows(state, apart["inputs"]["data"], ", ".join(read)) if read else {"ok": False, "problems": []}
    if result["ok"]:
        return change_screen(state, said.strip())
    nothing = "" if not read or (result["problems"] and not result.get("matched")) else (
        " What it gives for this timetable is already in your data, so nothing changes.")
    return step_screen(state, (said + nothing + "".join(f" ⚠️ {p}." for p in result["problems"])).strip())


def change_screen(state, said=""):
    """The pending change, with Save changes / Cancel."""
    pending = state["pending_change"]
    return reply((said + " " if said else "") + "The change is beside the chat: check it, then press **Save changes** (or Cancel).", show(
        state, lambda sid: screens.change_panel(sid, pending["request"], pending["rows"], pending.get("problems") or (),
                                                pending.get("unclear") or "", current=state.get("step") or 1, source=pending.get("source") or "", same=pending.get("same") or ())))


def draw_screen(callback_context):
    """After the model's reply: draw the screen a tool asked for. Its words go on a line of their own: the chat joins them to the model's."""
    answer = _asked_screen(callback_context)
    if answer is not None and answer.parts and answer.parts[0].text:
        answer.parts[0].text = "\n\n" + answer.parts[0].text.lstrip()
    return answer


def _asked_screen(callback_context):
    state = callback_context.state
    if not state.get("screen"):
        return None
    screen, state["screen"] = state["screen"], None
    if screen in ("now", "teachers", "home", "open", "new", "pick", "fresh"):  # asked to see it: the tab may have been closed
        new_tab(state)
    try:
        if screen == "new":
            return start_screen(state)
        if screen == "pick":
            return pick_screen(state, branch=state.get("home_branch"))
        if screen == "fresh":
            return fresh(state)
        if screen == "keep":
            return keep_screen(state)
        if screen == "step1" and copying(state) and state["scope"].get("branches") and all(
                any(r.get("programme") == b for r in chosen_sections(state)) for b in state["scope"]["branches"]):
            return check_screen(state, 1)
        if screen == "step1":
            return reply("The panel beside the chat shows step 1.", step1_screen(state))
        if screen == "home":
            return home_screen(state, branch=state.get("home_branch"))
        if screen == "teachers":
            from timetable_builder.agent.steps.people import teachers_screen
            return teachers_screen(state, **(state.get("teachers_for") or {}))
        if screen == "open":
            return open_timetable(state, state.get("open_key"))
        if screen == "now":
            if state.get("step"):
                return step_screen(state, "**The timetable is beside the chat.**" if state["step"] == 7 else "Here is where the timetable is now, beside the chat.")
            return home_screen(state, branch=None)
        if screen == "step7":
            from timetable_builder.agent.steps.step7 import step7_screen
            return step7_screen(state)
        if screen == "step4":
            return step4_result(state, "The panel beside the chat shows the subjects.")
        if screen == "step6":
            return step6_result(state, "The panel beside the chat shows the teachers.")
        if screen == "step5":
            return step5_screen(state, "The panel beside the chat shows the rooms.")
        if screen == "change" and state.get("pending_change"):
            return change_screen(state)
        line = "The data is open beside the chat, laid out like the Excel file: 🟥 must fix, 🟨 please check, and the Remark column says what to change."  # a streaming client may show only this event
        return types.Content(role="model", parts=[types.Part(text=line)] + a2ui_parts(sheet_messages(state)))
    except Exception:  # a broken screen must never cost the coordinator the answer
        return None


_CODE = re.compile(r"\s*<a2a_datapart_json>.*?(?:</a2a_datapart_json>|\Z)", re.DOTALL)  # a screen's code, whole or cut short


def _words_only(contents):
    """The chat without the screens' code. The model must never see it: given its own earlier screens it wrote one out in the
    chat, 108,000 characters in 90 seconds (seen live on 13 Dec 2026). The program's line next to a screen drawn after the
    model's own words is left out too, so that is not imitated either."""
    kept = []
    for content in contents:
        if content.role == "model" and content.parts:
            screen = any(screens.is_action_part(p) for p in content.parts)
            parts = [p for p in content.parts if not screens.is_action_part(p)]
            for p in parts:
                if p.text:
                    p.text = _CODE.sub("", p.text)
            parts = [p for p in parts if p.text is None or p.text.strip()]
            after_words = bool(kept) and kept[-1].role == "model" and any(p.text for p in kept[-1].parts or [])
            if not parts or (screen and after_words):
                continue
            content.parts = parts
        kept.append(content)
    return kept


def no_screen_code(callback_context, llm_response):
    """After the model writes: a screen's code never reaches the chat, whatever the model did."""
    for p in (llm_response.content.parts if llm_response.content else None) or []:
        if p.text and "<a2a_datapart_json>" in p.text:
            p.text = _CODE.sub("", p.text)
    return None


def action_as_words(callback_context, llm_request):
    """Before the model reads the chat: a choice button's press becomes the words on the button, and Gemini Enterprise's
    'User action triggered.', the raw press data and the code of earlier screens are left out."""
    llm_request.contents = _words_only(llm_request.contents or [])
    for content in llm_request.contents or []:
        if content.role != "user" or not content.parts:
            continue
        action = screens.user_action(content.parts)
        words = str((action or {}).get("context", {}).get("text") or "") if action and action.get("name") == "say" else ""
        if action is None:
            flat = sheet_page.flat_action(" ".join(p.text for p in content.parts if p.text))
            action = {"name": flat["name"], "context": flat["context"]} if flat else None
            words = str(flat["context"].get("text") or "") if flat and flat["name"] == "say" else ""
        kept = [p for p in content.parts if not screens.is_action_part(p) and (p.text or "").strip() != ACTION_PLACEHOLDER
                and not sheet_page.flat_action(p.text or "")]
        if action is not None:
            kept = [p for p in kept if not p.text] + ([types.Part(text=words)] if words else [types.Part(text="(pressed a button on the screen)")])
        content.parts = kept
    return None
