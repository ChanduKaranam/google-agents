"""The enrollment flow, as plain functions: no ADK, no Google calls.

The program drives every step, so a click never depends on what the model decides:

  course list -> Enroll / Unenroll -> "Enroll in X?" -> "Are you sure?" -> saved

Each function returns (text, messages): the sentence to show and the A2UI messages to draw.
`state` is the chat's session state (a dict); `pending` holds the step in progress.
"""

from . import progress, screenshots, ui


def next_surface(state: dict, name: str) -> str:
    """A new surface id each time, so an earlier screen in the chat is never overwritten."""
    state["screen_round"] = int(state.get("screen_round") or 0) + 1
    return f"{name}-{state['screen_round']}"


def _names(store, ids) -> list[str]:
    return [p["name"] for p in store.list_paths() if str(p["id"]) in ids]


def courses_screen(state: dict, store, user_id: str, note: str = "", new_tab: bool = False) -> list[dict]:
    """The side panel. Sent again under the SAME id it replaces the open tab (checked in Gemini Enterprise by the
    timetable builder), so a button press updates the panel in place. A panel the student closed is not reopened that
    way, so `new_tab` gives a new id: use it when the student asks for the list in the chat."""
    if new_tab or not state.get("panel_id"):
        state["panel_id"] = next_surface(state, "courses")
    return ui.course_panel(state["panel_id"], store.list_paths(), store.enrolled_ids(user_id), note)


def progress_screen(state: dict, store, user_id: str, path_id: str, note: str = "", new_tab: bool = False) -> list[dict]:
    """One certification's courses with the student's progress, in the same panel tab as the list."""
    path = store.get_path(path_id)
    record = store.get_progress(user_id, path_id) or progress.new_record(user_id, path)
    state["open_path"] = str(path_id)
    if new_tab or not state.get("panel_id"):
        state["panel_id"] = next_surface(state, "courses")
    return ui.progress_panel(state["panel_id"], path, progress.course_rows(record, path),
                             progress.summary(record, path), note)


def start(state: dict, store, user_id: str) -> tuple[str, list[dict]]:
    """First thing in a chat: ask whether to enroll in a new certification or carry on with an enrolled one."""
    enrolled = store.enrolled_ids(user_id)
    if not enrolled:
        return ("You are not enrolled in any certification yet. Pick one from the list beside the chat.",
                courses_screen(state, store, user_id, new_tab=True))
    names = "; ".join(_names(store, enrolled))
    text = f"You are enrolled in: {names}. What would you like to do?"
    return text, ui.buttons(next_surface(state, "welcome"), "", [  # the sentence is the chat text: not repeated
        ("Continue with my certifications", "continue", {}),
        ("Enroll in a new certification", "show_courses", {})])


def _detail(path: dict) -> str:
    count = path.get("activities") or len(path.get("courses") or [])
    return f"{count} courses" if count else ""


def _confirm(state: dict, pending: dict, path: dict) -> tuple[str, list[dict]]:
    """A question card. The card holds the whole question, so the chat text is empty (no repeat)."""
    enroll = pending["action"] == "enroll"
    if pending["step"] == 1:
        heading = "Enroll in this certification?" if enroll else "Unenroll from this certification?"
        detail, yes = _detail(path), "Yes"
    else:
        heading = "Please confirm"
        detail = ("You will be enrolled in this certification. You can unenroll later." if enroll else
                  "It will be removed from your list. Your saved progress is kept.")
        yes = "Yes, enroll" if enroll else "Yes, unenroll"
    return "", ui.question_card(next_surface(state, "confirm"), heading, path["name"], detail,
                                [(yes, "confirm", {"step": pending["step"]}), ("Cancel", "cancel", {})])


def handle_action(state: dict, store, user_id: str, action: dict) -> tuple[str, list[dict]] | None:
    """Answer a button press. None when the press is not one of ours (the model then answers)."""
    name = action.get("name")
    context = action.get("context") or {}

    if name == "show_courses":
        state["pending"] = None
        return "Here are the certifications.", courses_screen(state, store, user_id, new_tab=True)

    if name == "continue":
        enrolled = sorted(store.enrolled_ids(user_id))
        if not enrolled:
            return start(state, store, user_id)
        if len(enrolled) == 1:
            path = store.get_path(enrolled[0])
            return (f"Here is {path['name']}.", progress_screen(state, store, user_id, enrolled[0], new_tab=True))
        options = [(p["name"], "open", {"path_id": str(p["id"])}) for p in store.list_paths() if str(p["id"]) in enrolled]
        return "", ui.question_card(next_surface(state, "pick"), "Continue", "Which certification do you want to open?",
                                    "", options, stacked=True)

    if name == "open":
        path = store.get_path(str(context.get("path_id") or ""))
        if path is None or path["id"] not in store.enrolled_ids(user_id):  # only an enrolled certification opens
            return "You are not enrolled in that certification.", courses_screen(state, store, user_id)
        return f"Here is {path['name']}.", progress_screen(state, store, user_id, path["id"])

    if name == "back":
        state["open_path"] = None
        return "", courses_screen(state, store, user_id)

    if name == "save_shot":
        pending = state.get("shot")
        state["shot"] = None
        if not pending or pending.get("path_id") not in store.enrolled_ids(user_id):
            return "That choice has expired. Paste the screenshot again.", []
        path = store.get_path(pending["path_id"])
        record = store.get_progress(user_id, path["id"]) or progress.new_record(user_id, path)
        after, applied, rejected = progress.apply_updates(
            record, path, pending["updates"], "screenshot", screenshots.today_ist())
        after["shots"] = (record.get("shots", []) + pending.get("hashes", []))[-20:]  # to notice the same picture twice
        store.save_progress(after)
        note = f"Saved {len(applied)} update{'s' if len(applied) != 1 else ''} from your screenshot."
        return note, progress_screen(state, store, user_id, path["id"], note=note)

    if name == "cancel_shot":
        state["shot"] = None
        return "Okay, nothing was saved.", []

    if name == "update_help":
        return ("To update your progress, paste a screenshot of this certification's page on Google Skills here in the "
                "chat. I will read it and ask you to confirm before saving anything."), []

    if name in ("enroll", "unenroll"):
        path = store.get_path(str(context.get("path_id") or ""))
        if path is None:  # only ids from our own catalogue count, whatever the press carried
            return "I could not find that certification.", courses_screen(state, store, user_id)
        enrolled = path["id"] in store.enrolled_ids(user_id)
        if name == "enroll" and enrolled:
            return f"You are already enrolled in {path['name']}.", []
        if name == "unenroll" and not enrolled:
            return f"You are not enrolled in {path['name']}.", []
        state["pending"] = {"action": name, "path_id": path["id"], "step": 1}
        return _confirm(state, state["pending"], path)

    if name == "cancel":
        state["pending"] = None
        return "Cancelled. Nothing was changed.", courses_screen(state, store, user_id)

    if name == "confirm":
        pending = state.get("pending")
        path = store.get_path(pending["path_id"]) if pending else None
        if not pending or path is None or int(context.get("step") or 0) != pending["step"]:
            state["pending"] = None  # an old button: ask again instead of acting on it
            return "That choice has expired. Pick the certification again.", courses_screen(state, store, user_id)
        if pending["step"] == 1:
            state["pending"] = {**pending, "step": 2}
            return _confirm(state, state["pending"], path)
        state["pending"] = None
        if pending["action"] == "enroll":
            store.enroll(user_id, path["id"])
            note = f"You are enrolled in {path['name']}."
            done = ("Done", f"✅ Enrolled in {path['name']}", "Open it from the Enrolled tab to see its courses.")
        else:
            store.unenroll(user_id, path["id"])
            note = f"You are no longer enrolled in {path['name']}."
            done = ("Done", f"Unenrolled from {path['name']}", "Your saved progress is kept if you enroll again.")
        result = ui.question_card(next_surface(state, "done"), *done)
        return "", result + courses_screen(state, store, user_id, note)

    return None
