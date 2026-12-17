"""Step 6 of the six-step flow: a teacher for every class of the step 4 weeks; a class moves when its teacher is busy."""
import pytest

pytest.importorskip("google.adk")

from google.genai import types  # noqa: E402

from timetable_builder.agent import callbacks  # noqa: E402
from timetable_builder.agent import state as agent_state  # noqa: E402
from timetable_builder.agent import tools as agent_tools  # noqa: E402
from timetable_builder.ui import screens  # noqa: E402

from support.agent import Context, a2ui_messages  # noqa: E402
from support.flow import joined  # noqa: E402
from support.flow import comps_of, ids_ok, model_of, paths, resolve, tab_list, turn  # noqa: E402
from support.flow import ready  # noqa: E402
from support.flow import subjects  # noqa: E402

FACULTY = ("Here is the faculty:\nFaculty ID, Name, Department, Designation, Theory subjects, Lab subjects, Theory hours, Lab hours\n"
           "T1, Teacher One, CSE, Professor, Maths, , 12, 0\nT2, Teacher Two, CSE, Professor, , C lab, 0, 12")


def texts(answer):
    return [c.get("text", "") for c in comps_of(a2ui_messages(answer)) if c["component"] == "Text"]


def weeks(answer):
    comps = comps_of(a2ui_messages(answer))
    by_id = {c["id"]: c for c in comps}
    return {t["title"]: by_id[t["child"]]["rows"] for t in tab_list(comps)}


def cells(rows):
    return [v for r in map(joined, rows) for k, v in r.items() if k != "day" and v not in ("—", "")]


def placed(count="2"):
    context = ready(count=count)
    turn(context, "step4_subjects", subjects(("Maths", "3", "theory"), ("C lab", "2", "lab")))
    return context


def paste_faculty(context):
    context.user_content = types.Content(role="user", parts=[types.Part(text=FACULTY)])
    assert agent_tools.add_table("faculty", context)["ok"]
    return callbacks.draw_screen(context)


def test_step_6_needs_the_subjects_placed_first(screen_on):
    assert "Step 1 comes first" in turn(Context(says="hi"), "step6_start", {}).parts[0].text
    context = ready(count="1")
    answer = turn(context, "step6_start", {})
    assert context.state["step"] == 4 and "Step 4" in answer.parts[0].text


def checked(answer):
    return next(c for c in comps_of(a2ui_messages(answer)) if c["component"] == "DataTable" and c["columns"][0]["header"] == "Teacher")


def test_with_no_faculty_step_6_asks_for_the_file_and_has_no_next(screen_on):
    context = placed()
    answer = turn(context, "step6_start", {})
    ids_ok(a2ui_messages(answer))
    assert context.state["step"] == 6 and "faculty" in answer.parts[0].text
    assert any("Faculty ID" in t for t in texts(answer))
    buttons = [c["action"]["event"]["name"] for c in comps_of(a2ui_messages(answer)) if c["component"] == "Button"]
    assert buttons == ["step4_change", "step6_edit"]


def test_step_6_first_lists_who_teaches_what_with_their_hours(screen_on):
    context = placed()
    turn(context, "step6_start", {})
    drawn = paste_faculty(context)
    ids_ok(a2ui_messages(drawn))
    rows = checked(drawn)["rows"]
    assert [(r["id"], r["teaches"], r["theory"], r["lab"], r["given"]) for r in rows] == [
        ("T001", "Maths", "12", "0", "0"), ("T002", "C lab", "0", "12", "0")]
    assert not any(c["component"] == "MaterialTabs" for c in comps_of(a2ui_messages(drawn)))  # no weeks yet
    buttons = [c["action"]["event"]["name"] for c in comps_of(a2ui_messages(drawn)) if c["component"] == "Button"]
    assert buttons == ["step4_change", "step6_edit", "step6_check"] and context.state.get("teacher_timetable") is None


def test_next_gives_every_class_its_teacher_and_back_shows_the_hours_given(screen_on):
    context = placed()
    turn(context, "step6_start", {})
    paste_faculty(context)
    answer = turn(context, "step6_check", {})
    ids_ok(a2ui_messages(answer))
    for rows in weeks(answer).values():
        found = cells(rows)
        assert found.count("Maths · Teacher One") == 3 and found.count("C lab · Teacher Two") == 2
    lines = texts(answer)
    assert not any(t.startswith(("Rule", "🔁")) or "Moved" in t for t in lines)  # moves and the rule list are not shown
    assert [(r["id"], r["subjects"], r["theory"]) for r in checked(answer)["rows"]] == [("T001", "Maths", "6 of 12"), ("T002", "C lab", "0 of 0")]
    assert not any(c["component"] == "MaterialInput" for c in comps_of(a2ui_messages(answer)))  # nothing to ask
    back = turn(context, "step6_start", {})
    assert [r["given"] for r in checked(back)["rows"]] == ["6", "4"]


def test_a_blocker_becomes_a_question_and_its_answer_gives_the_teacher(screen_on):
    context = placed(count="1")
    turn(context, "step6_start", {})
    context.user_content = types.Content(role="user", parts=[types.Part(text=FACULTY + "\nT3, Teacher Three, CSE, Professor, , , 0, 0")])
    agent_tools.add_table("faculty", context)
    callbacks.draw_screen(context)
    context.user_content = types.Content(role="user", parts=[types.Part(text=FACULTY.replace("Maths", "Physics") + "\nT3, Teacher Three, CSE, Professor, , , 0, 0")])
    agent_tools.add_table("faculty", context)  # an updated sheet: now nobody teaches Maths
    answer = turn(context, "step6_check", {})
    messages = a2ui_messages(answer)
    ids_ok(messages)
    assert "1. Maths (theory) in 1CSE01: nobody in the faculty file teaches it." in texts(answer)
    assert not any(t.startswith("⚠️ Maths has no teacher") for t in texts(answer))  # one short line for each problem, not a second long one
    for c in comps_of(messages):
        for path in paths(c.get("value")) + paths(c.get("action")):
            resolve(model_of(messages), path)
    wrong = turn(context, "step6_answer", {"count": "1", "a1": "T99"})
    assert 'question 1 ("T99"): I could not find a teacher in it' in wrong.parts[0].text
    assert model_of(a2ui_messages(wrong))["doubts"]["a1"] == "T99"
    fixed = turn(context, "step6_answer", {"count": "1", "a1": "t3, 6"})
    assert "T003 teaches Maths (6 theory h a week)" in fixed.parts[0].text
    assert cells(weeks(fixed)["1CSE01"]).count("Maths · Teacher Three") == 3
    assert not any(c["component"] == "MaterialInput" for c in comps_of(a2ui_messages(fixed)))


def fixes(answer):
    """The dropdown of each problem in the panel: [(its text, [option values], the value shown first)]."""
    messages = a2ui_messages(answer)
    comps = {c["id"]: c for c in comps_of(messages)}
    out = []
    for c in comps.values():
        if c["component"] == "MaterialSelect" and c["id"].endswith(tuple(f"-a{i}" for i in range(1, 9))):
            question = comps[c["id"].replace("-a", "-q")]["text"]
            out.append((question, [o["value"] for o in c["options"]], resolve(model_of(messages), c["value"]["path"]), [o["label"] for o in c["options"]]))
    return out


def with_free_teachers(monkeypatch=None, hours="20"):
    """Nobody teaches Maths; T1 has 12 free theory hours, T3 and T5 have none, T4 has `hours` (all teach Physics or nothing)."""
    context = placed(count="1")
    turn(context, "step6_start", {})
    context.user_content = types.Content(role="user", parts=[types.Part(text=FACULTY.replace("Maths", "Physics") +
                                         f"\nT3, Teacher Three, CSE, Professor, , , 0, 0\nT4, Lalitha K, CSE, Professor, Physics, , {hours}, 0\nT5, Sam Five, CSE, Professor, Physics, , 0, 0")])
    agent_tools.add_table("faculty", context)
    return context, turn(context, "step6_check", {})


def test_each_problem_has_a_dropdown_with_the_best_free_teacher_picked_first(screen_on):
    context, answer = with_free_teachers()
    (question, values, shown, labels), = fixes(answer)
    assert question == "1. Maths (theory) in 1CSE01: nobody in the faculty file teaches it."
    assert values == ["use:T004", "use:T001", "skip"] and shown == "use:T004"  # most free hours first (20, then 12); T3 and T5 have none
    assert labels[0] == "Use Lalitha K (T004), 20 h free" and labels[1] == "Use Teacher One (T001), 12 h free" and labels[-1] == "Leave it for now"
    assert not any(c["component"] == "MaterialInput" for c in comps_of(a2ui_messages(answer)))
    assert not any("has no teacher in" in t or "could not be moved" in t for t in texts(answer))  # the problem is said once, in the table
    assert "Apply fixes" in texts(answer) and "step6_answer" in [c["action"]["event"]["name"] for c in comps_of(a2ui_messages(answer)) if c["component"] == "Button"]


def test_applying_the_picked_fix_gives_the_teacher_the_hours_needed(screen_on):
    context, answer = with_free_teachers()
    fixed = turn(context, "step6_answer", {"count": "1", "a1": "use:T004"})
    assert "T004 teaches Maths (20 theory h a week)" in fixed.parts[0].text  # her 20 hours already cover the 3 needed
    assert cells(weeks(fixed)["1CSE01"]).count("Maths · Lalitha K") == 3 and not fixes(fixed)


def test_leaving_a_problem_changes_nothing_and_it_stays(screen_on):
    context, answer = with_free_teachers()
    left = turn(context, "step6_answer", {"count": "1", "a1": "skip"})
    assert "Nothing changed" in left.parts[0].text and len(fixes(left)) == 1
    assert not any("Maths" in (f.get("theory_subjects") or []) for f in agent_state.data_of(context.state)["faculty"] if f["faculty_id"] != "T001")


def test_a_pick_for_a_teacher_that_is_not_there_is_refused(screen_on):
    context, _ = with_free_teachers()
    wrong = turn(context, "step6_answer", {"count": "1", "a1": "use:T777"})
    assert "T777 is not in the faculty list" in wrong.parts[0].text and len(fixes(wrong)) == 1


def test_when_the_teachers_have_no_hours_left_one_pick_gives_them_the_hours_needed(screen_on):
    context = placed(count="1")  # Maths needs 3 periods; its two teachers have 2 hours each
    turn(context, "step6_start", {})
    context.user_content = types.Content(role="user", parts=[types.Part(text=FACULTY.replace("12, 0\nT2", "2, 0\nT2") +
                                         "\nT3, Teacher Three, CSE, Professor, Maths, , 1, 0")])
    agent_tools.add_table("faculty", context)
    answer = turn(context, "step6_check", {})
    (question, values, shown, labels), = fixes(answer)
    assert "have used their weekly theory hours" in question and values == ["raise", "skip"] and shown == "raise"  # nobody else is free
    assert labels[0] == "Give each of its 2 teachers the hours needed (about 3 h each a week)"
    fixed = turn(context, "step6_answer", {"count": "1", "a1": "raise"})
    people = {f["faculty_id"]: f for f in agent_state.data_of(context.state)["faculty"]}
    assert people["T001"]["theory_hours"] == 3 and people["T003"]["theory_hours"] == 3 and not fixes(fixed)  # each can now take a section


def test_with_more_sections_than_teachers_each_teacher_gets_hours_for_every_section_they_may_take(screen_on):
    context = placed(count="3")  # Maths is 3 periods in each of 3 sections; its one teacher has 2 hours
    turn(context, "step6_start", {})
    context.user_content = types.Content(role="user", parts=[types.Part(text=FACULTY.replace("12, 0\nT2", "2, 0\nT2"))])
    agent_tools.add_table("faculty", context)
    answer = turn(context, "step6_check", {})
    (question, values, shown, labels), = fixes(answer)
    assert "its teacher has used" in question and labels[0] == "Give its teacher the hours needed (about 9 h a week)"
    fixed = turn(context, "step6_answer", {"count": "1", "a1": "raise"})
    assert {f["faculty_id"]: f["theory_hours"] for f in agent_state.data_of(context.state)["faculty"]}["T001"] == 9 and not fixes(fixed)


def test_a_teacher_said_in_the_chat_is_saved_and_the_panel_updates(screen_on):
    context = placed(count="1")
    turn(context, "step6_start", {})
    context.user_content = types.Content(role="user", parts=[types.Part(text=FACULTY.split("\nT2")[0])])
    agent_tools.add_table("faculty", context)
    callbacks.draw_screen(context)
    turn(context, "step6_check", {})
    assert context.state.get("screen") is None
    assert not agent_tools.give_teacher("Chemistry", "T1", context)["ok"]
    assert agent_tools.give_teacher("C lab", "T001", context, hours=4)["saved"] == "T001 teaches C lab (4 lab h a week)"
    drawn = callbacks.draw_screen(context)
    assert cells(weeks(drawn)["1CSE01"]).count("C lab · Teacher One") == 2


def test_changing_subjects_drops_the_teachers(screen_on):
    context = placed(count="1")
    turn(context, "step6_start", {})
    paste_faculty(context)
    turn(context, "step6_check", {})
    assert context.state["teacher_timetable"]
    turn(context, "step4_subjects", subjects(("Maths", "3", "theory")))
    assert context.state["teacher_timetable"] is None


def test_changing_rooms_after_the_teachers_keeps_the_teachers(screen_on):
    context = placed(count="1")
    turn(context, "step6_start", {})
    paste_faculty(context)
    turn(context, "step6_check", {})
    answer = turn(context, "step5_rooms", {"r1": "A101", "s1": "60", "t1": "classroom"})
    assert context.state["step"] == 5
    assert cells(weeks(answer)["1CSE01"]).count("Maths · Teacher One · A101") == 3


def test_an_unreadable_faculty_paste_keeps_the_list_there_was(screen_on):
    context = placed(count="1")
    turn(context, "step6_start", {})
    paste_faculty(context)
    context.user_content = types.Content(role="user", parts=[types.Part(text="here is the faculty: none yet")])
    assert not agent_tools.add_table("faculty", context)["ok"]
    assert [f["faculty_id"] for f in agent_state.data_of(context.state)["faculty"]] == ["T001", "T002"]


def form_rows(answer):
    model = model_of(a2ui_messages(answer))["step6"]
    ids = [c["text"] for c in comps_of(a2ui_messages(answer)) if c["id"].split("-")[-1].startswith("id")]
    return [(ids[i - 1], model[f"n{i}"], model[f"ts{i}"], model[f"ls{i}"], model[f"th{i}"], model[f"lh{i}"], model[f"x{i}"])
            for i in range(1, len(ids) + 1)]


def press(answer, action="step6_save", **changes):
    """What pressing the button named `action` would send, with `changes` ({"th1": "9"}) typed over the boxes."""
    messages = a2ui_messages(answer)
    model = model_of(messages)["step6"]
    button = next(c for c in comps_of(messages) if c["component"] == "Button" and c["action"]["event"]["name"] == action)
    out = {k: (model[v["path"].split("/")[-1]] if isinstance(v, dict) else v) for k, v in button["action"]["event"]["context"].items()}
    return {**out, **changes}


def many_teachers(context, n=25):
    rows = "\n".join(f"T{k}, Teacher {k}, CSE, Professor, Maths, , 6, 0" for k in range(1, n + 1))
    context.user_content = types.Content(role="user", parts=[types.Part(
        text="Faculty ID, Name, Department, Designation, Theory subjects, Lab subjects, Theory hours, Lab hours\n" + rows)])
    assert agent_tools.add_table("faculty", context)["ok"]


def test_with_no_faculty_teachers_can_be_typed_in_the_form(screen_on):
    context = placed()
    turn(context, "step6_start", {})
    form = turn(context, "step6_edit", {})
    messages = a2ui_messages(form)
    ids_ok(messages)
    for c in comps_of(messages):
        for path in paths(c.get("value")) + paths(c.get("action")) + paths(c.get("checked")):
            resolve(model_of(messages), path)
    assert [r[0] for r in form_rows(form)] == ["New"] * screens.NEW_ROWS
    assert any("Maths, C lab" in t for t in texts(form))
    assert not any(c["component"] == "MaterialTabs" for c in comps_of(messages))  # no teachers yet: just the empty rows
    saved = turn(context, "step6_save", press(form, n1="Teacher One", ts1="Maths", th1="6", n2="Teacher Two", ls2="C lab", lh2="4"))
    assert "2 added" in saved.parts[0].text  # the other, empty rows are left out
    rows = checked(saved)["rows"]
    assert [(r["id"], r["name"], r["teaches"], r["theory"], r["lab"]) for r in rows] == [
        ("T001", "Teacher One", "Maths", "6", "0"), ("T002", "Teacher Two", "C lab", "0", "4")]


def test_more_rows_keeps_the_boxes_and_adds_empty_rows(screen_on):
    context = placed()
    turn(context, "step6_start", {})
    form = turn(context, "step6_edit", {})
    more = turn(context, "step6_add", press(form, "step6_add", n1="Teacher One"))
    assert [r[1] for r in form_rows(more)] == ["Teacher One"] + [""] * (2 * screens.NEW_ROWS - 1)
    assert not agent_state.data_of(context.state).get("faculty")
    label = next(c["text"] for c in comps_of(a2ui_messages(more)) if c["id"].endswith("-add-t"))
    assert label == f"Add {screens.NEW_ROWS} more rows" and not label.startswith("+")


def test_a_teacher_is_changed_or_removed_and_the_other_columns_are_kept(screen_on):
    context = placed()
    turn(context, "step6_start", {})
    paste_faculty(context)
    form = turn(context, "step6_edit", {})
    assert form_rows(form)[:2] == [("T001", "Teacher One", "Maths", "", "12", "0", False),
                                   ("T002", "Teacher Two", "", "C", "0", "12", False)]  # the reader keeps "C" for "C lab"
    saved = turn(context, "step6_save", press(form, th1="9", x2=True))
    assert "1 changed, 1 removed" in saved.parts[0].text
    rows = agent_state.data_of(context.state)["faculty"]
    assert [(f["faculty_id"], f["theory_hours"], f["department"], f["designation"]) for f in rows] == [("T001", 9, "CSE", "Professor")]


def test_a_wrong_box_saves_nothing_and_keeps_what_was_typed(screen_on):
    context = placed()
    turn(context, "step6_start", {})
    paste_faculty(context)
    form = turn(context, "step6_edit", {})
    wrong = turn(context, "step6_save", press(form, th1="99", n2=""))
    assert "Teacher One: theory hours must be a number from 0 to 60" in wrong.parts[0].text and "row 2: give the teacher's name" in wrong.parts[0].text
    assert form_rows(wrong)[0][4] == "99"
    assert agent_state.data_of(context.state)["faculty"][0]["theory_hours"] == 12


def test_many_teachers_come_in_tabs_and_one_save_keeps_every_tab(screen_on):
    context = placed()
    turn(context, "step6_start", {})
    many_teachers(context)
    form = turn(context, "step6_edit", {})
    comps = comps_of(a2ui_messages(form))
    by_id = {c["id"]: c for c in comps}
    tabs = next(c for c in comps if c["component"] == "MaterialTabs")["children"]
    assert [by_id[t]["label"] for t in tabs] == ["1–20", "21–25", "New teachers"]  # the empty rows have their own tab
    assert [len(by_id[by_id[t]["children"][0]]["children"]) for t in tabs] == [20, 5, screens.NEW_ROWS]
    names = [c["action"]["event"]["name"] for c in comps if c["component"] == "Button"]
    assert names == ["step6_add", "step6_save"]  # no page buttons: tabs switch without a message
    saved = turn(context, "step6_save", press(form, th1="3", th21="4", x25=True, n26="Teacher New", ts26="Maths", th26="2"))
    assert "1 added, 2 changed, 1 removed" in saved.parts[0].text
    hours = {f["name"]: f["theory_hours"] for f in agent_state.data_of(context.state)["faculty"]}
    assert (hours["Teacher 1"], hours["Teacher 21"], "Teacher 25" in hours, hours["Teacher New"]) == (3, 4, False, 2)


def test_a_removed_row_does_not_need_to_be_right(screen_on):
    context = placed()
    turn(context, "step6_start", {})
    paste_faculty(context)
    form = turn(context, "step6_edit", {})
    saved = turn(context, "step6_save", press(form, th2="99", x2=True))
    assert "1 removed" in saved.parts[0].text


def test_a_class_moved_in_the_chat_shows_in_the_panel_survives_a_redraw_and_can_be_undone(screen_on):
    context = placed(count="1")
    week = context.state["flow_timetable"]["1CSE01"]["classes"]
    maths = [c for c in week if c["subjectId"] == "Maths"]
    taken = {(c["day"], n) for c in week for n in c["periods"]}
    day = next(d for d in ("Mon", "Tue", "Wed", "Thu") if not any(c["day"] == d for c in maths))
    period = next(p for p in range(1, 8) if (day, p) not in taken)
    done = agent_tools.put_class("1CSE01", "Maths", day, f"P{period}", context)
    assert done["ok"] and "Maths moved" in done["done"]
    answer = callbacks.draw_screen(context)
    row = next(r for r in weeks(answer)["1CSE01"] if r["day"] == day)
    assert row[f"P{period}"] == "Maths" and any("change of yours" in t for t in texts(answer))
    again = turn(context, "step4_start", {})  # placed again from the subjects: the change is kept
    assert next(r for r in weeks(again)["1CSE01"] if r["day"] == day)[f"P{period}"] == "Maths"
    back = turn(context, "step4_undo", {})
    assert next(r for r in weeks(back)["1CSE01"] if r["day"] == day)[f"P{period}"] != "Maths"
    assert not context.state["class_changes"]
    assert not agent_tools.put_class("1CSE09", "Maths", day, "P1", context)["ok"]


def test_section_names_are_shortened_into_runs_and_every_section_is_named():
    from timetable_builder.agent.steps.common import sections_text
    assert sections_text(["1CSE03", "1CSE01", "1CSE02", "1ECE05"]) == "1CSE01–1CSE03 and 1ECE05"
    assert sections_text(["1AML01", "1AML02", "1AML04"]) == "1AML01, 1AML02 and 1AML04"
    assert sections_text(["1CSE09", "1CSE10", "1CSE11", "1CSE12"]) == "1CSE09–1CSE12" and sections_text(["1CSE07"]) == "1CSE07"


def test_the_teacher_tables_show_each_subject_with_its_code_so_two_codes_of_one_name_differ():
    from timetable_builder.agent.steps.step6 import _with_codes
    english = [{"programme": "CSE", "name": "Communicative English", "subject_code": "26BEPHY107", "type": "theory"},
               {"programme": "ECE", "name": "Communicative English", "subject_code": "25BEEELY107", "type": "theory"}]
    cse_only = {"faculty_id": "T1", "theory_subjects": ["26BEPHY107"], "lab_subjects": []}
    by_name = {"faculty_id": "T2", "theory_subjects": ["Communicative English"], "lab_subjects": []}
    assert _with_codes(cse_only, english) == "Communicative English (26BEPHY107)"
    assert _with_codes(by_name, english) == "Communicative English (26BEPHY107), Communicative English (25BEEELY107)"


@pytest.mark.parametrize("typed, who, hours", [
    ("T2", "T2", None), ("T2, 12", "T2", 12), ("Lalitha K", "T2", None), ("Mrs. Lalitha K, 14", "T2", 14),
    ("use Mrs. Lalitha K and increase her hours to needed hours", "T2", "needed"),
    ("give it to T1 with 10 hours", "T1", 10), ("please use t1", "T1", None),
    ("Mrs. Lalitha", None, None), ("T1 or T2", None, None), ("somebody", None, None),
])
def test_an_answer_can_be_a_sentence_naming_one_teacher(typed, who, hours):
    from timetable_builder.agent.steps.step6 import read_answer
    faculty = [{"faculty_id": "T1", "name": "Dr. Ravi M"}, {"faculty_id": "T2", "name": "Mrs. Lalitha K"},
               {"faculty_id": "T3", "name": "Lalitha K S"}]
    teacher, got = read_answer(faculty, typed)
    assert (teacher and teacher["faculty_id"], got if teacher else None) == (who, hours if who else None)


def test_an_answer_asking_for_the_needed_hours_gives_the_teacher_just_enough(screen_on):
    context = placed(count="1")
    turn(context, "step6_start", {})
    context.user_content = types.Content(role="user", parts=[types.Part(text=FACULTY.replace("Maths", "Physics") + "\nT3, Teacher Three, CSE, Professor, , , 0, 0")])
    agent_tools.add_table("faculty", context)
    turn(context, "step6_check", {})
    fixed = turn(context, "step6_answer", {"count": "1", "a1": "use Teacher Three and increase the hours to needed hours"})
    assert "T003 teaches Maths (3 theory h a week)" in fixed.parts[0].text  # 0 given so far + 3 periods needed
    assert cells(weeks(fixed)["1CSE01"]).count("Maths · Teacher Three") == 3


def test_the_order_is_subjects_then_rooms_then_teachers_and_the_teachers_keep_the_rooms(screen_on):
    context = placed(count="1")
    after_rooms = turn(context, "step5_rooms", {"r1": "A101", "s1": "60", "t1": "classroom"})
    assert context.state["step"] == 5 and "step6_start" in [c["action"]["event"]["name"] for c in comps_of(a2ui_messages(after_rooms))
                                                             if c["component"] == "Button"]
    turn(context, "step6_start", {})
    paste_faculty(context)
    answer = turn(context, "step6_check", {})
    assert context.state["step"] == 6
    assert cells(weeks(answer)["1CSE01"]).count("Maths · Teacher One · A101") == 3
    bar = next(c["text"] for c in comps_of(a2ui_messages(answer)) if c["id"].endswith("-bar"))
    assert bar == "Step 6 of 7 · Teachers"


class FakeUnderstand:
    """Stands in for the AI that reads the answers: returns the JSON given, and keeps the prompt it was asked."""
    def __init__(self, answers):
        self.answers, self.prompts = answers, []

    def __call__(self, prompt):
        import json
        self.prompts.append(prompt)
        return json.dumps({"answers": self.answers})


def blocked(monkeypatch, answers):
    from timetable_builder.agent import models
    context = placed(count="1")
    turn(context, "step6_start", {})
    context.user_content = types.Content(role="user", parts=[types.Part(text=FACULTY.replace("Maths", "Physics") +
                                         "\nT3, Teacher Three, CSE, Professor, , , 0, 0\nT4, Lalitha K, CSE, Professor, Physics, , 4, 0")])
    agent_tools.add_table("faculty", context)
    turn(context, "step6_check", {})
    ai = FakeUnderstand(answers)
    monkeypatch.setattr(models, "understand", ai)
    return context, ai


def test_the_ai_reads_an_answer_and_it_is_saved_at_once(screen_on, monkeypatch):
    context, ai = blocked(monkeypatch, [{"q": 1, "teachers": [{"id": "T004", "hours": "needed"}], "unclear": ""}])
    fixed = turn(context, "step6_answer", {"count": "1", "a1": "the Lalitha teacher, give her the hours she needs"})
    assert "T004 teaches Maths (4 theory h a week)" in fixed.parts[0].text  # her 4 free hours already cover the 3 needed
    assert sum("Maths · Lalitha K" in c for c in cells(weeks(fixed)["1CSE01"])) == 3
    prompt = ai.prompts[0]
    assert "ANSWER: the Lalitha teacher" in prompt and "T004 | Lalitha K | CSE | Physics" in prompt


def test_an_unclear_ai_reading_or_an_unknown_id_saves_nothing_and_says_why(screen_on, monkeypatch):
    context, _ = blocked(monkeypatch, [{"q": 1, "teachers": [], "unclear": "Two teachers could be meant: T003, T004."}])
    answer = turn(context, "step6_answer", {"count": "1", "a1": "the professor"})
    assert 'question 1 ("the professor"): Two teachers could be meant: T003, T004.' in answer.parts[0].text
    assert model_of(a2ui_messages(answer))["doubts"]["a1"] == "the professor"
    context, _ = blocked(monkeypatch, [{"q": 1, "teachers": [{"id": "T777", "hours": None}], "unclear": ""}])
    answer = turn(context, "step6_answer", {"count": "1", "a1": "T777"})
    assert "T777 is not in the faculty list" in answer.parts[0].text
    assert not any(f.get("faculty_id") == "T777" or "Maths" in (f.get("theory_subjects") or [])
                   for f in agent_state.data_of(context.state)["faculty"])


def test_two_teachers_from_the_ai_share_the_needed_hours(screen_on, monkeypatch):
    context, _ = blocked(monkeypatch, [{"q": 1, "teachers": [{"id": "T003", "hours": "needed"}, {"id": "T004", "hours": 9}],
                                        "unclear": ""}])
    fixed = turn(context, "step6_answer", {"count": "1", "a1": "split it between Teacher Three and Lalitha, 9 hours for her"})
    assert "T003 teaches Maths (2 theory h a week); T004 teaches Maths (9 theory h a week)" in fixed.parts[0].text
