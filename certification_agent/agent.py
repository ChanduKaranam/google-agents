"""Certification Agent: Google Skills certification tracking, practice and graded quizzes.

Two roles from the college roster, decided by the signed-in email:
- faculty: who is behind, cohort counts, question bank, graded-quiz windows, marks export
- student: own progress, profile link, lab help, practice and graded quizzes

Served over A2A from Cloud Run so its A2UI v0.8 cards render in Gemini
Enterprise (`main_a2a.py`). Button clicks are routed in `handle_click` without
the model; typed messages go to the model, which calls tools in `tools.py`.
"""

import json
import logging
import re
from functools import cached_property

from google.adk.agents import Agent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models import Gemini
from google.genai import Client, types

from . import identity, surfaces, tools
from .a2ui import to_genai_parts
from .tools import get_store

logger = logging.getLogger(__name__)


class GlobalGemini(Gemini):
    """gemini-3.5-flash is served only from the `global` location, not the
    us-central1 runtime region (measured 2026-12-02). ADK's documented override."""

    @cached_property
    def api_client(self) -> Client:
        return Client(enterprise=True, location="global")


INSTRUCTION = """You are the Certification Agent for a college running Google Skills
certifications. The person you are talking to is: {caller?}

If that says "not on the roster", you can only help with lab steps and general
questions about the certifications. Do not call any other tool.

FOR EVERY QUESTION ABOUT PROGRESS, QUIZZES OR STUDENTS, CALL A TOOL. Never answer
those from memory, never invent a student, a count, a badge or a score.
Open your reply with the tool's `say` sentence, then add at most one or two
sentences. If a tool returns an `error`, tell the user its `say` plainly.

Students:
- "my progress", "how far am I", "what's left"      -> show_my_progress
- they send a skills.google/public_profiles/... link -> register_profile
- "quiz me", "practice"                              -> start_quiz(course_id, "practice")
- "graded quiz", "exam"                              -> start_quiz(course_id, "graded")
  A card shows each question with tappable options, so after start_quiz reply
  with only the `say` sentence: do not list the questions or options yourself.
  If they type an answer instead, A is choice 0, B is 1, and so on.
- an answer to a quiz question                       -> answer_quiz_question, then when all
  are answered, submit_quiz. Never tell them whether an answer is right before
  submit_quiz returns: you do not know the key, and must not guess it.
- help with a lab step: ask them to paste the exact step or error they see, then
  explain WHY the step is needed and what likely went wrong. Do not hand over a
  complete solution for a graded challenge lab. Labs change often; say when you
  are not sure your knowledge matches their lab.

Faculty (the tools refuse anyone else, so don't offer these to students):
- counts, overview, report                -> cohort_overview(path_id, section)
- who is behind / not started / to nudge  -> behind_list(path_id, section)
- one student                             -> student_detail(email)
- update / refresh progress now           -> refresh_progress
- track a new certification from a link   -> add_certification
- write questions: from the course NAME, write them yourself; from a course LINK
  or id, call course_outline first and write only from its objectives. Then
  save_draft_questions with the right source_type. Drafts are practice-only
  until approved (list_questions, approve_questions, retire_questions).
- supervised graded session               -> open_graded_quiz(course_id, minutes)
- marks                                   -> export_marks(course_id). You never
  write marks anywhere; faculty reviews and enters them.

Certifications and course ids: call list_certifications when you need them. The
first tracked certification is the default when the user doesn't name one."""


_TAGGED = re.compile(r"<a2a_datapart_json>(.*?)</a2a_datapart_json>", re.S)


def parse_user_action(raw: str) -> dict | None:
    """The userAction in a button click, or None for ordinary text."""
    for match in _TAGGED.finditer(raw or ""):
        try:
            payload = json.loads(match.group(1))
        except ValueError:
            continue
        data = payload.get("data") or payload
        action = data.get("userAction") if isinstance(data, dict) else None
        if action and action.get("name"):
            return action
    return None


def _default_path_id() -> str:
    paths = get_store().list_paths()
    return paths[0]["id"] if paths else ""


def handle_action(ctx, raw: str) -> tuple[str, list[dict]] | None:
    """Run a button click directly. Returns (reply, A2UI messages), or None if not a click."""
    action = parse_user_action(raw)
    if action is None:
        return None
    name, context = action["name"], action.get("context") or {}
    store = get_store()
    ctx.state["surface"] = None

    if name == "quiz_answer":
        result = tools.answer_quiz_question(context.get("attempt_id", ""),
                                            context.get("question_id", ""),
                                            context.get("choice", -1), tool_context=ctx)
    elif name == "quiz_submit":
        result = tools.submit_quiz(context.get("attempt_id", ""), tool_context=ctx)
    elif name == "start_practice":
        result = tools.start_quiz(context.get("course_id", ""), "practice", tool_context=ctx)
    elif name == "show":
        view, path_id = context.get("view"), context.get("path_id") or _default_path_id()
        if view == "practice_picker":
            if identity.resolve(ctx.user_id, store) is None:
                return tools._not_on_roster()["say"], []
            return "Pick a course to practise.", surfaces.practice_picker(store.list_paths())
        result = {
            "my_progress": lambda: tools.show_my_progress(tool_context=ctx),
            "certifications": lambda: tools.list_certifications(tool_context=ctx),
            "cohort": lambda: tools.cohort_overview(path_id, tool_context=ctx),
            "behind": lambda: tools.behind_list(path_id, tool_context=ctx),
        }.get(view, lambda: {"say": "I don't know that button."})()
    else:
        result = {"say": "I don't know that button."}

    picked = ctx.state.get("surface")
    ctx.state["surface"] = None
    messages = surfaces.render(picked, store) if picked else []
    say = result["say"]
    if name == "quiz_answer" and "error" not in result:
        say = ""  # the next question card speaks for itself
    return say, messages


def _incoming_text(callback_context: CallbackContext) -> str:
    """The user turn's text plus inline-data parts, where A2A clicks arrive."""
    content = callback_context.user_content
    if not content or not content.parts:
        return ""
    raw = "".join(part.text or "" for part in content.parts)
    raw += "".join((part.inline_data.data or b"").decode("utf-8", "replace")
                   for part in content.parts if part.inline_data)
    return raw


def _caller_line(person: dict | None) -> str:
    if person is None:
        return "not on the roster (unknown user)"
    return f"{person.get('name') or person['email']}, role: {person['role']}"


def _chips_for(ctx) -> list[dict]:
    person = identity.resolve(ctx.user_id, get_store())
    return surfaces.chips(surfaces.chip_labels(person["role"] if person else None))


def handle_click(callback_context: CallbackContext) -> types.Content | None:
    """Before the model: note who is calling, and answer button clicks directly.

    A click skips the model: asked to re-derive a routed answer, a model will
    sometimes answer differently. Any failure falls through to the model rather
    than costing the user their turn.
    """
    try:
        person = identity.resolve(callback_context.user_id, get_store())
        callback_context.state["caller"] = _caller_line(person)
        handled = handle_action(callback_context, _incoming_text(callback_context))
        if handled is None:
            return None
        reply, messages = handled
        parts = [types.Part(text=reply)] if reply else []
        parts.extend(to_genai_parts(messages + _chips_for(callback_context)))
        return types.Content(role="model", parts=parts)
    except Exception:  # noqa: BLE001 - never cost the user their turn
        logger.warning("Could not handle A2UI action", exc_info=True)
        return None


def render_surface(callback_context: CallbackContext) -> types.Content | None:
    """After the model: draw whatever card a tool picked, plus the chips."""
    try:
        picked = callback_context.state.get("surface")
        callback_context.state["surface"] = None
        messages = surfaces.render(picked, get_store()) if picked else []
        messages += _chips_for(callback_context)
        return types.Content(role="model", parts=to_genai_parts(messages)) if messages else None
    except Exception:  # noqa: BLE001 - a broken card must not break the answer
        logger.warning("Could not render A2UI surface", exc_info=True)
        return None


root_agent = Agent(
    model=GlobalGemini(model="gemini-3.5-flash"),
    name="certification_agent",
    description=("Google Skills certifications for students and faculty: progress,"
                 " who is behind, lab help, practice and graded quizzes."),
    instruction=INSTRUCTION,
    tools=tools.ALL_TOOLS,
    before_agent_callback=handle_click,
    after_agent_callback=render_surface,
)
