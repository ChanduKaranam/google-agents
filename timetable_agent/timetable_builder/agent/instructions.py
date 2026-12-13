"""The model's instructions: the fixed text lives in instructions.md (easy to read and edit); this adds the live status."""
import re
from pathlib import Path

from timetable_builder.agent.data_review import upload_text
from timetable_builder.engine import session as tools


_HERE = Path(__file__).with_name("instructions.md")
# The text without its top comment (the <!-- --> note is for people editing the file).
INSTRUCTION = re.sub(r"\A<!--.*?-->\s*", "", _HERE.read_text(encoding="utf-8"), flags=re.S)


def status_text(state) -> str:
    """Where the coordinator is, in a few lines for the instruction. Works on an empty (new) session too."""
    full = {**tools.new_state(), **{key: state[key] for key in tools.new_state() if key in state}}
    now = tools.status(full)
    lines = [f"Step {state.get('step') or 1} of 7."]
    start = state.get("start") or {}
    if start.get("mode") == "copy":
        step = state.get("step") or 1
        lines.append(f"This is a NEW timetable, filled in from {start.get('from')}; that one stays as it is.")
        if step in (1, 2, 4, 5, 6) and step not in (start.get("kept") or []):
            lines.append(f"Step {step}'s filled-in data is beside the chat, waiting for their ok (keep_data) or new data.")
    if state.get("pending_change"):
        lines.append("A change is shown beside the chat and NOT saved: they press Save changes or Cancel.")
    if now["missing"]:
        lines.append("Data still missing: " + ", ".join(now["missing"]) + ".")
    lines += ["", "Checklist (show it after new data or when asked):", now["checklist"]]
    return "\n".join(lines)


def instruction(context) -> str:
    """ADK calls this before every model call, so the model always knows the step, and what was just uploaded, without a tool call."""
    return INSTRUCTION.replace("{status}", status_text(context.state) + upload_text(context.state))
