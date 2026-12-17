"""Step 5 of the six-step flow: the rooms, and each section's own classroom shown in its week."""
import pytest

pytest.importorskip("google.adk")

from google.genai import types  # noqa: E402

from timetable_builder.agent import callbacks  # noqa: E402
from timetable_builder.agent import state as agent_state  # noqa: E402
from timetable_builder.agent import tools as agent_tools  # noqa: E402
from timetable_builder.engine.data import combine_inputs  # noqa: E402
from timetable_builder.ui import screens  # noqa: E402

from support.agent import Context, a2ui_messages, run, sheet_parts_of  # noqa: E402
from support.data import full_data  # noqa: E402
from support.fixture_files import write_converted_file  # noqa: E402
from support.flow import comps_of, ids_ok, model_of, paths, resolve, tab_list, turn  # noqa: E402
from support.flow import ready  # noqa: E402


def rooms(*rows):
    values = {}
    for i, (room, seats, kind) in enumerate(rows, start=1):
        values[f"r{i}"], values[f"s{i}"], values[f"t{i}"] = room, seats, kind
    return values


def form_values(answer):
    """What the rooms form's Save and next button would send, as the boxes stand."""
    messages = a2ui_messages(answer)
    model = model_of(messages)
    button = next(c for c in comps_of(messages) if c["component"] == "Button" and c["action"]["event"]["name"] == "step5_rooms")
    return {k: resolve(model, v["path"]) if isinstance(v, dict) else v for k, v in button["action"]["event"]["context"].items()}


def form_rows(answer):
    v = form_values(answer)
    return [(v[f"d{i}"], v[f"l{i}"], v[f"r{i}"], v[f"s{i}"]) for i in range(1, int(v["count"]) + 1) if v[f"r{i}"]]


def approve(context, answer, **changes):
    return turn(context, "step5_rooms", {**form_values(answer), **changes})


def texts(answer):
    return [c.get("text", "") for c in comps_of(a2ui_messages(answer)) if c["component"] == "Text"]


def first_week(answer):
    tabs = tab_list(comps_of(a2ui_messages(answer)))
    return next(c for c in comps_of(a2ui_messages(answer)) if c["id"] == tabs[0]["child"])


def test_with_no_rooms_yet_step_5_asks_for_them(screen_on):
    context = ready()
    answer = turn(context, "step5_start", {})
    messages = a2ui_messages(answer)
    ids_ok(messages)
    assert context.state["step"] == 5 and "Step 5" in answer.parts[0].text
    assert any("at least 60 seats" in t for t in texts(answer)) and any("upload" in t.lower() for t in texts(answer))
    assert len([c for c in comps_of(messages) if c["component"] == "MaterialInput"]) == 4 * screens.ROOM_ROWS
    for c in comps_of(messages):
        for path in paths(c.get("value")) + paths(c.get("action")):
            resolve(model_of(messages), path)


def test_each_section_gets_its_own_classroom_and_a_missing_room_is_said(screen_on):
    context = ready(count="3")
    answer = turn(context, "step5_rooms", rooms(("A101", "60", "classroom"), ("A102", "70", "classroom"), ("A103", "40", "classroom"),
                                                ("L1", "30", "lab")))
    homes = context.state["homes"]
    assert set(homes) == {"1CSE01", "1CSE02"} and set(homes.values()) == {"A101", "A102"}  # A103 is too small
    lines = texts(answer)
    assert any("1CSE03" in t and "1 more classroom with at least 60 seats" in t for t in lines)
    assert any("3 classrooms, 1 lab" in t and "L1" in t for t in lines)
    table = next(c for c in comps_of(a2ui_messages(answer)) if c["component"] == "DataTable" and c["columns"][0]["header"] == "Section")
    assert [r["room"] for r in table["rows"]] == [homes["1CSE01"], homes["1CSE02"], "⚠️ none"]
    week = first_week(answer)
    assert week["rows"][0]["P1_sub"] == homes["1CSE01"] and week["rows"][0]["b3"] == ""  # the break column stays empty
    buttons = [c["action"]["event"]["name"] for c in comps_of(a2ui_messages(answer)) if c["component"] == "Button"]
    assert buttons == ["step5_change", "step6_start"]  # Change rooms, Next: teachers


def test_when_every_section_fits_it_says_so(screen_on):
    context = ready(count="2")
    answer = turn(context, "step5_rooms", rooms(("B1", "60", "classroom"), ("B2", "65", "classroom")))
    assert "Every section has its own classroom" in answer.parts[0].text and len(context.state["homes"]) == 2


@pytest.mark.parametrize("rows, words", [
    ((("", "60", "classroom"),), "give the room"),
    ((("B1", "0", "classroom"),), "seats must be a number"),
    ((("B1", "abc", "classroom"),), "seats must be a number"),
    ((("B1", "60", "classroom"), ("b1", "60", "classroom")), "given twice"),
    ((), "at least one room"),
])
def test_wrong_rooms_are_asked_again_and_nothing_is_saved(screen_on, rows, words):
    context = ready(count="1")
    answer = turn(context, "step5_rooms", rooms(*rows))
    assert words in answer.parts[0].text and not agent_state.data_of(context.state).get("rooms")
    if rows:
        assert model_of(a2ui_messages(answer))["step5"]["r1"] == rows[0][0]


def test_a_room_typed_again_replaces_the_one_with_the_same_name(screen_on):
    context = ready(count="1")
    turn(context, "step5_rooms", rooms(("B1", "30", "classroom")))
    assert not context.state["homes"]
    turn(context, "step5_rooms", rooms(("b1", "60", "classroom")))
    room_rows = agent_state.data_of(context.state)["rooms"]
    assert [(r["room"], r["seats"]) for r in room_rows] == [("b1", 60)] and context.state["homes"] == {"1CSE01": "b1"}


def test_a_file_uploaded_in_step_5_adds_rooms_but_never_changes_the_sections_or_times(tmp_path, screen_on):
    context = ready(count="3")
    turn(context, "step5_start", {})
    other = full_data()
    other["sections"].append({**other["sections"][0], "section": "1CSE09"})
    other["time_grid"] = [{**r, "start": "07:00", "end": "07:50", "period": "P9"} for r in other["time_grid"][:1]]
    book = open(write_converted_file(str(tmp_path / "rooms.xlsx"), other), "rb").read()
    context.user_content = types.Content(role="user", parts=[types.Part(text="rooms")] + sheet_parts_of(book, "rooms.xlsx"))
    form = run(callbacks.read_uploads(context))
    assert "homes" not in context.state and "Save and next" in [c.get("text") for c in comps_of(a2ui_messages(form))]
    answer = approve(context, form)  # the rooms are used only once the coordinator has checked them
    data = agent_state.data_of(context.state)
    assert [r["section"] for r in data["sections"]] == ["1CSE01", "1CSE02", "1CSE03"]
    assert [(r["start"], r["source"]["file"]) for r in data["time_grid"]][:1] == [("08:30", "step 2")]
    assert len(data["time_grid"]) == 7 and not any(r["start"] == "07:00" for r in data["time_grid"])
    assert set(context.state["homes"].values()) == {"A101", "A102"} and "I read" in form.parts[0].text
    assert data["faculty"]  # kept for step 6 (teachers)


def test_a_rooms_table_pasted_in_the_chat_opens_the_rooms_result(screen_on):
    context = ready(count="1")
    turn(context, "step5_start", {})
    context.user_content = types.Content(role="user", parts=[types.Part(
        text="Here are the rooms:\nRoom, Type, Department, Seats\nC1, class, CSE, 60")])
    assert agent_tools.add_table("rooms", context)["ok"]
    drawn = callbacks.draw_screen(context)
    assert "homes" not in context.state and form_rows(drawn) == [("CSE", "Classroom", "C1", "60")]
    approve(context, drawn)
    assert context.state["homes"] == {"1CSE01": "C1"}


def test_step_5_needs_the_earlier_steps(screen_on):
    assert "Step 1 comes first" in turn(Context(says="hi"), "step5_start", {}).parts[0].text
    context = ready(count="1")
    turn(context, "step5_rooms", rooms(("B1", "60", "classroom")))
    assert context.state["step"] == 5 and context.state["homes"] == {"1CSE01": "B1"}


def test_the_class_timetable_excel_has_the_rooms_and_follows_a_later_move(screen_on):
    import io

    import openpyxl
    from support.flow import subjects
    context = ready(count="1")
    turn(context, "step4_subjects", subjects(("Maths", "3", "theory")))
    turn(context, "step5_rooms", rooms(("A101", "60", "classroom")))
    first = next(c for c in context.state["flow_timetable"]["1CSE01"]["classes"])
    target = "Tue" if first["day"] != "Tue" else "Wed"
    assert agent_tools.put_class("1CSE01", "Maths", target, "P7", context)["ok"]
    result = run(agent_tools.make_reports("class", context))
    assert result["ok"], result
    sheet = openpyxl.load_workbook(io.BytesIO(context.saved[result["file"]])).active
    values = [str(c.value) for row in sheet.iter_rows() for c in row if c.value]
    assert result["ok"] and any("A101" in v for v in values)
    assert sum(1 for c in context.state["flow_timetable"]["1CSE01"]["classes"] if c["day"] == target and c["periods"] == [7]) == 1


def test_change_rooms_shows_every_room_in_the_boxes_in_tabs_of_20(screen_on):
    context = ready(count="1")
    turn(context, "step5_rooms", rooms(("B1", "60", "classroom"), ("L9", "30", "lab")))
    assert form_rows(turn(context, "step5_change", {})) == [("", "Lab", "L9", "30"), ("", "Classroom", "B1", "60")]
    many = [{"room": f"R{n}", "type": "class", "seats": 60} for n in range(20)]
    context.state["inputs"] = combine_inputs.replace_kinds(context.state["inputs"], {"rooms": many}, "file")
    agent_state.save_all(context.state)
    answer = turn(context, "step5_change", {})
    model = model_of(a2ui_messages(answer))["step5"]
    assert (model["r1"], model["r20"], model["s20"], model["r21"]) == ("R0", "R19", "60", "")  # every room, then new rows
    tabs = [c["label"] for c in comps_of(a2ui_messages(answer)) if c["component"] == "MaterialTab"]
    assert tabs[:2] == ["Rows 1–20", "New rows"]


SUBJECTS = [{"programme": "CSE", "cycle": "P-cycle", "semester": 1, "name": "Problem solving using C lab", "type": "lab", "subject_code": "C1L"},
            {"programme": "CSE", "cycle": "P-cycle", "semester": 1, "name": "Mathematics lab", "type": "lab", "subject_code": "M1L"},
            {"programme": "ECE", "cycle": "E CYCLE", "semester": 1, "name": "Mathematics lab", "type": "lab", "subject_code": "M2L"},
            {"programme": "ECE", "cycle": "E CYCLE", "semester": 1, "name": "Basics of Electronic engineering lab", "type": "lab"}]
LABS = [{"lab_name": "PSCL LAB", "short_name": "PSCL", "cycle": "Physics", "rooms": ["A922", "A905"]},
        {"lab_name": "MATHEMATICS LAB", "short_name": "MATHEMATICS", "cycle": "Physics", "rooms": ["A1007"]},
        {"lab_name": "MATHEMATICS LAB", "short_name": "MATHEMATICS", "programme": "ECE", "cycle": "Electronics", "rooms": ["A1210"]},
        {"lab_name": "BECL LAB", "short_name": "BECL", "programme": "ECE", "cycle": "Electronics", "rooms": ["A201"]},
        {"lab_name": "MATHEMATICS LAB", "short_name": "MATHEMATICS", "programme": "EEE", "cycle": "Electronics", "rooms": ["A300"]}]
SCOPE = {"year": 1, "semester": 1, "branches": ["CSE", "ECE"], "cycle": ""}


def test_room_rows_name_each_department_lab_and_room_never_by_the_cycle():
    from timetable_builder.agent.steps.step5 import lab_room_table, room_plan
    rooms = [{"room": n, "type": "lab", "seats": 30 if n == "A922" else None} for n in ("A922", "A905", "A1007", "A1210", "A201", "A300", "B100")]
    data = {"subjects": SUBJECTS, "labs": LABS, "rooms": rooms + [{"room": "A901", "type": "class", "department": "CSE", "seats": 60}]}
    rows = [(r["department"], r["lab"], r["room"], r["seats"]) for r in room_plan(data, SCOPE)]
    assert rows == [("CSE", "Problem solving using C lab", "A922", 30), ("CSE", "Problem solving using C lab", "A905", None),
                    ("CSE", "Mathematics lab", "A1007", None), ("ECE", "Mathematics lab", "A1007", None),  # no department: for all
                    ("ECE", "Mathematics lab", "A1210", None),
                    ("ECE", "Basics of Electronic engineering lab", "", None),  # no room named: an empty row to fill in
                    ("ECE", "BECL LAB", "A201", None), ("", "Lab", "B100", None), ("CSE", "Classroom", "A901", 60)]  # A300 is EEE's
    table = {(r["department"], r["lab"]): r for r in lab_room_table(data, SCOPE)["rows"]}
    assert table[("CSE", "Problem solving using C lab")]["count"] == "2" and table[("CSE", "Problem solving using C lab")]["seats"] == "30 (some not known)"
    assert "no room named" in table[("ECE", "Basics of Electronic engineering lab")]["rooms"]
    assert ("ECE", "BECL LAB (matches no subject here)") in table and table[("All", "Classrooms")]["rooms"] == "A901"


def test_cycles_written_differently_are_tidied_but_never_filter_labs():
    from timetable_builder.agent.steps.step5 import room_plan
    from timetable_builder.engine.reading.reading_helpers import cycle_name
    assert [cycle_name(c) for c in ("P-cycle", "P CYCLE", "physics cycle", "Physics", "E CYCLE", "e-cycle", "", None)] == \
        ["Physics", "Physics", "Physics", "Physics", "Electronics", "Electronics", "", ""]
    data = {"subjects": SUBJECTS[:1], "labs": [{**LABS[0], "programme": "CSE", "cycle": "Electronics"}], "rooms": []}
    assert [r["room"] for r in room_plan(data, SCOPE)] == ["A922", "A905"]  # a P-cycle subject still gets an E-cycle lab's rooms


class FakeUnderstand:
    """The AI: answers with the JSON given, and keeps each question asked."""
    def __init__(self, reply):
        self.reply, self.asked = reply, []

    def __call__(self, prompt):
        self.asked.append(prompt)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply.pop(0) if isinstance(self.reply, list) else self.reply


def _alias_state(monkeypatch, reply):
    from timetable_builder.agent import models
    from timetable_builder.agent.steps import step5
    ai = FakeUnderstand(reply)
    monkeypatch.setattr(models, "understand", ai)
    data = {"subjects": SUBJECTS, "labs": LABS, "rooms": [{"room": "A201", "type": "lab"}]}
    monkeypatch.setattr(step5, "data_of", lambda state: data)
    return {"scope": SCOPE}, ai, data


def test_the_ai_matches_only_the_lab_names_the_program_misses(monkeypatch):
    from timetable_builder.agent.steps.step5 import lab_aliases, room_plan
    state, ai, data = _alias_state(monkeypatch, '{"matches": [{"n": 1, "subject": "basics of electronic engineering lab"}]}')
    aliases, found = lab_aliases(state)
    assert len(ai.asked) == 1 and "BECL" in ai.asked[0] and "PSCL" not in ai.asked[0].split("SUBJECTS")[0]  # PSCL the program matched
    assert found == ["BECL LAB → Basics of Electronic engineering lab"]
    rows = [(r["department"], r["lab"], r["room"]) for r in room_plan(data, SCOPE, aliases)]
    assert ("ECE", "Basics of Electronic engineering lab", "A201") in rows and not any(r[1] == "BECL LAB" for r in rows)
    assert lab_aliases(state) == (aliases, []) and len(ai.asked) == 1  # kept: not asked again


def test_an_ai_answer_that_is_not_a_subject_of_that_department_is_not_used(monkeypatch):
    from timetable_builder.agent.steps.step5 import lab_aliases, room_plan
    state, ai, data = _alias_state(monkeypatch, '{"matches": [{"n": 1, "subject": "Problem solving using C lab"}]}')  # a CSE lab
    aliases, found = lab_aliases(state)
    assert found == [] and set(aliases.values()) == {""}
    assert any(r["lab"] == "BECL LAB" for r in room_plan(data, SCOPE, aliases))  # left as its own row to fix by hand


def test_without_the_ai_the_names_stay_unmatched_and_are_asked_next_time(monkeypatch):
    from timetable_builder.agent.steps.step5 import lab_aliases
    state, ai, data = _alias_state(monkeypatch, RuntimeError("no AI"))
    assert lab_aliases(state) == ({}, []) and "lab_aliases" not in state
    ai.reply = '{"matches": [{"n": 1, "subject": "Basics of Electronic engineering lab"}]}'
    assert lab_aliases(state)[1] == ["BECL LAB → Basics of Electronic engineering lab"]


def test_new_rooms_are_checked_first_and_saving_writes_rooms_and_each_departments_labs(screen_on):
    context = ready(count="1")
    data = agent_state.data_of(context.state)
    rooms = [{"room": "A922", "type": "lab"}, {"room": "A905", "type": "lab"}, {"room": "A1007", "type": "lab"},
             {"room": "A300", "type": "lab"}, {"room": "A901", "type": "class", "department": "CSE", "seats": 60}]
    subjects = [r for r in data.get("subjects") or [] if r.get("type") != "lab"] + SUBJECTS[:2]
    context.state["inputs"] = combine_inputs.replace_kinds(context.state["inputs"], {"rooms": rooms, "labs": LABS, "subjects": subjects}, "file")
    agent_state.save_all(context.state)
    turn(context, "step4_start", {})
    form = turn(context, "step5_start", {})
    assert "homes" not in context.state  # nothing is used before Save and next
    assert form_rows(form) == [("CSE", "Problem solving using C lab", "A922", ""), ("CSE", "Problem solving using C lab", "A905", ""),
                               ("CSE", "Mathematics lab", "A1007", ""), ("CSE", "Classroom", "A901", "60")]
    v = form_values(form)
    v.update({"s1": "30", "s3": "30", "x2": True, "d5": "CSE", "l5": "Problem solving using C lab", "r5": "B100", "s5": "30"})
    more = turn(context, "step5_add", v)  # more rows keep what was typed
    assert form_rows(more)[-1] == ("CSE", "Problem solving using C lab", "B100", "30")
    answer = turn(context, "step5_rooms", form_values(more))
    assert "Rooms saved: 3 added or changed, 1 removed" in answer.parts[0].text and context.state["homes"] == {"1CSE01": "A901"}
    data = agent_state.data_of(context.state)
    saved = {r["room"]: r for r in data["rooms"]}
    assert "A905" not in saved and saved["A922"]["seats"] == 30 and saved["B100"]["type"] == "lab" and "A300" in saved
    labs = {(l.get("programme"), l["lab_name"]): l["rooms"] for l in data["labs"]}
    assert labs[("CSE", "Problem solving using C lab")] == ["A922", "B100"] and labs[("CSE", "Mathematics lab")] == ["A1007"]
    assert labs[("EEE", "MATHEMATICS LAB")] == ["A300"]  # another branch's lab rows are kept
    again = turn(context, "step5_start", {})  # once approved, step 5 opens on the result
    table = next(c for c in comps_of(a2ui_messages(again)) if c["component"] == "DataTable" and c["columns"][0]["header"] == "Department")
    assert {(r["department"], r["lab"], r["count"]) for r in table["rows"]} >= {("CSE", "Problem solving using C lab", "2")}
    lab = {"subjectId": "Problem solving using C lab", "type": "lab", "day": "Mon", "start": "08:30", "end": "10:30", "periods": [1, 2], "rooms": []}
    context.state["flow_timetable"] = {"1CSE01": {"classes": [lab], "teaching": []}}
    import json
    panel = json.dumps(a2ui_messages(turn(context, "step5_start", {})), ensure_ascii=False)
    assert '"P1": "Problem solving using C lab", "P1_sub": "B1 A922, B2 B100"' in panel  # 60 students, 30 seats: two batches, a room each
    assert "Every lab batch has its own lab room" in panel


def short_labs(slot2=("Mon", [1, 2], "08:30", "10:30")):
    """Two sections with the C lab on Monday P1-P2 and only two lab rooms (30 seats, 60 students: two batches each): the second is short."""
    context = ready(count="2")
    rooms = [{"room": "A922", "type": "lab", "seats": 30}, {"room": "A905", "type": "lab", "seats": 30},
             {"room": "A901", "type": "class", "department": "CSE", "seats": 60}, {"room": "A902", "type": "class", "department": "CSE", "seats": 60}]
    labs = [{"lab_name": "Problem solving using C lab", "programme": "CSE", "rooms": ["A922", "A905"]}]
    context.state["inputs"] = combine_inputs.replace_kinds(context.state["inputs"], {"rooms": rooms, "labs": labs, "subjects": SUBJECTS[:1]}, "file")
    agent_state.save_all(context.state)
    turn(context, "step4_start", {})
    form = turn(context, "step5_start", {})
    turn(context, "step5_rooms", form_values(form))
    lab = lambda day, periods, start, end: {"subjectId": "Problem solving using C lab", "type": "lab", "day": day, "start": start, "end": end,  # noqa: E731
                                            "periods": periods, "rooms": []}
    context.state["flow_timetable"] = {"1CSE01": {"classes": [lab("Mon", [1, 2], "08:30", "10:30")], "teaching": []},
                                       "1CSE02": {"classes": [lab(*slot2)], "teaching": []}}
    return context, turn(context, "step5_start", {})


def fix_dropdowns(answer):
    """The dropdown of each lab short of rooms: [(its question, [option values], the value shown first)]."""
    messages = a2ui_messages(answer)
    comps = {c["id"]: c for c in comps_of(messages)}
    return [(comps[c["id"].replace("-a", "-q")]["text"], [o["value"] for o in c["options"]], resolve(model_of(messages), c["value"]["path"]))
            for c in comps.values() if c["component"] == "MaterialSelect" and c["id"].rsplit("-", 1)[-1].startswith("a") and "doubts" in str(c["value"])]


def test_labs_short_of_rooms_are_one_short_line_each_with_a_fix_to_pick(screen_on):
    context, answer = short_labs()
    (question, values, shown), = fix_dropdowns(answer)
    assert question == "1. Problem solving using C lab: up to 2 more rooms needed at the busiest time (Mon P1–P2), 1 class in 1 section."
    assert values == ["move", "rooms", "skip"] and shown == "move"
    assert not any("more room" in t and t.startswith("⚠️ Problem solving") for t in texts(answer))  # not a long line for each time
    assert any("1 lab is short of rooms" in t for t in texts(answer)) and "Apply fixes" in texts(answer)
    assert "Every lab batch has its own lab room" not in " ".join(texts(answer))


def test_the_move_fix_puts_the_class_at_a_time_with_a_free_room(screen_on):
    context, answer = short_labs()
    fixed = turn(context, "step5_fix", {"count": "1", "a1": "move"})
    assert "Moved 1 class to a time when a room is free" in fixed.parts[0].text
    week = context.state["flow_timetable"]["1CSE02"]["classes"][0]
    assert (week["day"], week["periods"]) != ("Mon", [1, 2]) and context.state["class_changes"][0]["section"] == "1CSE02"
    assert not fix_dropdowns(fixed) and "Every lab batch has its own lab room" in " ".join(texts(fixed))


def test_the_rooms_fix_opens_the_rooms_form_and_skip_changes_nothing(screen_on):
    context, _ = short_labs()
    form = turn(context, "step5_fix", {"count": "1", "a1": "rooms"})
    assert "Add rooms for Problem solving using C lab" in form.parts[0].text
    assert any(c["component"] == "MaterialInput" and c["id"].endswith("-r1") for c in comps_of(a2ui_messages(form)))
    context, _ = short_labs()
    left = turn(context, "step5_fix", {"count": "1", "a1": "skip"})
    assert "Nothing changed" in left.parts[0].text and len(fix_dropdowns(left)) == 1 and not context.state.get("class_changes")


def test_a_lab_with_no_free_time_can_only_get_rooms_or_be_left(screen_on):
    full = [(d, p, s, e) for d in ("Mon", "Tue", "Wed", "Thu", "Fri") for p, s, e in (([1, 2], "08:30", "10:30"), ([3, 4], "10:45", "12:45"), ([5, 6], "13:45", "15:35"))]
    context, answer = short_labs()
    context.state["flow_timetable"]["1CSE01"]["classes"] = [{"subjectId": "Problem solving using C lab", "type": "lab", "day": d, "start": s, "end": e,
                                                             "periods": p, "rooms": []} for d, p, s, e in full]
    (question, values, shown), = fix_dropdowns(turn(context, "step5_start", {}))
    assert values == ["rooms", "skip"] and shown == "rooms"  # no time has a room free for it: moving cannot help


def test_one_entry_for_each_lab_with_its_worst_time_and_every_section(screen_on):
    from timetable_builder.agent.steps.step5 import lab_fix_options, lab_fix_question, lab_room_fixes
    p = lambda sec, day, periods, got, free=(): {"code": "lab_rooms_short", "subject": "C lab", "section": sec, "day": day,  # noqa: E731
                                                  "periods": periods, "need": 2, "got": got, "free_times": list(free)}
    none = {"code": "lab_without_rooms", "subject": "M lab", "section": "1CSE09", "day": "Mon", "periods": [1, 2], "need": 2, "got": 0}
    fixes = {f["subject"]: f for f in lab_room_fixes([p("1CSE01", "Mon", [1, 2], 1), p("1CSE02", "Tue", [5, 6], 0, ["Wed P3–P4"]), p("1CSE03", "Fri", [1, 2], 1), none])}
    c = fixes["C lab"]
    assert (c["short"], c["when"], c["classes"], c["sections"]) == (2, "Tue P5–P6", 3, ["1CSE01", "1CSE02", "1CSE03"])
    assert c["moves"] == [["1CSE02", "Tue", "Wed", "P3"]] and [o["value"] for o in lab_fix_options(c)] == ["move", "rooms", "skip"]
    assert lab_fix_question(c) == "C lab: up to 2 more rooms needed at the busiest time (Tue P5–P6), 3 classes in 3 sections."
    assert fixes["M lab"]["none"] and lab_fix_question(fixes["M lab"]) == "M lab: no room is named for it (1CSE09)."
    assert [o["value"] for o in lab_fix_options(fixes["M lab"])] == ["rooms", "skip"]


def test_the_ai_is_never_offered_a_lab_the_file_already_names(monkeypatch):
    from timetable_builder.agent.steps.step5 import lab_aliases
    state, ai, data = _alias_state(monkeypatch, '{"matches": [{"n": 1, "subject": "Problem solving using C lab"}]}')
    data["labs"] = LABS[:2] + [{"lab_name": "BECL LAB", "short_name": "BECL", "programme": "CSE", "rooms": ["A201"]}]
    aliases, found = lab_aliases(state)  # CSE's labs all have their own names in the file (PSCL, MATHEMATICS)
    assert found == [] and aliases["cse|becl lab"] == ""  # no CSE subject for it: only its full name is asked (below)
    assert len(ai.asked) == 1 and "BECL" in ai.asked[0].split("LAB SUBJECTS:")[0] and "PSCL" not in ai.asked[0].split("LAB SUBJECTS:")[0]


# --- a short name in the file is shown by its full name, from the lab subjects of any department ----------------------

FULL = "Basics of Electronic engineering lab"


def _short_state(monkeypatch, reply):
    state, ai, data = _alias_state(monkeypatch, reply)
    data["labs"] = LABS[:2] + [{"lab_name": "BECL LAB", "short_name": "BECL", "programme": "CSE", "rooms": ["A201", "A204"]}]
    return state, ai, data


def _lab_names(data, aliases):
    from timetable_builder.agent.steps.step5 import room_plan
    return [(r["department"], r["lab"], r["room"], r["kind"]) for r in room_plan(data, SCOPE, aliases)]


def test_a_short_lab_name_with_no_subject_of_its_department_gets_the_full_name_from_another(monkeypatch):
    from timetable_builder.agent.steps.step5 import lab_aliases
    state, ai, data = _short_state(monkeypatch, f'{{"names": [{{"n": 1, "subject": "{FULL.lower()}"}}]}}')
    aliases, found = lab_aliases(state)
    assert found == [f"BECL LAB (CSE) → {FULL}"] and len(ai.asked) == 1
    assert FULL in ai.asked[0].split("LAB SUBJECTS:")[1]  # the ECE lab subject is offered as a full name
    rows = _lab_names(data, aliases)
    assert ("CSE", FULL, "A201", "other") in rows and ("CSE", FULL, "A204", "other") in rows
    assert not any(r[1].startswith("BECL") for r in rows)  # it is still not a CSE subject, so still "matches no subject here"
    assert lab_aliases(state) == (aliases, []) and len(ai.asked) == 1  # kept: not asked again


def test_the_full_name_can_come_from_a_department_that_is_not_being_built(monkeypatch):
    from timetable_builder.agent.steps.step5 import lab_aliases, room_plan
    state, ai, data = _short_state(monkeypatch, f'{{"names": [{{"n": 1, "subject": "{FULL}"}}]}}')
    state["scope"] = {**SCOPE, "branches": ["CSE"]}  # only CSE: the ECE lab subject is in the file, not in this scope
    aliases, found = lab_aliases(state)
    assert found == [f"BECL LAB (CSE) → {FULL}"] and FULL in ai.asked[0].split("LAB SUBJECTS:")[1]
    assert ("CSE", FULL, "A201") in [(r["department"], r["lab"], r["room"]) for r in room_plan(data, state["scope"], aliases)]


def test_a_full_name_that_is_not_a_lab_subject_in_the_file_is_not_used(monkeypatch):
    from timetable_builder.agent.steps.step5 import lab_aliases
    state, ai, data = _short_state(monkeypatch, '{"names": [{"n": 1, "subject": "Basics of Electrical engineering lab"}]}')  # not in the file
    aliases, found = lab_aliases(state)
    assert found == [] and ("CSE", "BECL LAB", "A201", "other") in _lab_names(data, aliases)


def test_without_the_ai_a_short_name_stays_and_is_asked_next_time(monkeypatch):
    from timetable_builder.agent.steps.step5 import lab_aliases
    state, ai, data = _short_state(monkeypatch, RuntimeError("no AI"))
    aliases, found = lab_aliases(state)
    assert found == [] and not any(k.startswith("full|") for k in aliases) and ("CSE", "BECL LAB", "A201", "other") in _lab_names(data, aliases)
    ai.reply = f'{{"names": [{{"n": 1, "subject": "{FULL}"}}]}}'
    assert lab_aliases(state)[1] == [f"BECL LAB (CSE) → {FULL}"]


def test_a_short_name_of_a_department_with_the_subject_is_matched_and_another_gets_the_full_name(monkeypatch):
    from timetable_builder.agent.steps.step5 import lab_aliases
    state, ai, data = _alias_state(monkeypatch, [f'{{"matches": [{{"n": 1, "subject": "{FULL}"}}]}}', f'{{"names": [{{"n": 1, "subject": "{FULL}"}}]}}'])
    data["labs"] = LABS[:2] + [{"lab_name": "BECL LAB", "short_name": "BECL", "programme": p, "rooms": ["A201"]} for p in ("ECE", "CSE")]
    aliases, found = lab_aliases(state)
    assert len(ai.asked) == 2 and found == [f"BECL LAB → {FULL}", f"BECL LAB (CSE) → {FULL}"]
    rows = _lab_names(data, aliases)
    assert ("ECE", FULL, "A201", "subject") in rows and ("CSE", FULL, "A201", "other") in rows and not any(r[1] == "BECL LAB" for r in rows)


def test_saving_the_rooms_writes_the_full_lab_name(screen_on):
    context = ready(count="1")
    context.state["lab_aliases"] = {"full|cse|becl lab": FULL, "cse|becl lab": ""}
    subjects = [r for r in agent_state.data_of(context.state).get("subjects") or [] if r.get("type") != "lab"] + SUBJECTS[:1]
    context.state["inputs"] = combine_inputs.replace_kinds(
        context.state["inputs"], {"rooms": [{"room": "A901", "type": "classroom", "department": "CSE", "seats": 70}, {"room": "A201", "type": "lab", "seats": 30}],
                                  "labs": [{"lab_name": "BECL LAB", "short_name": "BECL", "programme": "CSE", "rooms": ["A201"]}], "subjects": subjects}, "file")
    agent_state.save_all(context.state)
    form = turn(context, "step5_start", {})
    assert ("CSE", FULL, "A201", "30") in form_rows(form)
    turn(context, "step5_rooms", form_values(form))
    names = [l["lab_name"] for l in agent_state.data_of(context.state)["labs"]]
    assert FULL in names and "BECL LAB" not in names


def test_the_steps_do_not_say_how_many_labs_are_after_lunch(screen_on):
    from support.flow import subjects
    context = ready(count="1")
    lines = lambda answer: " ".join(str(c.get("text", "")) for c in comps_of(a2ui_messages(answer)))  # noqa: E731
    four = turn(context, "step4_subjects", subjects(("Maths", "3", "theory"), ("C lab", "2", "lab")))
    assert "after lunch" not in lines(four) and "after lunch" not in four.parts[0].text
    answer = turn(context, "step5_rooms", rooms(("A101", "60", "classroom"), ("L1", "60", "lab")))
    assert "after lunch" not in lines(answer) and "after lunch" not in answer.parts[0].text


# --- seats must be given for every room before step 6 -------------------------------------------------------------

def test_saving_rooms_without_seats_stops_and_names_them(screen_on):
    context = ready(count="2")
    answer = turn(context, "step5_rooms", rooms(("A101", "60", "classroom"), ("A102", "", "classroom"), ("L1", "", "lab")))
    said = " ".join(texts(answer)) + answer.parts[0].text
    assert "A102" in said and "L1" in said and "A101" not in said.split("no seats")[-1]  # only the rooms without seats are named
    assert "seats" in said and "Save and next" in said
    assert not context.state.get("rooms_ok") and "homes" not in context.state and context.state["step"] == 5
    assert sorted(r[2] for r in form_rows(answer)) == ["A101", "A102", "L1"]  # the form comes back, what was typed is kept
    assert "step5_rooms" in [c["action"]["event"]["name"] for c in comps_of(a2ui_messages(answer)) if c["component"] == "Button"]


def test_the_rooms_can_be_saved_once_every_room_has_seats(screen_on):
    context = ready(count="2")
    blocked = turn(context, "step5_rooms", rooms(("A101", "60", "classroom"), ("A102", "", "classroom")))
    fixed = approve(context, blocked, s2="65")  # the form keeps what was typed; only the missing seats are added
    assert context.state["rooms_ok"] and set(context.state["homes"].values()) == {"A101", "A102"}
    assert "Every section has its own classroom" in fixed.parts[0].text


def test_a_labs_own_seat_limit_counts_as_seats_given(screen_on):
    from timetable_builder.agent.steps.step5 import seats_missing
    context = ready(count="1")
    data = agent_state.data_of(context.state)
    subjects = [r for r in data.get("subjects") or [] if r.get("type") != "lab"] + SUBJECTS[:1]
    labs = [{"lab_name": "PSCL LAB", "short_name": "PSCL", "programme": "CSE", "rooms": ["A922"], "batch_limit": 30}]
    context.state["inputs"] = combine_inputs.replace_kinds(
        context.state["inputs"], {"rooms": [{"room": "A922", "type": "lab"}, {"room": "A901", "type": "class", "department": "CSE", "seats": 60}],
                                  "labs": labs, "subjects": subjects}, "file")
    agent_state.save_all(context.state)
    assert seats_missing(context.state) == []


def test_more_than_five_rooms_without_seats_are_counted(screen_on):
    context = ready(count="1")
    answer = turn(context, "step5_rooms", rooms(*[(f"R{n}", "", "classroom") for n in range(1, 9)]))
    said = " ".join(texts(answer)) + answer.parts[0].text
    assert "8 rooms" in said and "R1" in said and "R5" in said and "R6" not in said and "3 more" in said
    assert not context.state.get("rooms_ok")


def test_keep_and_continue_on_copied_rooms_also_needs_the_seats(screen_on):
    context = ready(count="1")
    data = agent_state.data_of(context.state)
    context.state["inputs"] = combine_inputs.replace_kinds(
        context.state["inputs"], {"rooms": [{"room": "A901", "type": "classroom", "department": "CSE", "seats": 70},
                                            {"room": "A904", "type": "classroom", "department": "CSE"}]}, "file")
    agent_state.save_all(context.state)
    answer = turn(context, "step5_keep", {})
    said = " ".join(texts(answer)) + answer.parts[0].text
    assert "A904" in said and "A901" not in said.split("no seats")[-1] and not context.state.get("rooms_ok")
    assert "step6_start" not in [c["action"]["event"]["name"] for c in comps_of(a2ui_messages(answer)) if c["component"] == "Button"]


def test_rooms_of_labs_that_match_no_subject_here_do_not_block(screen_on):
    from timetable_builder.agent.steps.step5 import room_plan, seats_missing
    context = ready(count="1")
    subjects = [r for r in agent_state.data_of(context.state).get("subjects") or [] if r.get("type") != "lab"] + SUBJECTS[:1]
    context.state["inputs"] = combine_inputs.replace_kinds(
        context.state["inputs"], {"rooms": [{"room": "A901", "type": "classroom", "department": "CSE", "seats": 70}, {"room": "A922", "type": "lab", "seats": 30},
                                            {"room": "X1", "type": "lab"}],
                                  "labs": [{"lab_name": "PSCL LAB", "short_name": "PSCL", "programme": "CSE", "rooms": ["A922"]},
                                           {"lab_name": "Some other lab", "programme": "CSE", "rooms": ["X1"]}], "subjects": subjects}, "file")
    agent_state.save_all(context.state)
    plan = room_plan(agent_state.data_of(context.state), context.state["scope"], context.state.get("lab_aliases"))
    assert ("X1", "other", None) in [(r["room"], r["kind"], r["seats"]) for r in plan]  # it is in the plan, but not this step's
    assert seats_missing(context.state) == []


def test_the_rooms_table_has_no_heading_line_and_no_kept_free_line(screen_on):
    context, answer = short_labs()
    shown = " ".join(texts(answer))
    assert "each department's labs with their rooms" not in shown and "kept free of the other saved timetables" not in shown
    assert any(c["component"] == "DataTable" and c["columns"][0]["header"] == "Department" for c in comps_of(a2ui_messages(answer)))
