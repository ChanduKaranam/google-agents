"""The Timetable Builder agent (TB-10): guides a coordinator through stages 0 to 4 with the tools in builder.builder_tools.

The model only talks and explains; every placement, check and fix is a program in `builder/`. Session state holds all
progress, so a session can stop and carry on. This is NOT the student-facing agent in ../agent.py, which stays as deployed.

Run it locally from the folder that holds `builder/` and `builder_agent/`:  adk web timetable_agent
No cloud resource is created and nothing is deployed by this file.

ponytail: only artifacts (uploaded files) are read by default. Local paths are for local runs and need
TIMETABLE_ALLOW_LOCAL_PATHS=1, so a deployed agent cannot be asked to read files from its own machine.
"""
import mimetypes
import os
import tempfile
from functools import cached_property

from google.adk.agents import Agent
from google.adk.models import Gemini
from google.adk.tools import ToolContext
from google.genai import Client, types

from builder import builder_tools as tools

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

MODEL = "gemini-3.8-flash"


class GlobalGemini(Gemini):
    """Served from the `global` location, as for the other agents here."""

    @cached_property
    def api_client(self) -> Client:
        return Client(enterprise=True, location="global")


def _client():
    return Client(enterprise=True, location="global")


def ask(prompt: str) -> str:
    """The AI function the file readers use for sheets the program cannot read. Only called when one is uploaded."""
    return _client().models.generate_content(model=MODEL, contents=prompt).text


def see(prompt: str, path: str) -> str:
    """The AI function for pictures and PDFs."""
    mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
    with open(path, "rb") as handle:
        part = types.Part.from_bytes(data=handle.read(), mime_type=mime)
    return _client().models.generate_content(model=MODEL, contents=[part, prompt]).text


async def read_file(file: str, tool_context: ToolContext) -> dict:
    """Read an uploaded file (Excel, text, picture or PDF) and add it to the data. `file` is the uploaded file's name."""
    if os.environ.get("TIMETABLE_ALLOW_LOCAL_PATHS") == "1" and os.path.isfile(file):
        return tools.read_file(tool_context.state, file, ask, see)
    part = await tool_context.load_artifact(file)
    if part is None or part.inline_data is None:
        return {"ok": False, "error": f"No uploaded file named {file!r}. Ask the coordinator to upload it again."}
    folder = tempfile.mkdtemp(prefix="timetable_upload_")
    path = os.path.join(folder, os.path.basename(file))  # the name only, never a path from the model
    with open(path, "wb") as handle:
        handle.write(part.inline_data.data)
    return tools.read_file(tool_context.state, path, ask, see)


def status(tool_context: ToolContext) -> dict:
    """Where the session is: stage, what is missing and what to do next. Call this first in every turn."""
    return tools.status(tool_context.state)


def show_data(tool_context: ToolContext) -> dict:
    """What was read so far, the conflicts between files, and the next doubts to ask."""
    return tools.show_data(tool_context.state)


def resolve_conflict(sheet: str, who: list[str], key: str, value: str, tool_context: ToolContext) -> dict:
    """Settle a conflict between two files: the cell takes `value`. `sheet`, `who` and `key` are as shown in the conflict."""
    return tools.resolve_conflict(tool_context.state, sheet, who, key, value)


def answer_doubt(doubt_id: str, reply: dict, tool_context: ToolContext) -> dict:
    """Answer one doubt. `reply` is {"type": "fill_column", "value": ...}, {"type": "set_cells", "cells": [{"row", "key", "value"}]},
    {"type": "remove", "rows": [...]}, {"type": "merge", "keep": row, "drop": row}, {"type": "add_rows", "rows": [...]} or
    {"type": "ignore", "reason": "..."}; only the types listed in the doubt's `accepts`."""
    return tools.answer_doubt(tool_context.state, doubt_id, reply)


def approve_stage(tool_context: ToolContext) -> dict:
    """Approve the current stage and open the next. Only after the coordinator says to."""
    return tools.approve_stage(tool_context.state)


def go_back(stage: int, tool_context: ToolContext) -> dict:
    """Reopen an earlier stage (0 to 3); what was built after it is cleared. Only when the coordinator asks."""
    return tools.go_back(tool_context.state, stage)


def place_labs(tool_context: ToolContext, windows: list[list[str]] | None = None) -> dict:
    """Stage 1: place every section's labs. `windows` optionally limits lab times, for example [["10:45", "12:45"]]."""
    return tools.place_labs(tool_context.state, windows)


def place_theory(tool_context: ToolContext) -> dict:
    """Stage 1: place theory and activities around the labs and choose one teacher for each subject of a section."""
    return tools.place_theory(tool_context.state)


def assign_rooms(tool_context: ToolContext) -> dict:
    """Stage 2: give every theory class a classroom."""
    return tools.assign_rooms(tool_context.state)


def teacher_table(tool_context: ToolContext) -> dict:
    """Each teacher's hours against their limits, what they teach, and who is over a limit."""
    return tools.teacher_table(tool_context.state)


def list_problems(tool_context: ToolContext) -> dict:
    """What could not be placed (numbered), clashes found, and teachers over a limit."""
    return tools.list_problems(tool_context.state)


def suggest_fixes(number: int, tool_context: ToolContext) -> dict:
    """Ranked, checked fix options for problem `number`, or what is missing when nothing works."""
    return tools.suggest_fixes(tool_context.state, number)


def apply_fix(number: int, option: int, confirmed: bool, tool_context: ToolContext) -> dict:
    """Apply option `option` for problem `number`. Set `confirmed` true only after the coordinator said yes to a fix that asks first."""
    return tools.apply_fix(tool_context.state, number, option, confirmed)


def auto_fix_all(tool_context: ToolContext) -> dict:
    """Apply every fix that asks nothing (no teacher change, no limit change, no approved section touched)."""
    return tools.auto_fix_all(tool_context.state)


def show_grid(section: str, tool_context: ToolContext) -> dict:
    """One section's week as a grid: `text` is a table to show the coordinator, `grid` is the same as data with colours."""
    return tools.show_grid(tool_context.state, section)


def approve_sections(tool_context: ToolContext, sections: list[str] | None = None) -> dict:
    """Stage 3: approve sections one by one (all when `sections` is empty). A section with a problem is refused with the reason."""
    return tools.approve_sections(tool_context.state, sections)


def unapprove_sections(sections: list[str], tool_context: ToolContext) -> dict:
    """Stage 3: take the approval back from sections."""
    return tools.unapprove_sections(tool_context.state, sections)


def move_class(section: str, subject: str, from_day: str, from_start: str, to_day: str, to_start: str, confirmed: bool,
               tool_context: ToolContext) -> dict:
    """Stage 3: move one class, for example MAT of 1CSE01 from Mon 08:30 to Tue 10:45 (times as HH:MM). Set `confirmed` true only after
    the coordinator said yes, when the section is approved."""
    return tools.move_class(tool_context.state, section, subject, from_day, from_start, to_day, to_start, confirmed)


def redo_sections(sections: list[str], confirmed: bool, tool_context: ToolContext) -> dict:
    """Stage 3: place the named sections again; the others stay as they are. `confirmed` as for move_class."""
    return tools.redo_sections(tool_context.state, sections, confirmed)


async def make_reports(kind: str, tool_context: ToolContext, names: list[str] | None = None, school: str = "", department: str = "",
                       academic_year: str = "", advisor: str = "", starts: str = "", ends: str = "") -> dict:
    """Make timetables as an Excel file for the coordinator: kind is "class" (names are sections), "master" (names are programmes) or
    "faculty" (names are faculty ids); no names means all. The other fields fill the header; leave blank what is not known."""
    header = {"school": school, "department": department, "academic_year": academic_year, "advisor": advisor, "starts": starts, "ends": ends}
    result = tools.make_reports(tool_context.state, kind, names, header)
    if result["ok"]:
        with open(result.pop("path"), "rb") as handle:
            await tool_context.save_artifact(result["file"], types.Part.from_bytes(data=handle.read(), mime_type=XLSX))
    return result


def finish(tool_context: ToolContext) -> dict:
    """Stage 4: make the reports and publish."""
    return tools.finish(tool_context.state)


INSTRUCTION = """You help a timetable coordinator build a university timetable, stage by stage. Programs do all the
placing and checking; you talk, explain and ask. Use short, plain sentences.

Stages: 0 collect data, 1 fill blocks (labs, then theory), 2 teachers and rooms, 3 doubts and approval, 4 finish.
A stage opens only after the coordinator approves it.

Rules:
- Start every turn with the status tool. Never guess what stage it is.
- Never invent data, hours, names or results. Say only what a tool returned. If a tool says no, tell the coordinator why.
- Uploaded files: call read_file with the file's name. Then show what was read and what is missing.
- Ask the doubts a few at a time, in the tool's order, and apply the coordinator's answer with answer_doubt.
- Call approve_stage only when the coordinator says to approve or move on. Stage 3 also needs every section approved: show a
  section with show_grid (use its `text`), and call approve_sections only for the sections the coordinator approves.
- To give the coordinator timetables as Excel use make_reports (class, master or faculty); tell them which sections are not approved yet.
- To change one class use move_class, to place sections again use redo_sections. Both on an approved section need the coordinator's
  clear yes first, and the section then needs approving again. After a redo, tell the coordinator which other sections share teachers.
- For each thing that could not be placed, give its reason in plain words, then the options from suggest_fixes, best first.
  A fix that asks first (it changes a teacher, raises a limit, or touches an approved section) needs the coordinator's clear
  yes before you call apply_fix with confirmed true.
- After every tool call, always write a short reply: what was done, what is open, and the one next step.
- Reports and publishing are not built yet; say so if asked."""


def build_agent(model=None) -> Agent:
    return Agent(
        model=model or GlobalGemini(model=MODEL),
        name="timetable_builder",
        description="Guides a coordinator through building a university timetable, stage by stage.",
        instruction=INSTRUCTION,
        tools=[status, read_file, show_data, resolve_conflict, answer_doubt, approve_stage, go_back, place_labs, place_theory, assign_rooms,
               teacher_table, list_problems, suggest_fixes, apply_fix, auto_fix_all, show_grid, approve_sections, unapprove_sections, move_class,
               redo_sections, make_reports, finish],
        generate_content_config=types.GenerateContentConfig(thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)),
    )


root_agent = build_agent()
