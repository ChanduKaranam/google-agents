"""The agent as a whole: its tools, its instructions, and reading uploads before the model runs."""

import pytest

pytest.importorskip("google.adk")  # needs ADK on the path (see README)

from google.adk.sessions.state import State  # noqa: E402
from google.adk.tools import FunctionTool  # noqa: E402
from google.genai import types  # noqa: E402

from timetable_builder.agent import agent as agent_module  # noqa: E402
from timetable_builder.agent import callbacks  # noqa: E402
from timetable_builder.agent import data_review  # noqa: E402
from timetable_builder.agent import instructions  # noqa: E402
from timetable_builder.agent import models  # noqa: E402
from timetable_builder.agent import panel  # noqa: E402
from timetable_builder.agent import tools as agent_tools  # noqa: E402
from timetable_builder.engine import session  # noqa: E402

from support.agent import Context, _TURNS, a2ui_messages, press, roots, run, sheet_parts_of  # noqa: E402
from support.data import NoAI, full_data  # noqa: E402
from support.fixture_files import write_converted_file  # noqa: E402

EXPECTED = {"new_timetable", "keep_data", "open_data_screen", "set_scope", "add_sections", "add_table", "show_checklist", "make_review_file", "show_data", "answer_list",
            "doubt_details", "resolve_conflict", "answer_doubt", "give_teacher", "put_class", "undo_class_change", "make_reports", "change_data", "look_up", "show_this_timetable", "show_timetables", "open_timetable",
            "show_teachers", "free_rooms", "same_teacher", "same_teachers", "set_subject_hours"}


def next_turn(context):
    context.invocation_id = f"turn-{next(_TURNS)}"
    return context


@pytest.fixture
def workbook(tmp_path):
    return open(write_converted_file(str(tmp_path / "ours.xlsx"), full_data()), "rb").read()


def test_the_agent_has_every_tool_and_a_schema_for_each():
    agent = agent_module.root_agent
    assert agent.name == "timetable_builder" and {t.__name__ for t in agent.tools} == EXPECTED
    for tool in agent.tools:
        declaration = FunctionTool(tool)._get_declaration()
        assert declaration.name == tool.__name__ and declaration.description
        assert "tool_context" not in (declaration.parameters.properties if declaration.parameters else {})


def test_the_agent_uses_the_chosen_model_with_low_thinking():
    agent = agent_module.build_agent()
    assert agent.model.model == "gemini-3.5-flash-lite" and models.READER_MODEL == "gemini-3.8-flash"
    assert agent.generate_content_config.thinking_config.thinking_level == types.ThinkingLevel.LOW


def test_the_instruction_names_the_rules_that_matter():
    text = " ".join(instructions.INSTRUCTION.split())
    for needle in ("Never invent", "clear yes", "numbered choices", "a greeting gets 1-2 lines", "do not call a tool to find this out"):
        assert needle in text


def test_a_new_session_starts_empty_and_the_first_call_works():
    context = Context()
    result = agent_tools.show_checklist(context)
    assert result["ok"] and context.delta["scope"] == {}


class Readonly:
    def __init__(self, state):
        from types import MappingProxyType
        self.state = MappingProxyType(state)


def test_the_instruction_carries_the_status_of_a_new_session_without_a_tool_call():
    text = instructions.instruction(Readonly({}))
    assert "Step 1 of 7." in text and "Data still missing: " in text and "faculty" in text and "{status}" not in text


def test_the_instruction_status_follows_the_session():
    context = Context(says="hi")
    first = instructions.instruction(Readonly(context.state.to_dict()))
    assert "Step 1 of 7." in first and "Data still missing: " in first
    agent_tools.set_scope("2026-27", 1, 1, ["CSE"], context)
    assert "CSE" in instructions.instruction(Readonly(context.state.to_dict()))


def test_the_file_readers_use_the_stronger_model(monkeypatch):
    used = []

    class Models:
        def generate_content(self, model, contents):
            used.append(model)
            return type("R", (), {"text": "ok"})()

    monkeypatch.setattr(models, "_client", lambda: type("C", (), {"models": Models()})())
    models.ask("read this")
    assert used == ["gemini-3.8-flash"]


def test_words_that_only_contain_a_yes_word_do_not_count():
    context = Context(says="I don't know, the token looks odd")
    assert agent_tools.said_yes(context) is False


def test_files_attached_to_a_message_are_read_before_the_model_answers(workbook, monkeypatch):
    monkeypatch.setattr(models, "ask", NoAI())
    context = Context()
    context.user_content = types.Content(role="user", parts=[types.Part(text="check these")] + sheet_parts_of(workbook, "ours.xlsx"))
    answer = run(callbacks.read_uploads(context))
    assert context.state["inputs"]["data"]["faculty"] and context.delta["inputs"]
    assert answer.role == "model" and "I read ours.xlsx" in answer.parts[0].text and "**Next:**" in answer.parts[0].text
    assert "1. " in answer.parts[0].text
    report = context.state["upload_report"]
    assert report[0]["file"] == "ours.xlsx" and report[0]["ok"] and report[-1]["summary"] and report[-1]["missing"] == []
    text = instructions.instruction(Readonly(context.state.to_dict()))
    assert "ALREADY read" in text and "ours.xlsx" in text


def test_a_message_without_files_clears_the_last_upload_report(workbook, monkeypatch):
    monkeypatch.setattr(models, "ask", NoAI())
    context = Context()
    context.user_content = types.Content(role="user", parts=sheet_parts_of(workbook, "ours.xlsx"))
    run(callbacks.read_uploads(context))
    context.user_content = types.Content(role="user", parts=[types.Part(text="what next?")])
    run(callbacks.read_uploads(context))
    assert context.state["upload_report"] == [] and "ALREADY read" not in instructions.instruction(Readonly(context.state.to_dict()))


def test_a_file_kept_as_a_stored_file_is_loaded_and_read(workbook, monkeypatch):
    monkeypatch.setattr(models, "ask", NoAI())
    context = Context({"ours.xlsx": workbook})
    context.user_content = types.Content(role="user", parts=[types.Part(text="\n<start_of_user_uploaded_file: ours.xlsx>"),
                                                              types.Part(text="<end_of_user_uploaded_file: ours.xlsx>\n")])
    run(callbacks.read_uploads(context))
    assert context.state["upload_report"][0] == {**context.state["upload_report"][0], "file": "ours.xlsx", "ok": True}


def test_the_agent_reads_uploads_before_the_model():
    assert agent_module.root_agent.before_agent_callback is callbacks.read_uploads


def test_the_agent_cannot_answer_a_doubt_the_coordinator_has_not_seen(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "ask", NoAI())
    data = full_data()
    data["sections"][0]["lab_batches"] = None  # a blank: a doubt
    book = open(write_converted_file(str(tmp_path / "d.xlsx"), data), "rb").read()
    context = Context({"d.xlsx": book}, says="answer the doubts")
    context.invocation_id = "turn-1"
    context.user_content = types.Content(role="user", parts=[types.Part(text="\n<start_of_user_uploaded_file: d.xlsx>")])
    run(callbacks.read_uploads(context))
    agent_tools.show_data(context)
    doubt = context.state["asked_doubts"]["ids"][0]
    reply = {"type": "fill_column", "value": 3}
    assert agent_tools.answer_doubt(doubt, reply, context)["needs_yes"]  # same turn as it was shown: only held as a question
    context.invocation_id = "turn-2"
    assert agent_tools.answer_doubt("some-other-doubt", reply, context)["needs_answer"]  # never shown
    said = lambda text: setattr(context, "user_content", types.Content(role="user", parts=[types.Part(text=text)]))
    said("set it to 3")
    context.invocation_id = "turn-1"
    assert agent_tools.answer_doubt(doubt, reply, context)["needs_yes"]  # their words came before they saw the question
    context.invocation_id = "turn-2"
    said("1CSE01 CSE 1 1 60\nuse these sections")  # a message that is not an answer: nothing changes, the agent must ask
    asked = agent_tools.answer_doubt(doubt, reply, context)
    assert asked["needs_yes"] and asked["ask"].startswith("Set lab batches to 3")
    assert agent_tools.answer_doubt(doubt, reply, context)["needs_yes"]  # same turn as the question: still not agreed
    context.invocation_id = "turn-3"
    said("no, leave it")
    assert agent_tools.answer_doubt(doubt, reply, context)["needs_yes"]
    said("yes")
    assert agent_tools.answer_doubt(doubt, {**reply, "value": 2}, context)["needs_yes"]  # a yes to 3 is not a yes to 2
    context.invocation_id = "turn-5"
    said("set it to 3")  # the coordinator's own answer carries the value
    assert agent_tools.answer_doubt(doubt, reply, context)["ok"]
    assert context.state["inputs"]["data"]["sections"][0]["lab_batches"] == 3


def test_a_yes_to_the_asked_question_applies_it(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "ask", NoAI())
    data = full_data()
    data["sections"][0]["lab_batches"] = None
    context = Context({"d.xlsx": open(write_converted_file(str(tmp_path / "d.xlsx"), data), "rb").read()})
    context.invocation_id = "turn-1"
    context.user_content = types.Content(role="user", parts=[types.Part(text="\n<start_of_user_uploaded_file: d.xlsx>")])
    run(callbacks.read_uploads(context))
    agent_tools.show_data(context)
    doubt = context.state["asked_doubts"]["ids"][0]
    context.invocation_id = "turn-2"
    context.user_content = types.Content(role="user", parts=[types.Part(text="they teach labs only")])
    assert agent_tools.answer_doubt(doubt, {"type": "fill_column", "value": 2}, context)["needs_yes"]
    context.invocation_id = "turn-3"
    context.user_content = types.Content(role="user", parts=[types.Part(text="yes")])
    assert agent_tools.answer_doubt(doubt, {"type": "fill_column", "value": 2}, context)["ok"]
    assert context.state["pending_answer"] == {}


def list_context(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "ask", NoAI())
    data = full_data()
    data["sections"][0]["lab_batches"] = None
    data["sections"][1]["students"] = None
    context = Context({"d.xlsx": open(write_converted_file(str(tmp_path / "d.xlsx"), data), "rb").read()})
    context.invocation_id = "turn-1"
    context.user_content = types.Content(role="user", parts=[types.Part(text="\n<start_of_user_uploaded_file: d.xlsx>")])
    run(callbacks.read_uploads(context))
    return context


def test_the_doubt_list_is_answered_in_one_reply_read_by_the_program(tmp_path, monkeypatch):
    context = list_context(tmp_path, monkeypatch)
    shown = agent_tools.show_data(context)
    assert "| 1 |" in shown["show_this"] and "| 2 |" in shown["show_this"] and "**ok**" in shown["show_this"]
    context.user_content = types.Content(role="user", parts=[types.Part(text="ok")])
    assert not agent_tools.answer_list(context)["ok"]  # same turn as the list was shown
    context.invocation_id = "turn-2"
    numbers = {i["number"]: i for i in context.state["asked_doubts"]["items"]}
    students = next(n for n, i in numbers.items() if "students" in i["id"])
    context.user_content = types.Content(role="user", parts=[types.Part(text=f"{students}: 55")])
    result = agent_tools.answer_list(context)
    assert result["ok"] and {d["number"] for d in result["done"]} == set(numbers)  # the named one, and the rest take the suggestion
    sections = context.state["inputs"]["data"]["sections"]
    assert sections[1]["students"] == 55 and sections[0]["lab_batches"] == 2


def test_a_reply_that_does_not_answer_the_list_changes_nothing(tmp_path, monkeypatch):
    context = list_context(tmp_path, monkeypatch)
    agent_tools.show_data(context)
    context.invocation_id = "turn-2"
    context.user_content = types.Content(role="user", parts=[types.Part(text="what does batch mean")])
    assert not agent_tools.answer_list(context)["ok"]
    assert context.state["inputs"]["data"]["sections"][0].get("lab_batches") is None


def test_details_show_every_row_of_one_item(tmp_path, monkeypatch):
    context = list_context(tmp_path, monkeypatch)
    agent_tools.show_data(context)
    assert "**My suggestion:**" in agent_tools.doubt_details(1, context)["show_this"]
    assert not agent_tools.doubt_details(9, context)["ok"]


def test_a_skip_needs_the_coordinators_skip_word(tmp_path, monkeypatch):
    context = Context()
    context.user_content = types.Content(role="user", parts=[types.Part(text="what next")])
    assert not agent_tools._own_answer(context, {"type": "ignore", "reason": "x"})
    context.user_content = types.Content(role="user", parts=[types.Part(text="skip that one")])
    assert agent_tools._own_answer(context, {"type": "ignore", "reason": "x"})


def test_a_number_counts_only_as_a_whole_number():
    assert agent_tools._said("set lab hours to 2", 2)
    assert not agent_tools._said("set lab hours to 12", 2)
    assert not agent_tools._said("room 2.5", 2)


def test_sections_are_made_only_from_numbers_the_coordinator_typed():
    context = Context(says="first year semester 1, CSE")
    agent_tools.set_scope("2026-27", 1, 1, ["CSE"], context)
    assert agent_tools.add_sections("CSE", 3, 60, context)["needs_answer"]
    context.user_content = types.Content(role="user", parts=[types.Part(text="CSE has 3 sections, 60 students each")])
    assert agent_tools.add_sections("CSE", 3, 60, context)["added"] == ["1CSE01", "1CSE02", "1CSE03"]


def test_a_pasted_table_is_read_from_the_message_itself():
    context = Context()
    context.user_content = types.Content(role="user", parts=[
        types.Part(text="section\tprogramme\tyear\tsemester\tstudents\n\n1CSE01\tCSE\t1\t1\t60\n\nuse this for now")])
    assert agent_tools.add_table("sections", context)["ok"]
    assert context.state["inputs"]["data"]["sections"][0]["section"] == "1CSE01"
    context.user_content = types.Content(role="user", parts=[types.Part(text="use the sections")])
    assert not agent_tools.add_table("sections", context)["ok"]


def test_the_instruction_carries_the_checklist_and_forbids_code_words():
    text = instructions.instruction(Readonly({}))
    assert "Scope:** ❌" in text and "Never show tool names" in text


def test_an_upload_after_the_scope_is_read_without_errors(workbook, monkeypatch):
    monkeypatch.setattr(models, "ask", NoAI())
    context = Context({"ours.xlsx": workbook}, says="2026-27 first year semester 1 CSE")
    agent_tools.set_scope("2026-27", 1, 1, ["CSE"], context)
    context.user_content = types.Content(role="user", parts=[types.Part(text="\n<start_of_user_uploaded_file: ours.xlsx>")])
    run(callbacks.read_uploads(context))
    assert context.state["upload_report"][0]["ok"] and context.state["inputs"]["conflicts"] == []


def test_the_upload_summary_takes_conflict_counts():
    assert data_review.brief({"ok": True, "added": {}, "merged": {}, "conflicts": 3, "problems": []})["conflicts"] == 3


def test_uploaded_files_are_not_read_again_as_pasted_tables():
    context = Context(saved={"upload_report": [{"file": "a.xlsx", "ok": True}]})
    context.user_content = types.Content(role="user", parts=[types.Part(text="section\tprogramme\n1CSE01\tCSE")])
    assert "already read" in agent_tools.add_table("sections", context)["error"]


def test_after_an_upload_a_review_file_is_made_and_a_corrected_one_replaces_the_data(tmp_path, monkeypatch):
    import openpyxl
    monkeypatch.setattr(models, "ask", NoAI())
    data = full_data()
    data["sections"][0]["students"] = None  # one red cell (no safe default)
    context = Context({"d.xlsx": open(write_converted_file(str(tmp_path / "d.xlsx"), data), "rb").read()})
    context.user_content = types.Content(role="user", parts=[types.Part(text="\n<start_of_user_uploaded_file: d.xlsx>")])
    run(callbacks.read_uploads(context))
    review = context.state["upload_report"][-1]["review"]
    assert review["file"] == "Timetable data - review.xlsx" and review["red"] == 1
    text = data_review.upload_text(context.state.to_dict())
    assert "1 red cell must be fixed" in text and "**Next:**" in text
    book = openpyxl.load_workbook(__import__("io").BytesIO(context.saved[review["file"]]))
    sheet = book["Sections"]
    column = [c.value for c in sheet[2]].index("students") + 1
    assert sheet.cell(3, column).fill.fgColor.rgb.endswith("FFC7CE") and "MUST FIX" in sheet.cell(3, column).comment.text
    sheet.cell(3, column, 58)  # the coordinator fixes it and uploads the file back
    fixed = tmp_path / "back.xlsx"
    book.save(fixed)
    later = Context({"Timetable data - review.xlsx": fixed.read_bytes()}, saved=context.state.to_dict())
    later.user_content = types.Content(role="user", parts=[types.Part(text="updated"),
                                                           types.Part(text="\n<start_of_user_uploaded_file: Timetable data - review.xlsx>")])
    answer = run(callbacks.read_uploads(later))
    assert "1. Tell you the academic year, year of study, semester and branches *(suggested)*" in answer.parts[0].text  # no scope yet
    summary = later.state["upload_report"][-1]
    assert summary["review_file_back"] and summary["review"] == {**summary["review"], "ok": True, "file": None, "red": 0}
    assert later.state["inputs"]["data"]["sections"][0]["students"] == 58
    assert len(later.state["inputs"]["data"]["sections"]) == len(data["sections"])  # replaced, not added twice
    assert "every problem in the data is resolved" in data_review.upload_text(later.state.to_dict())
    assert "I read your corrected file" in data_review.upload_text(later.state.to_dict())


def test_a_turn_without_files_lets_the_model_answer():
    context = Context(saved={"step": 1}, says="hello")
    assert run(callbacks.read_uploads(context)) is None


def test_a_first_upload_with_no_problems_says_so_plainly(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "ask", NoAI())
    context = Context({"d.xlsx": open(write_converted_file(str(tmp_path / "d.xlsx"), full_data()), "rb").read()})
    context.user_content = types.Content(role="user", parts=[types.Part(text="\n<start_of_user_uploaded_file: d.xlsx>")])
    text = run(callbacks.read_uploads(context)).parts[0].text
    assert "I found no problems in the data" in text and "any more" not in text


# --- screens in the chat (A2UI) -----------------------------------------------------------------------------------------


def uploaded(tmp_path, data):
    book = open(write_converted_file(str(tmp_path / "d.xlsx"), data), "rb").read()
    context = Context()
    context.user_content = types.Content(role="user", parts=[types.Part(text="here")] + sheet_parts_of(book, "d.xlsx"))
    return context, run(callbacks.read_uploads(context))


def test_an_upload_opens_the_sheet_beside_the_chat_with_the_excel_file_and_choice_buttons(tmp_path, screen_on):
    data = full_data()
    data["faculty"][0]["name"] = None
    context, answer = uploaded(tmp_path, data)
    messages = a2ui_messages(answer)
    assert roots(messages) == ["Canvas", "Column"]
    surfaces = [m["createSurface"]["surfaceId"] for m in messages if "createSurface" in m]
    assert len(set(surfaces)) == 2
    assert any(p.inline_data is not None and p.inline_data.mime_type == panel.XLSX for p in answer.parts)
    assert "fix the Excel file" in answer.parts[0].text


def form(sheet, n, **values):
    return {"sheet": sheet, "row": str(n), "prompt": "Save", **{f"f_{k}": v for k, v in values.items()}}


def components(messages):
    return [c for m in messages if "updateComponents" in m for c in m["updateComponents"]["components"]]


def test_edit_opens_one_row_as_a_form_and_save_keeps_it_checks_again_and_reopens_the_table(tmp_path, screen_on):
    data = full_data()
    data["faculty"][0]["name"] = None
    context, first = uploaded(tmp_path, data)
    before = len(session._open(context.state))
    table = next(c for c in components(a2ui_messages(first)) if c["component"] == "DataTable")
    assert table["rows"][0]["name"] == "🟥 missing" and table["rows"][0]["remark"] and table["rows"][0]["n"] == "3"
    next_turn(context)
    context.user_content = press("edit_row", {"sheet": "faculty", "row": "3"})
    shown = run(callbacks.read_uploads(context))
    boxes = [c for c in components(a2ui_messages(shown)) if c["component"] == "MaterialInput"]
    assert boxes and "Row 3" in shown.parts[0].text and not context.state["inputs"]["data"]["faculty"][0].get("name")
    next_turn(context)
    context.user_content = press("save_row", form("faculty", 3, name="Dr. Fixed Name"))
    answer = run(callbacks.read_uploads(context))
    assert context.state["inputs"]["data"]["faculty"][0]["name"] == "Dr. Fixed Name" and context.delta["inputs"]
    assert "Saved 1 change" in answer.parts[0].text
    assert len(session._open(context.state)) < before
    new = a2ui_messages(answer)
    assert roots(new) == ["Canvas"]
    old_ids = {m["createSurface"]["surfaceId"] for m in a2ui_messages(first) if "createSurface" in m}
    assert new[0]["createSurface"]["surfaceId"] not in old_ids


def test_back_reopens_the_table_and_an_unknown_row_says_so(tmp_path, screen_on):
    context, _ = uploaded(tmp_path, full_data())
    context.user_content = press("open_sheet", {})
    assert roots(a2ui_messages(run(callbacks.read_uploads(context)))) == ["Canvas"]
    context.user_content = press("edit_row", {"sheet": "faculty", "row": "999"})
    assert "could not find" in run(callbacks.read_uploads(context)).parts[0].text


def test_a_choice_button_counts_as_the_coordinators_words_and_is_not_a_file(screen_on):
    context = Context()
    context.user_content = press("say", {"text": "yes, approve the data"})
    assert agent_tools.message_text(context) == "yes, approve the data" and agent_tools.said_yes(context)
    assert run(callbacks.read_uploads(context)) is None  # not a file: the model answers

    class Request:
        contents = [press("say", {"text": "Show me the checklist again"})]
    callbacks.action_as_words(context, Request)
    assert [p.text for p in Request.contents[0].parts] == ["Show me the checklist again"]


def test_the_sheet_tool_opens_the_panel_after_the_reply():
    context = Context()
    assert agent_tools.open_data_screen(context)["ok"]
    context.state["inputs"] = {**context.state["inputs"], "data": full_data()}
    drawn = callbacks.draw_screen(context)
    assert "Remark" in drawn.parts[0].text and roots(a2ui_messages(drawn)) == ["Canvas"]
    assert callbacks.draw_screen(context) is None  # opened once


def test_an_edit_passed_on_as_text_opens_the_form(tmp_path, screen_on):
    context, _ = uploaded(tmp_path, full_data())
    context.user_content = types.Content(role="user", parts=[types.Part(text="Selected: edit_row; sheet=faculty; row=4")])
    assert "Row 4" in run(callbacks.read_uploads(context)).parts[0].text


def test_a_choice_passed_on_as_text_counts_as_their_words():
    context = Context(says="Selected: say; text=yes, approve the data; prompt=yes, approve the data")
    assert agent_tools.message_text(context) == "yes, approve the data"
