"""Certification Agent: students enroll in Google Skills certifications and then work through them.

This version covers enrollment only. Served over A2A from Cloud Run (`main_a2a.py`) so the
course list can open as a side panel beside the chat (A2UI v0.9, see `ui.py`). Sessions live
in Agent Engine (see `runtime.py`).

Button presses are answered by `handle_click` in code, before the model runs
(`enroll_flow.py`); typed messages go to the model, which calls the tools below.
"""

import logging
from functools import cached_property

from google.adk.agents import Agent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models import Gemini
from google.adk.models.llm_request import LlmRequest
from google.adk.tools import ToolContext
from google.genai import Client, types

from . import enroll_flow, progress, research, screenshots, skills, ui
from .store import get_store

logger = logging.getLogger(__name__)


class GlobalGemini(Gemini):
    """gemini-3.5-flash and -flash-lite are served only from the `global`
    location, not the us-central1 runtime region (measured 2026-12-02).
    ADK's documented override."""

    @cached_property
    def api_client(self) -> Client:
        return Client(enterprise=True, location="global")


INSTRUCTION = """You are the Certification Agent for students doing Google Skills certifications.

At the start of a conversation, and whenever the student asks what they can do, call
`start`. Open your reply with the tool's `say` sentence and add nothing else: the screen
that goes with it is drawn for you.

"show the courses", "what certifications are there", "I want to enroll": call `show_courses`.
"what am I enrolled in", "my courses": call `my_enrollments`.
"how am I doing", "my progress", "open my certification", "what is left": call `my_progress`.
Report progress only from what a tool returned. Never estimate a percentage or say a course
is done unless a tool said so.

Enrolling and unenrolling are done with buttons on the screen, with two confirmations.
Never say someone is enrolled or removed yourself: only a tool or the screen can say that.
Never write screen code, tables or lists of certifications in the chat.
To update progress the student pastes a screenshot of their certification page in the chat;
that is read for you and they confirm with a button. Never claim you updated progress yourself.
Questions about a course: call `course_info` first and answer from its description, saying it is Google's
own description. If the student wants more detail than that, call `course_search`, say the extra comes from
a web search, and list its sources under the answer as links. If neither returns anything, say so; never
fill in from memory what a course covers.
Doubts: answer any doubt a student has about a course or the topics in it, including a quiz question they
paste or send as a screenshot. Give the answer with a short reason so they can follow it. Say when you are
not sure. What the course itself says comes only from `course_info`; your own explanation of a topic is
general knowledge, so do not present it as the course's text. For a lab, ask for its name and the exact
step or error. Never give out or ask for credentials, and never claim a lab step is done or a lab is
passed: Google Skills's own score check decides that. `course_info` is needed only when they name a course.
If asked anything else about the certifications, answer briefly. Never invent a course
status, a badge or a score."""


def start(tool_context: ToolContext) -> dict:
    """Open the conversation: ask whether to enroll in a new certification or continue with an enrolled one."""
    text, messages = enroll_flow.start(tool_context.state, get_store(), tool_context.user_id)
    tool_context.state["draw"] = messages
    return {"say": text}


def show_courses(tool_context: ToolContext) -> dict:
    """Open the side panel with every certification and Enroll / Unenroll buttons."""
    tool_context.state["draw"] = enroll_flow.courses_screen(
        tool_context.state, get_store(), tool_context.user_id, new_tab=True)  # asked for in the chat: a fresh tab
    return {"say": "Here are the certifications. Use Enroll beside the one you want."}


def my_enrollments(tool_context: ToolContext) -> dict:
    """List the certifications the student is enrolled in."""
    store = get_store()
    enrolled = store.enrolled_ids(tool_context.user_id)
    names = [p["name"] for p in store.list_paths() if p["id"] in enrolled]
    return {"say": ("You are enrolled in: " + "; ".join(names) + ".") if names
            else "You are not enrolled in any certification yet.", "enrolled": names}


def my_progress(tool_context: ToolContext, path_id: str = "") -> dict:
    """Show the student's progress in one of their certifications: its courses and where they stand.
    path_id is optional: leave it empty to use the certification they have open, or their only one."""
    state, store, user = tool_context.state, get_store(), tool_context.user_id
    enrolled = store.enrolled_ids(user)
    if not enrolled:
        return {"say": "You are not enrolled in any certification yet. Use show_courses to enroll."}
    wanted = str(path_id or "").strip() or state.get("open_path") or (next(iter(enrolled)) if len(enrolled) == 1 else "")
    if not wanted:
        names = [p["name"] for p in store.list_paths() if str(p["id"]) in enrolled]
        return {"say": "You are enrolled in: " + "; ".join(names) + ". Which one do you want to see?"}
    if wanted not in enrolled:
        return {"say": "You are not enrolled in that certification."}
    state["draw"] = enroll_flow.progress_screen(state, store, user, wanted, new_tab=True)
    path = store.get_path(wanted)
    record = store.get_progress(user, wanted) or progress.new_record(user, path)
    return {"say": progress.summary(record, path)}


def _find_course(tool_context: ToolContext, course: str) -> tuple[dict, dict] | None:
    """(path, course) for a course name the student said, among their certifications (the open one first)."""
    state, store = tool_context.state, get_store()
    enrolled = store.enrolled_ids(tool_context.user_id)
    for path_id in ([state["open_path"]] if state.get("open_path") in enrolled else []) + sorted(enrolled):
        path = store.get_path(path_id)
        course_id = progress.match_course(course, path)
        if course_id is not None:
            return path, next(c for c in path["courses"] if str(c["id"]) == course_id)
    return None


def course_info(tool_context: ToolContext, course: str) -> dict:
    """What one course in the student's certification covers: Google's own description of it, read from its Google Skills
    page when that is public, else from the certification's page. Use it first for any question about a course.
    course: the course name as the student said it."""
    found = _find_course(tool_context, course)
    if found is None:
        return {"say": "I could not find that course in your certifications. Tell me its name as it appears on Google Skills."}
    path, item = found
    out = {"course": item["name"], "path": path["name"], "description": item.get("description") or "",
           "source": "the certification's page on Google Skills"}
    host = "partner.skills.google" if "partner" in (path.get("url") or "") else "www.skills.google"
    try:
        info = skills.fetch_course(item["id"], host)
        out.update(description=info["description"] or out["description"], topics=info["about"][:10],
                   teaches=info["teaches"][:10], source="the course's page on Google Skills")
    except Exception:  # noqa: BLE001 - some course pages need a login; the saved description is the fallback
        logger.info("Could not read course %s", item["id"], exc_info=True)
    if not out["description"]:
        return {"say": f"I found {item['name']} in {path['name']}, but have no official description of it.",
                "course": item["name"], "path": path["name"]}
    return out


async def course_search(tool_context: ToolContext, course: str, question: str = "") -> dict:
    """Search the web for more about a course than its official description gives. Use it only when the student wants
    more detail after `course_info`, or when `course_info` had no description. Always show the sources it returns.
    course: the course name. question: what the student wants to know."""
    found = _find_course(tool_context, course)
    if found is None:
        return {"say": "I could not find that course in your certifications."}
    path, item = found
    try:
        result = await research.search_course(_client(), item["name"], path["name"], question, item.get("description") or "")
    except Exception:  # noqa: BLE001
        logger.warning("Course search failed", exc_info=True)
        return {"say": "The web search did not work just now. Please try again."}
    if not result["sources"] or not result["answer"]:
        return {"say": "I could not find reliable details on the web for that course.", "course": item["name"]}
    return {"course": item["name"], "from_web_search": result["answer"], "sources": result["sources"]}


def handle_click(callback_context: CallbackContext) -> types.Content | None:
    """Before the model: answer a button press directly. Any failure falls through to the model
    rather than costing the student their turn."""
    try:
        content = getattr(callback_context, "user_content", None)
        action = ui.user_action(content.parts if content else None)
        if action is None:
            return None
        handled = enroll_flow.handle_action(callback_context.state, get_store(), callback_context.user_id, action)
        if handled is None:
            return None
        text, messages = handled
        parts = ([types.Part(text=text)] if text else []) + ui.a2ui_parts(messages)
        return types.Content(role="model", parts=parts)
    except Exception:  # noqa: BLE001
        logger.warning("Could not handle a button press", exc_info=True)
        return None


def _client() -> Client:
    return root_agent.model.api_client


async def handle_upload(callback_context: CallbackContext) -> types.Content | None:
    """Before the model: a screenshot pasted in the chat. Read it, work out what would change and ask the
    student to confirm. Nothing is saved here. The picture is not stored; only its fingerprint is kept
    (on Save) so the same picture is noticed if used twice."""
    try:
        content = getattr(callback_context, "user_content", None)
        parts = content.parts if content else []
        images = screenshots.collect_images(parts)
        if not images:
            if screenshots.has_upload_marker(parts):
                logger.warning("Upload marker without image bytes: %s", screenshots.describe_parts(parts))
                return types.Content(role="model", parts=[types.Part(text=(
                    "I could not receive that file as an image. Please paste the screenshot again as a PNG or JPEG."))])
            return None
        logger.info("Screenshot upload: %s", screenshots.describe_parts(parts))
        state, store, user = callback_context.state, get_store(), callback_context.user_id
        enrolled = store.enrolled_ids(user)
        wanted = state.get("open_path") or (next(iter(enrolled)) if len(enrolled) == 1 else "")
        if not enrolled or wanted not in enrolled:
            say = ("You are not enrolled in any certification yet, so there is nothing to update." if not enrolled else
                   "Open the certification you want to update first (Continue with my certifications, then Open), "
                   "then paste the screenshot.")
            return types.Content(role="model", parts=[types.Part(text=say)])
        path = store.get_path(wanted)
        record = store.get_progress(user, wanted) or progress.new_record(user, path)
        images = [i for i in images[:screenshots.MAX_IMAGES] if len(i["data"]) <= screenshots.MAX_IMAGE_BYTES]
        if not images:
            return types.Content(role="model", parts=[types.Part(text="That image is too large. Please send a smaller screenshot.")])
        hashes = [screenshots.fingerprint(i["data"]) for i in images]
        if all(h in record.get("shots", []) for h in hashes):
            return types.Content(role="model", parts=[types.Part(text="You already used this screenshot, so nothing is new in it.")])
        client = _client()
        pages = [await screenshots.read_screenshot(client, image) for image in images]
        if not any(page.get("courses") for page in pages) or not any(page.get("is_skills_page") for page in pages):
            return None  # not a path page (a quiz question, a lab error...): the chat model answers it as a doubt
        result = screenshots.plan(pages, path, record)
        text = screenshots.describe(result, path)
        if not result["updates"] or not result["applied"]:
            return types.Content(role="model", parts=[types.Part(text=text)])
        state["shot"] = {"path_id": str(wanted), "updates": result["updates"], "hashes": hashes}
        buttons = ui.buttons(enroll_flow.next_surface(state, "shot"), "",
                             [("Save these", "save_shot", {}), ("Cancel", "cancel_shot", {})])
        return types.Content(role="model", parts=[types.Part(text=text)] + ui.a2ui_parts(buttons))
    except Exception:  # noqa: BLE001
        logger.warning("Could not read the screenshot", exc_info=True)
        return types.Content(role="model", parts=[types.Part(text=(
            "I could not read that screenshot. Nothing was changed. Please try again with a clearer screenshot."))])


def draw_screen(callback_context: CallbackContext) -> types.Content | None:
    """After the model: draw the screen a tool picked."""
    try:
        messages = callback_context.state.get("draw")
        callback_context.state["draw"] = None
        return types.Content(role="model", parts=ui.a2ui_parts(messages)) if messages else None
    except Exception:  # noqa: BLE001 - a broken screen must not break the answer
        logger.warning("Could not draw a screen", exc_info=True)
        return None


def hide_screens(callback_context: CallbackContext, llm_request: LlmRequest) -> None:
    """Before the model reads the chat: screens' code and Gemini Enterprise's button-press words are left out.
    Given its own earlier screens, a model tends to write one out in the chat."""
    kept = []
    for content in llm_request.contents or []:
        parts = [p for p in (content.parts or [])
                 if not ui.is_action_part(p) and (p.text or "").strip() != ui.ACTION_PLACEHOLDER]
        if parts:
            content.parts = parts
            kept.append(content)
    llm_request.contents = kept
    return None


root_agent = Agent(
    model=GlobalGemini(model="gemini-3.5-flash-lite"),
    name="certification_agent",
    description="Helps students enroll in Google Skills certifications and keep track of them.",
    instruction=INSTRUCTION,
    tools=[start, show_courses, my_enrollments, my_progress, course_info, course_search],
    before_agent_callback=[handle_upload, handle_click],
    before_model_callback=hide_screens,
    after_agent_callback=draw_screen,
)
