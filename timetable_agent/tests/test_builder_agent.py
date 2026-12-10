import asyncio

import pytest

pytest.importorskip("google.adk")  # run with ADK on the path: see the note at the top of builder_agent/agent.py

from google.adk.tools import FunctionTool  # noqa: E402
from google.genai import types  # noqa: E402

from builder_agent import agent as agent_module  # noqa: E402
from builder.converted_file_writer import write_converted_file  # noqa: E402
from test_builder_tools import NoAI, full_data  # noqa: E402

EXPECTED = {"status", "read_file", "show_data", "resolve_conflict", "answer_doubt", "approve_stage", "go_back", "place_labs", "place_theory",
            "assign_rooms", "teacher_table", "list_problems", "suggest_fixes", "apply_fix", "auto_fix_all", "finish", "show_grid", "approve_sections",
            "unapprove_sections", "move_class", "redo_sections", "make_reports"}


class Context:
    """Just enough of ADK's ToolContext: a state dict and uploaded files."""

    def __init__(self, files=None):
        self.state = agent_module.tools.new_state()
        self.files = files or {}

    async def save_artifact(self, name, part):
        self.saved = getattr(self, "saved", {})
        self.saved[name] = part.inline_data.data

    async def load_artifact(self, name):
        data = self.files.get(name)
        return None if data is None else types.Part.from_bytes(data=data, mime_type="application/octet-stream")


def run(coro):
    return asyncio.run(coro)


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
    assert agent.model.model == "gemini-3.8-flash"
    assert agent.generate_content_config.thinking_config.thinking_level == types.ThinkingLevel.LOW


def test_the_instruction_names_the_rules_that_matter():
    text = " ".join(agent_module.INSTRUCTION.split())
    for needle in ("status tool", "Never invent", "clear yes", "always write a short reply"):
        assert needle in text


def test_an_uploaded_file_is_read_through_the_artifact(workbook, monkeypatch):
    monkeypatch.setattr(agent_module, "ask", NoAI())
    context = Context({"ours.xlsx": workbook})
    result = run(agent_module.read_file("ours.xlsx", context))
    assert result["ok"] and result["added"]["faculty"] == 7 and agent_module.status(context)["missing"] == []


def test_a_file_that_was_not_uploaded_is_an_error():
    result = run(agent_module.read_file("nope.xlsx", Context()))
    assert result["ok"] is False and "upload" in result["error"]


def test_the_file_name_the_model_gives_is_never_used_as_a_path(workbook, tmp_path, monkeypatch):
    monkeypatch.delenv("TIMETABLE_ALLOW_LOCAL_PATHS", raising=False)
    path = tmp_path / "ours.xlsx"
    path.write_bytes(workbook)
    result = run(agent_module.read_file(str(path), Context()))  # a real file on disk, but not an upload
    assert result["ok"] is False


def test_local_paths_work_only_when_the_local_switch_is_on(workbook, tmp_path, monkeypatch):
    path = tmp_path / "ours.xlsx"
    path.write_bytes(workbook)
    monkeypatch.setattr(agent_module, "ask", NoAI())
    monkeypatch.setenv("TIMETABLE_ALLOW_LOCAL_PATHS", "1")
    assert run(agent_module.read_file(str(path), Context()))["ok"] is True


def test_a_path_style_upload_name_is_stored_by_its_file_name_only(workbook, monkeypatch):
    monkeypatch.setattr(agent_module, "ask", NoAI())
    context = Context({"../../etc/ours.xlsx": workbook})
    assert run(agent_module.read_file("../../etc/ours.xlsx", context))["ok"] is True


def test_a_full_run_through_the_agent_tools(workbook, monkeypatch):
    monkeypatch.setattr(agent_module, "ask", NoAI())
    context = Context({"ours.xlsx": workbook})
    run(agent_module.read_file("ours.xlsx", context))
    assert agent_module.approve_stage(context)["ok"]
    assert agent_module.place_labs(context)["ok"] and agent_module.place_theory(context)["unplaced"] == 0
    assert agent_module.approve_stage(context)["ok"]
    assert agent_module.assign_rooms(context)["ok"] and agent_module.approve_stage(context)["ok"]
    assert agent_module.list_problems(context)["unplaced"] == [] and agent_module.approve_stage(context)["ok"] is False  # sections first
    assert agent_module.show_grid("1CSE01", context)["ok"] and agent_module.approve_sections(context)["ok"] and agent_module.approve_stage(context)["ok"]
    assert agent_module.status(context)["stage"] == 4 and agent_module.finish(context)["ok"] is False
    made = run(agent_module.make_reports("class", context, ["1CSE01"], school="S"))
    assert made["ok"] and "path" not in made and context.saved[made["file"]][:2] == b"PK"


def test_progress_lives_only_in_the_session_state(workbook, monkeypatch):
    monkeypatch.setattr(agent_module, "ask", NoAI())
    context = Context({"ours.xlsx": workbook})
    run(agent_module.read_file("ours.xlsx", context))
    agent_module.approve_stage(context)
    other = Context()
    other.state = dict(context.state)  # a new turn with the saved state: the session carries on
    assert agent_module.status(other)["stage"] == 1
