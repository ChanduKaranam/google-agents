"""The tools the model may call. Each is a thin wrapper: the work is done by the engine, and the result is a short dict."""
import re

from google.adk.tools import ToolContext
from google.genai import types

from timetable_builder.agent.data_review import save_review
from timetable_builder.agent.panel import XLSX
from timetable_builder.agent.state import data_of, run_on_state, save_all
from timetable_builder.agent.steps.common import chosen_sections, flow_scope
from timetable_builder.agent.steps.step4 import step4_result
from timetable_builder.agent.steps.start import copying
from timetable_builder.agent.steps.step6 import clear_faculty, give_teacher_to
from timetable_builder.agent.steps.step5 import with_rooms
from timetable_builder.engine import session as tools
from timetable_builder.engine.data import combine_inputs
from timetable_builder.engine.data.doubt_words import said_values
from timetable_builder.ui import screens
from timetable_builder.ui import sheet_page


def give_teacher(subject: str, teacher: str, tool_context: ToolContext, hours: int = 0) -> dict:
    """Step 6: the coordinator says in the chat who teaches a subject ("T005 teaches Maths", "give C lab to Dr X, 6 hours").
    `subject`: the subject's name or code; `teacher`: their Faculty ID or exact name (a teacher of any saved timetable will do); `hours`: their new weekly hours for
    that kind of class, only if said (0 = keep). The panel updates by itself; say one short line."""
    state = tool_context.state
    if state.get("step") != 6:
        return {"ok": False, "error": "Only in step 6 (teachers)."}
    message, ok = give_teacher_to(state, subject, f"{teacher}, {hours}" if hours else teacher)
    if not ok:
        return {"ok": False, "error": message}
    state["screen"] = "step6"
    return {"ok": True, "saved": message}


def put_class(section: str, subject: str, day: str = "", period: str = "", tool_context: ToolContext = None, mode: str = "move",
              from_day: str = "") -> dict:
    """Steps 4-7, and any opened timetable: the coordinator asks to move, put or add a class in a section's week ("put Kannada on Monday P4 in
    1ECE05"). `period`: "P4" or a start time "11:45", ONLY when they said the time. When they left it open ("any time on
    Tuesday", "some other time", "find a free slot"), leave `period` empty (and `day` too when any day is fine): the program
    tries every time, checks teachers, rooms and rules, and picks one with no clash. Never guess a period. `mode`: "move"
    (default: one of its classes goes there; its periods a week stay the same) or "add" (an extra period, only when they say
    add/extra). `from_day`: which of its classes to move, if they said. Classes already in that slot are placed again by the
    program, keeping the rules. Say what `done` says; if `broken` is not empty, tell them which rules break, that "undo my
    last change" takes it back, and offer only the times in `free_times` (they have no clash; none listed: say so). Never say
    done when ok is false: say the error and any `free_times`."""
    state = tool_context.state
    if state.get("step") not in (4, 5, 6, 7) or not state.get("flow_timetable"):
        return {"ok": False, "error": "Classes can be moved once step 4 has put the subjects into the weeks."}
    from timetable_builder.engine.scheduling.class_mover import best_slots, open_slots
    from timetable_builder.engine.scheduling.class_mover import put_class as mover
    rows = {r["section"].casefold(): r for r in chosen_sections(state)}
    row = rows.get(str(section).strip().casefold())
    if row is None:
        return {"ok": False, "error": f"No section {section}. The sections are {', '.join(r['section'] for r in chosen_sections(state))}."}
    mode = "add" if str(mode).strip().lower() == "add" else "move"
    day, period = str(day or "").strip(), str(period or "").strip()
    if _finished(state):  # only this section's week changes; the other steps place every week again
        from timetable_builder.agent.steps.step7 import move_class
        done = move_class(state, row, subject, day, period, mode, from_day)
        times = {"free_times": done["free_times"]} if "free_times" in done else {}
        if not done["ok"]:
            return {"ok": False, "error": done["error"], **times}
        state["screen"] = "step7"
        return {"ok": True, "done": done["message"], "broken": done["broken"], **times, "next": "Not saved yet: they press Save draft to keep it."}
    if not (day and period):  # teachers and rooms come later (or again): only the section's own week decides
        from timetable_builder.agent.steps.step7 import none_free
        data, scope = data_of(state), flow_scope(state)
        slots, error = open_slots(data, row, state["flow_timetable"], subject, day, mode, from_day, scope)
        go = lambda s: mover(data, row, state["flow_timetable"], subject, s[0], s[1], mode, s[2], scope)  # noqa: E731
        found, why = best_slots(slots, go, go)
        if not found:
            return {"ok": False, "error": error or none_free(subject, row["section"], day, why)}
        day, period, from_day = found[0][0]
    done = mover(data_of(state), row, state["flow_timetable"], subject, day, period, mode, from_day, flow_scope(state))
    if not done["ok"]:
        return {"ok": False, "error": done["error"]}
    state["class_changes"] = (state.get("class_changes") or []) + [
        {"section": row["section"], "subject": done["moved"][0][0], "day": done["moved"][0][2].split()[0], "period": period.upper(),
         "mode": mode, "from_day": from_day}]
    if state.get("step") == 4:
        state["screen"] = "step4"
    else:  # the teachers were given on the old weeks: give them again
        step4_result(state)
        state["step"], state["step6_view"], state["screen"] = 5, "check", "step6"
    return {"ok": True, "done": done["message"], "broken": done["broken"],
            "next": "" if state.get("step") == 4 else "Teachers are given again on the changed week (step 6)."}


def _finished(state) -> bool:
    """A timetable at step 7, or a saved one that was opened and not placed again since."""
    return state.get("step") == 7 or bool((state.get("version") or {}).get("opened") and state.get("teacher_timetable"))


def undo_class_change(tool_context: ToolContext) -> dict:
    """Steps 4-7: take back the coordinator's last put_class change. Say one short line."""
    state = tool_context.state
    if _finished(state):
        from timetable_builder.agent.steps.step7 import undo
        said = undo(state)
        if said is None:
            return {"ok": False, "error": "There is no change to undo."}
        state["screen"] = "step7"
        return {"ok": True, "undone": said}
    changes = state.get("class_changes") or []
    if not changes:
        return {"ok": False, "error": "There is no change to undo."}
    last = changes.pop()
    state["class_changes"] = changes
    if state.get("step") == 4:
        state["screen"] = "step4"
    else:
        step4_result(state)
        state["step"], state["step6_view"], state["screen"] = 5, "check", "step6"
    return {"ok": True, "undone": f"{last['subject']} on {last['day']} {last['period']} in {last['section']}"}


def change_data(request: str, tool_context: ToolContext) -> dict:
    """Any change to the data asked for in words: seats, rooms, which rooms a lab uses, a subject's periods a week, a
    section's students, a teacher's subjects or hours, adding or removing a row ("30 seats for all labs", "C lab is 3
    periods a week", "remove room A1221"). `request`: what they asked, in their words. The program checks each change and
    shows them beside the chat with Save changes / Cancel; nothing is saved until they press Save. Say how many changes are
    shown and ask them to check and press Save; say each `problems` and `unclear` as it is. Never say saved."""
    from timetable_builder.agent.data_change import plan_change
    state = tool_context.state
    for key, value in tools.new_state().items():
        if key not in state:
            state[key] = value
    result = plan_change(state, request)
    if result["ok"]:
        state["screen"] = "change"
    return {"ok": result["ok"], "changes": len(result["rows"]), "problems": result["problems"], "unclear": result["unclear"]}


def set_subject_hours(subject: str, hours: int, tool_context: ToolContext, more: bool = False) -> dict:
    """Every teacher of ONE subject gets weekly hours for it ("give the Communicative English teachers 25 hours", "25 for each",
    "5 more hours for the Problem solving using C teachers"). `subject`: as the panel shows it ("Communicative English",
    "Problem solving using C lab"; a lab is its own subject, so theory and lab hours of one subject are two calls); `hours`: the
    weekly total for each teacher, or `more`=True to add that many. The program finds the teachers, shows the changes beside
    the chat with Save changes / Cancel; nothing is saved until they press Save. Say how many teachers and ask them to check
    and press Save. Use this, not change_data or the data sheet, when they give hours for the teachers of a subject."""
    from timetable_builder.agent.data_change import plan_subject_hours
    state = tool_context.state
    for key, value in tools.new_state().items():
        if key not in state:
            state[key] = value
    result = plan_subject_hours(state, subject, hours, more)
    if result["ok"]:
        state["screen"] = "change"
    return result


def look_up(question: str, tool_context: ToolContext) -> dict:
    """The facts for a question about the data or the timetable ("why is 1CSE07 short of a lab room?", "where is A1107
    used?", "what does T012 teach?", "how many periods is C lab?"). `question`: their words, with every section, room,
    subject and teacher they named. Answer only from what it returns, in a short table; if it does not have the answer,
    say so plainly."""
    from timetable_builder.agent.data_change import look_up as facts
    state = tool_context.state
    for key, value in tools.new_state().items():
        if key not in state:
            state[key] = value
    return facts(state, question)


def show_this_timetable(tool_context: ToolContext, section: str = "") -> dict:
    """The coordinator wants to SEE the timetable they are working on, now or again ("show me the timetable", "show it again",
    "show 1CSE05", "where is the timetable") or closed its screen ("I closed it by mistake, open it again"), in any step: it opens beside the chat as it stands, changes included. `section`: only if they
    named one. Say one short line; never write the week out in the chat and never make a file for this."""
    state = tool_context.state
    if section:
        names = [r["section"] for r in chosen_sections(state)] if (state.get("scope") or {}).get("year") else []
        name = next((n for n in names if n.casefold() == str(section).strip().casefold()), None)
        if name is None:
            return {"ok": False, "error": f"No section {section}" + (f". The sections are {', '.join(names)}." if names else ": no timetable is open.")}
        state["open_tab"] = name
    state["screen"] = "now"
    if getattr(tool_context, "actions", None) is not None:
        tool_context.actions.skip_summarization = True  # the screen's own line is the whole answer
    if _finished(state):
        state["step"] = 7  # an opened one whose subjects, rooms or teachers were being edited: the weeks, not that form
        return {"ok": True, "panel": "the timetable"}
    if state.get("step"):
        return {"ok": True, "panel": f"step {state['step']}: the timetable is not finished yet"}
    return {"ok": True, "panel": "the saved timetables: none is open in this chat yet"}


def show_teachers(tool_context: ToolContext, branches: list[str] | None = None, year: int = 0, name: str = "", order: str = "") -> dict:
    """The faculty list of ALL saved timetables, with where each teaches and their periods a week ("give me the faculty list and
    their usage", "who teaches in both CSE and ECE", "who has the fewest classes", "where does Dr X teach"): the table opens beside
    the chat. `branches`: only if named; with two or more, those who teach in every one of them. `year`: only if said. `name`: a
    teacher's name or ID, or a subject, if they named one. `order`: "fewest" when they ask who has the least. Say the count and
    answer from `teachers` (the first ones only) in a few words or a short table; never list them all, the table has them."""
    from timetable_builder.agent.steps.people import find_people, saved
    state = tool_context.state
    book = saved(state)
    if not book:
        return {"ok": False, "error": "The saved timetables cannot be reached just now, or none is saved yet."}
    every = {s["programme"].casefold(): s["programme"] for s in book["sections"].values()}
    asked = [str(b).strip() for b in branches or [] if str(b).strip()]
    unknown = [b for b in asked if b.casefold() not in every]
    if unknown:
        return {"ok": False, "error": f"No saved timetable for {', '.join(unknown)}. The saved branches are {', '.join(sorted(every.values()))}."}
    order = "fewest" if "few" in str(order).lower() or "least" in str(order).lower() else ""
    found = find_people(book, asked, int(year or 0), name, order)
    state["screen"], state["teachers_for"] = "teachers", {"branches": asked, "year": int(year or 0), "name": name, "order": order}
    return {"ok": True, "count": len(found), "teachers": [
        {"id": p["id"], "name": p["name"], "teaches in": [f"{b} Year {y}" for b, y, _ in p["where"]], "subjects": p["subjects"], "theory": p["theory"],
         "lab": p["lab"], "occupied periods": p["total"], "total periods in their week": p["week"]} for p in found[:5]],
        "note": "The table beside the chat lists everyone: never write a table or list of them in the chat. The total is how many periods the week has, not the most they may teach: that limit is not saved."}


def free_rooms(day: str, tool_context: ToolContext, period: str = "", kind: str = "", year: int = 0) -> dict:
    """Which rooms no saved timetable uses at a time ("which labs are free on Tuesday P3?"). `period`: "P3" or a time "10:45"; empty
    for the whole day. `kind`: "lab" or "classroom" if they said so. `year`: whose period times "P3" means, if said (years have
    different times). Say the day and the clock times from `when`; a short list, then how many more."""
    from timetable_builder.agent.steps.people import saved
    from timetable_builder.engine.scheduling.week import norm_time, parse_days
    from timetable_builder.storage.term_use import free_rooms as free
    state = tool_context.state
    book = saved(state)
    if not book:
        return {"ok": False, "error": "The saved timetables cannot be reached just now, or none is saved yet."}
    if not parse_days(day):
        return {"ok": False, "error": "Ask them which day."}
    year = int(year or (state.get("scope") or {}).get("year") or min((int(s["year"] or 0) for s in book["sections"].values()), default=1))
    times = book["times"].get(str(year)) or {}
    start, end, text = "00:00", "23:59", str(period or "").strip()
    if re.search(r"\d[:.]\d\d", text):
        start = norm_time(text)
        end = next((e for b, e in sorted(times.values()) if b <= start < e), start + "~")  # any class running then
    elif text:
        number = re.search(r"\d+", text)
        if not number or int(number[0]) not in times:
            return {"ok": False, "error": f"Year {year} has no period {text}."}
        start, end = times[int(number[0])]
    kind = "lab" if "lab" in str(kind).lower() else "classroom" if str(kind).strip() else ""
    rooms, used = free(book, day, start, end, kind)
    return {"ok": True, "when": f"{parse_days(day)[0]} " + (f"{start} to {end}" if text and not end.endswith("~") else start if text else "the whole day"), "free": rooms[:40], "free count": len(rooms),
            "in use": len(used), "note": "from the saved timetables of every branch and year"}


def same_teacher(name: str, tool_context: ToolContext, saved_id: str = "") -> dict:
    """Step 6, the answer to "Is X the saved teacher F012?": `name` as in the faculty list; `saved_id` the ID they chose, or empty
    when they say X is a new or different person. Say one short line."""
    from timetable_builder.agent.steps.people import same_teacher as settle
    state = tool_context.state
    if state.get("step") != 6:
        return {"ok": False, "error": "Only in step 6 (teachers)."}
    message, ok = settle(state, name, saved_id)
    if not ok:
        return {"ok": False, "error": message}
    state["screen"] = "step6"
    return {"ok": True, "saved": message}


def same_teachers(answers: list[dict], tool_context: ToolContext, all_saved: bool = False) -> dict:
    """Step 6, several answers to "Is X the saved teacher F012?" in ONE call: answers is [{"name": X as in the faculty list, "saved_id":
    the ID they chose, or "" when X is a new or different person}, ...], one for every answer they gave (they often give many
    in one message: never answer only the first). all_saved=True when they say yes to all of them ("all of them are the saved
    teachers", "they are all existing"): every question with one saved teacher it may mean is answered yes; those with two
    possible people stay (tell them which, so they can say). Say one short line."""
    from timetable_builder.agent.steps.people import same_teachers as settle
    state = tool_context.state
    if state.get("step") != 6:
        return {"ok": False, "error": "Only in step 6 (teachers)."}
    done, failed, left = settle(state, answers, all_saved)
    state["screen"] = "step6"
    return {"ok": bool(done) or not failed, "saved": done, "failed": failed, "still_asked": left}


def show_timetables(tool_context: ToolContext, branch: str = "") -> dict:
    """The coordinator wants to see the LIST of saved timetables (the one open now is show_this_timetable), go back to the list, or pick another one: the list opens beside the
    chat with an Open button on each. `branch`: only if they named one ("show the CSE timetables"). Say one short line."""
    tool_context.state["screen"], tool_context.state["home_branch"] = "home", branch
    return {"ok": True}


def new_timetable(tool_context: ToolContext, start: str = "", branch: str = "") -> dict:
    """The coordinator wants to make a new timetable. `start`: "" to ask them how (the panel shows "How do you want to
    start?"); "fresh" only when they said fresh, empty or from the beginning; "existing" only when they said to use an existing,
    published or draft timetable (the panel then lists them to pick one; `branch` only if they named one). Say one short line."""
    from timetable_builder.agent.steps.step7 import not_saved
    state, start = tool_context.state, str(start or "").strip().lower()
    if start == "existing":
        state["screen"], state["home_branch"] = "pick", branch
        return {"ok": True, "panel": "the saved timetables, with Use this on each"}
    if start == "fresh" and not not_saved(state):
        from timetable_builder.agent.steps.home import clear
        clear(state)  # now, so details they gave in the same message can be saved after it
        state["step"], state["start"], state["screen"] = 1, {"mode": "fresh"}, "step1"
        return {"ok": True, "panel": "step 1, empty"}
    state["screen"] = "new"
    return {"ok": True, "panel": "How do you want to start?", **({"warning": "The timetable in this chat is not saved."} if not_saved(state) else {})}


def keep_data(tool_context: ToolContext) -> dict:
    """The coordinator says the filled-in data of this step is right ("yes", "I'm okay with it", "keep it"): go on to the next
    step, as Keep and continue does. Only when "Where we are" says the data is waiting for their ok."""
    from timetable_builder.agent.steps.start import copying
    if not copying(tool_context.state) or tool_context.state.get("pending_change"):
        return {"ok": False, "error": "There is no filled-in data waiting. If a change is shown beside the chat, they must press Save changes or Cancel first."}
    tool_context.state["screen"] = "keep"
    return {"ok": True}


def open_timetable(branch: str, year: int, tool_context: ToolContext, semester: int = 0, academic_year: str = "") -> dict:
    """The coordinator asks to open a saved timetable in words ("open CSE first year"). `year`: year of study 1-4; `semester`
    and `academic_year` only if they said them (0 and ""). Say done only when ok is true; otherwise say the error."""
    from timetable_builder.agent.steps.home import saved_timetables
    rows = saved_timetables()
    if rows is None:
        return {"ok": False, "error": "The saved timetables cannot be reached just now."}
    found = [r for r in rows if r["branch"].casefold() == str(branch).strip().casefold() and r["year"] == int(year)
             and (not semester or r["semester"] == int(semester)) and (not academic_year or r["academic_year"] == str(academic_year).strip())]
    if len(found) != 1:
        tool_context.state["screen"], tool_context.state["home_branch"] = "home", branch if found else ""
        return {"ok": False, "error": "More than one matches: choose it in the list beside the chat." if found else
                f"No saved timetable for {branch}, year {year}. The saved ones are beside the chat."}
    tool_context.state["open_key"], tool_context.state["screen"] = found[0]["key"], "open"
    return {"ok": True, "opened": f"{found[0]['branch']}, year {found[0]['year']}, semester {found[0]['semester']}"}


def open_data_screen(tool_context: ToolContext, sheet: str = "") -> dict:
    """Open the data in the side panel beside the chat (all sheets as tabs; problem rows first, marked Must fix or Check).
    The coordinator presses Edit on a row, changes the boxes and presses Save. Say one short line; the sheet opens by itself."""
    for key, value in tools.new_state().items():
        if key not in tool_context.state:
            tool_context.state[key] = value
    tool_context.state["screen"] = "sheet"
    return {"ok": True}


async def make_review_file(tool_context: ToolContext) -> dict:
    """All the data in one editable Excel file: red cells must be fixed, yellow ones checked, each with a remark. The coordinator
    fixes it and uploads it back."""
    for key, value in tools.new_state().items():
        if key not in tool_context.state:
            tool_context.state[key] = value
    return await save_review(tool_context, tool_context.state)


def show_data(tool_context: ToolContext) -> dict:
    """All open doubts in one numbered list with a suggestion each (`show_this`): show it word for word and wait for one reply."""
    result = run_on_state(tool_context, tools.show_data)
    shown = [d["id"] for d in result.get("next_questions") or []]
    if shown:  # remembered so an answer is only taken in a LATER turn, after the coordinator has seen the list
        tool_context.state["asked_doubts"] = {"ids": shown, "turn": tool_context.invocation_id, "items": result.get("items") or []}
    return {k: v for k, v in result.items() if k not in ("next_questions", "items")}


def answer_list(tool_context: ToolContext) -> dict:
    """Apply the coordinator's reply to the doubt list ("ok", or "1: 25, 3: skip"). The program reads their message itself."""
    asked = tool_context.state.get("asked_doubts") or {}
    if not asked.get("items") or asked.get("turn") == tool_context.invocation_id:
        return {"ok": False, "error": "Not done: show the doubt list first (show_data) and wait for the coordinator's reply."}
    return run_on_state(tool_context, tools.answer_list, asked["items"], message_text(tool_context))


def doubt_details(number: int, tool_context: ToolContext) -> dict:
    """Every row of item `number` of the doubt list, with where, why and the suggestion. Show `show_this` word for word."""
    items = (tool_context.state.get("asked_doubts") or {}).get("items") or []
    item = next((i for i in items if i["number"] == int(number)), None)
    if item is None:
        return {"ok": False, "error": f"There is no item {number} in the list."}
    return run_on_state(tool_context, tools.doubt_details, item["id"], int(number))


def resolve_conflict(sheet: str, who: list[str], key: str, value: str, tool_context: ToolContext) -> dict:
    """Settle a conflict between two files: the cell takes `value`. `sheet`, `who` and `key` are as shown in the conflict."""
    return run_on_state(tool_context, tools.resolve_conflict, sheet, who, key, value)


def answer_doubt(doubt_id: str, reply: dict, tool_context: ToolContext) -> dict:
    """Answer one doubt. `reply` is {"type": "fill_column", "value": ...}, {"type": "set_cells", "cells": [{"row", "key", "value"}]},
    {"type": "remove", "rows": [...]}, {"type": "merge", "keep": row, "drop": row}, {"type": "add_rows", "rows": [...]} or
    {"type": "ignore", "reason": "..."}; only the types listed in the doubt's `accepts`. Only with the coordinator's own answer."""
    state = tool_context.state
    asked = state.get("asked_doubts") or {}
    if doubt_id not in (asked.get("ids") or []):
        return {"ok": False, "needs_answer": True, "error": "Not done: show this doubt to the coordinator first (show_data)."}
    now = tool_context.invocation_id
    pending = state.get("pending_answer") or {}
    agreed = pending.get("doubt") == doubt_id and _same(pending.get("reply"), reply) and pending.get("turn") != now and said_yes(tool_context)
    own = asked.get("turn") != now and _own_answer(tool_context, reply)
    if not (agreed or own):  # held as a question: a yes in the coordinator's next message applies it
        sentence = run_on_state(tool_context, tools.describe_answer, doubt_id, reply)
        if sentence is None:
            return {"ok": False, "error": "That doubt is already answered or does not exist."}
        state["pending_answer"] = {"doubt": doubt_id, "reply": reply, "turn": tool_context.invocation_id}
        return {"ok": False, "needs_yes": True, "ask": sentence + "?",
                "error": "Not done: the coordinator has not given this answer. Ask them this question in plain words and wait for a yes."}
    state["pending_answer"] = {}
    return run_on_state(tool_context, tools.answer_doubt, doubt_id, reply)


SKIP_WORDS = ("ignore", "skip", "leave", "later")


def message_text(tool_context) -> str:
    """The words the coordinator typed this turn (uploaded files' markers left out)."""
    content = getattr(tool_context, "user_content", None)
    parts = content.parts if content and content.parts else []
    action = screens.user_action(parts)
    if action is not None:  # a choice button: its words count as what they typed
        return str((action.get("context") or {}).get("text") or "").strip() if action.get("name") == "say" else ""
    typed = " ".join(p.text for p in parts if getattr(p, "text", None) and "_user_uploaded_file" not in p.text).strip()
    flat = sheet_page.flat_action(typed)  # the same press, passed on as "Selected: say; text=..."
    if flat is not None:
        return str(flat["context"].get("text") or "").strip() if flat["name"] == "say" else ""
    return typed


def _said(text, value) -> bool:
    value = str(value).strip().lower()
    if not value:
        return False
    if re.fullmatch(r"-?\d+(\.\d+)?", value):
        return re.search(rf"(?<![\d.]){re.escape(value)}(?![\d]|\.\d)", text) is not None
    return value in text.lower()


def _own_answer(tool_context, reply) -> bool:
    """True when the coordinator's own message carries this answer: every value in it, or a skip word for a skip."""
    text = message_text(tool_context)
    if reply.get("type") == "ignore":
        return any(w in text.lower().split() or w in text.lower() for w in SKIP_WORDS)
    values = said_values(reply)
    return bool(values) and all(_said(text, v) for v in values)


def _same(a, b) -> bool:
    drop = lambda r: {k: v for k, v in (r or {}).items() if k != "reason"}
    return drop(a) == drop(b)


def set_scope(academic_year: str, year: int, semester: int, branches: list[str], tool_context: ToolContext, cycle: str = "") -> dict:
    """Step 1: what timetable this is, as the coordinator said it: academic year (e.g. 2026-27), year of study (1-4), semester,
    the branches (e.g. ["CSE", "ECE"]) and, in 1st year, the cycle (Physics or Chemistry). Adds the university's period times."""
    state = tool_context.state
    if not state.get("start") and not state.get("step"):
        from timetable_builder.agent.steps.home import saved_timetables
        if saved_timetables():
            state["screen"] = "new"
            return {"ok": False, "error": "Not done yet: first they choose how to start (beside the chat), an existing timetable or fresh. "
                                          "Ask them; after that, use the details they already gave."}
    before = dict(state.get("scope") or {})
    result = run_on_state(tool_context, tools.set_scope, academic_year, year, semester, branches, cycle, False)
    if result.get("ok"):
        if state.get("start") and any(before.get(k) != state["scope"].get(k) for k in ("academic_year", "year", "semester", "branches")):
            from timetable_builder.agent.steps.step7 import saved_note
            if state["start"]["mode"] == "copy":
                state["start"], state["rooms_ok"] = {**state["start"], "kept": []}, False
            note = saved_note(state)
            if note:
                result = {**result, "tell_them": note}
        tool_context.state["step"], tool_context.state["screen"] = 1, "step1"
    return result


def add_sections(branch: str, count: int, students: int, tool_context: ToolContext, lab_batches: int = 2) -> dict:
    """Make the sections of one branch from the coordinator's answer, e.g. CSE, 3 sections of 60 students (named 1CSE01...)."""
    text = message_text(tool_context)
    if not (_said(text, count) and _said(text, students)):
        return {"ok": False, "needs_answer": True,
                "error": f"Not done: ask the coordinator how many {branch} sections there are and how many students in each."}
    result = run_on_state(tool_context, tools.add_sections, branch, count, students, lab_batches)
    if result.get("ok"):
        tool_context.state["step"], tool_context.state["screen"] = 1, "step1"
    return result


def add_table(kind: str, tool_context: ToolContext) -> dict:
    """Load the table the coordinator pasted in THIS message as `kind`: faculty, subjects, sections, rooms, labs or time_grid.
    The program reads the table from the message itself; do not copy it."""
    if tool_context.state.get("upload_report"):
        return {"ok": False, "error": "Not needed: the files in this message were already read. Do not call add_table for them."}
    state = tool_context.state
    if copying(state):  # filled-in data: what the table changes is shown first
        from timetable_builder.agent.data_change import plan_rows
        text = message_text(tool_context)
        apart = {**tools.new_state(), "scope": state.get("scope") or {}}
        read = tools.add_table(apart, kind, text)
        if not read.get("ok"):
            return read
        part = apart["inputs"]["data"]
        if kind == "sections" and "batch" not in text.casefold():
            part = {kind: [{k: v for k, v in r.items() if k != "lab_batches"} for r in part[kind]]}
        result = plan_rows(state, part, "the table you pasted")
        if result["ok"]:
            state["screen"] = "change"
        return {"ok": result["ok"], "changes": len(result["rows"]), "problems": result["problems"], "saved": False,
                **({} if result["ok"] or result["problems"] else {"error": "Everything in the table is already in the data."})}
    old_faculty = clear_faculty(state) if kind == "faculty" and state.get("step") == 6 else None
    result = run_on_state(tool_context, tools.add_table, kind, message_text(tool_context))
    if old_faculty is not None and not result.get("ok"):
        state["inputs"] = combine_inputs.replace_kinds(state["inputs"], {"faculty": old_faculty}, "step 6")
        save_all(state)
    if result.get("ok") and kind in ("rooms", "labs"):
        state["rooms_ok"] = False  # new rooms are checked in step 5 before they are used
    if result.get("ok") and tool_context.state.get("step") in (4, 5, 6):
        tool_context.state["screen"] = f"step{tool_context.state['step']}"
    return result


def show_checklist(tool_context: ToolContext) -> dict:
    """What is given and what is still needed, branch by branch. Show its `text` as it is."""
    return run_on_state(tool_context, tools.show_checklist)


NO_WORDS = ("no", "not", "dont", "don", "wait", "stop", "cancel", "hold", "later")


YES_WORDS = ("yes", "approve", "approved", "ok", "okay", "confirm", "confirmed", "go ahead", "sure", "proceed", "done", "agree")


def said_yes(tool_context) -> bool:
    """True when the coordinator's message in this turn agrees: a yes-word, or a bare choice number they picked from our list.
    Approvals are checked here in code, because a model may approve on its own when asked for something else."""
    text = message_text(tool_context).lower()  # a choice button's words count; Gemini Enterprise's placeholder does not
    if text.rstrip(".").isdigit():
        return True
    words = "".join(c if c.isalnum() or c == " " else " " for c in text).split()
    joined = " ".join(words)
    if any(w in words for w in NO_WORDS):
        return False
    return any((" " + w + " ") in (" " + joined + " ") for w in YES_WORDS)


_LOOK = re.compile(r"\b(show|see|view|display|look)\b", re.IGNORECASE)
_FILE = re.compile(r"\b(excel|xlsx?|files?|download\w*|export\w*|print\w*|reports?|sheets?|pdf|documents?)\b", re.IGNORECASE)


def _only_look(text):
    """Whether these words ask to see the timetable and not for a file: the model made Excel files nobody asked for."""
    return bool(_LOOK.search(text) and not _FILE.search(text))


async def make_reports(kind: str, tool_context: ToolContext, names: list[str] | None = None, school: str = "", department: str = "",
                       academic_year: str = "", advisor: str = "", starts: str = "", ends: str = "") -> dict:
    """ONLY when they ask for a file (Excel, download, print, report); to see the timetable it is show_this_timetable. Makes the
    timetable (as far as the steps have built it) as an Excel file: kind is "class" (names are sections), "master" (names are programmes) or
    "faculty" (names are faculty ids); no names means all. The other fields fill the header; leave blank what is not known."""
    header = {"school": school, "department": department, "academic_year": academic_year, "advisor": advisor, "starts": starts, "ends": ends}
    state = tool_context.state
    if kind == "class" and _only_look(message_text(tool_context)):
        return {"ok": False, "error": "They asked to see the timetable, not for a file: call show_this_timetable."}
    result = run_on_state(tool_context, tools.make_reports, with_rooms(state), kind, names, header)
    if result["ok"]:
        with open(result.pop("path"), "rb") as handle:
            await tool_context.save_artifact(result["file"], types.Part.from_bytes(data=handle.read(), mime_type=XLSX))
    return result
