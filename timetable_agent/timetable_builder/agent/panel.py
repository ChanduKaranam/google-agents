"""Sending side-panel screens: wrap A2UI messages as chat parts, and keep every step in ONE panel tab."""
from google.genai import types

from timetable_builder.ui import screens


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def a2ui_parts(messages):
    """A2UI messages as parts ADK turns into A2A DataParts (inline text/plain between <a2a_datapart_json> tags)."""
    import json
    out = []
    for message in messages:
        payload = json.dumps({"data": message, "metadata": {"mimeType": screens.MIME}}).encode()
        out.append(types.Part(inline_data=types.Blob(mime_type="text/plain", data=b"<a2a_datapart_json>" + payload + b"</a2a_datapart_json>")))
    return out


def next_surface(state, name):
    """A new surface id each time, so an earlier sheet in the chat is never overwritten."""
    state["screen_round"] = int(state.get("screen_round") or 0) + 1
    return f"{name}-{state['screen_round']}"


def new_tab(state):
    """The next screen opens in a tab of its own."""
    state["flow_surface"] = None


def show(state, build, whole=False):
    """Draw a step screen. Every step screen goes to ONE panel tab, sent again in full under the same id each time (checked
    in Gemini Enterprise on 11 Dec 2026: that replaces the tab instead of opening a new one). A tab the coordinator has closed is
    not opened again that way, so a screen they ask for in the chat gets a new one (new_tab). `whole`: not a step's screen, so
    it is drawn as it is even while a saved timetable is open."""
    if not state.get("flow_surface"):
        state["flow_surface"] = next_surface(state, "flow")
    messages = build(state["flow_surface"])
    if whole or not (state.get("version") or {}).get("opened"):
        return messages
    note = ""
    if state.get("teacher_timetable"):  # the steps place from scratch, so say what that does to a finished timetable
        note = ("⚠️ Saving changed subjects places every class again: the times and teachers will change." if state.get("step") == 4 else
                "⚠️ Giving teachers again can move classes." if state.get("step") == 6 and state.get("step6_view") == "list" else "")
    return screens.as_edit(messages, note)


def reply(text, messages=()):
    return types.Content(role="model", parts=[types.Part(text=text)] + a2ui_parts(list(messages)))
