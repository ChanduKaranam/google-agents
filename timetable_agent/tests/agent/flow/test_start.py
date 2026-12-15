"""A new timetable: "How do you want to start?", fresh, or filled in from a saved one and checked step by step."""
import json
import re

import pytest

pytest.importorskip("google.adk")

from google.genai import types  # noqa: E402

from timetable_builder.agent import callbacks, models  # noqa: E402
from timetable_builder.agent import tools as agent_tools  # noqa: E402
from timetable_builder.agent.instructions import status_text  # noqa: E402
from timetable_builder.agent.state import data_of  # noqa: E402

from support.fixture_files import write_converted_file  # noqa: E402

from flow.test_home import rows, say, title  # noqa: E402
from flow.test_step7 import FACULTY, KEY, TERM, buttons, imported, pills, texts  # noqa: E402
from support.agent import Context, a2ui_messages, press, run, sheet_parts_of  # noqa: E402
from support.flow import DETAILS, YEAR1, boxes, buttons_first, comps_of, ids_ok, model_of, press_form, subjects, turn  # noqa: E402


def copied(docs):
    imported(docs)
    context = Context(says="hi")
    return context, turn(context, "home_use", {"key": KEY, "status": "✅ Published v3"})


def labels(answer):
    return [c["label"] for c in comps_of(a2ui_messages(answer)) if c["component"] == "MaterialButton"]


def through(context, *actions):
    for action in actions:
        answer = turn(context, action, {})
        ids_ok(a2ui_messages(answer))
    return answer


def seats_given(context, blocked, seats="40"):
    """Step 5 stopped for seats: type them in every empty Seats box and press Save and next."""
    name, values = press_form(blocked, "step5_rooms")
    return turn(context, name, {**values, **{k: seats for k, v in values.items() if re.fullmatch(r"s\d+", k) and not v and values.get("r" + k[1:])}})


def test_new_asks_how_to_start_and_both_ways_begin_at_step_1(screen_on, memory_docs):
    imported(memory_docs)
    context = Context()
    asked = say(context, "Create a new timetable")
    ids_ok(a2ui_messages(asked))
    assert "How do you want to start?" in asked.parts[0].text and buttons(asked) == ["home_list", "home_existing", "home_fresh"]
    listed = turn(context, "home_existing", {})
    event = next(c for c in comps_of(a2ui_messages(listed)) if c["component"] == "DataTable")["columns"][0]["actions"][0]["action"]["event"]
    assert title(listed) == "Choose a timetable" and event["name"] == "home_use" and [r["branch"] for r in rows(listed)] == ["CSE", "ECE"]
    menu = next(c for c in comps_of(a2ui_messages(listed)) if c["component"] == "MaterialMenu")
    assert menu["action"]["event"]["name"] == "home_pick"
    assert [r["branch"] for r in rows(turn(context, "home_pick", {"branch": "ECE"}))] == ["ECE"]
    assert buttons(turn(context, "home_new", {})) == buttons(asked)  # Back
    empty = turn(context, "home_fresh", {})
    assert title(empty) == "Step 1 · Academic details" and not data_of(context.state).get("subjects")
    filled = turn(context, "home_use", {"key": KEY, "status": "✅ Published v3"})
    assert context.state["step"] == 1 and "CSE, Year 1 (Published v3)" in filled.parts[0].text and "Are you okay with this data" in filled.parts[0].text


def test_fresh_really_starts_empty_for_a_branch_that_is_already_saved(screen_on, memory_docs):
    imported(memory_docs)
    context = Context(says="hi")
    turn(context, "home_fresh", {})
    answer = turn(context, "step1_details", {**DETAILS, "year": "1", "branches": "CSE"})
    assert context.state["step"] == 1 and title(answer) == "Step 1 · Sections" and not context.state.get("flow_timetable")
    assert "published v3" in answer.parts[0].text and "live timetable stays as it is" in answer.parts[0].text
    turn(context, "step1_sections", {"count_CSE": "1", "students_CSE": "60"})
    turn(context, "step2_times", boxes(YEAR1))
    assert "Upload or paste" in turn(context, "step4_start", {}).parts[0].text  # asked for, not filled in


def test_each_step_comes_filled_in_and_goes_on_only_when_kept(screen_on, memory_docs):
    context, first = copied(memory_docs)
    before = {path: dict(doc) for path, doc in memory_docs.docs.items()}
    ids_ok(a2ui_messages(first))
    assert labels(first) == ["Keep and continue", "Change"] and buttons(first) == ["step2_start", "step1_change"] and buttons_first(first)
    assert pills(first) == ["From CSE, Year 1 (Published v3)"] and "Step 1 of 7 · Academic details" in texts(first)
    assert rows(first) == [{"branch": "CSE", "count": "1", "names": "1CSE01", "students": "not given"}]
    times = through(context, "step2_start")
    assert buttons(times) == ["step3_start", "step2_change"] and rows(times)[0] == {"period": "P1", "start": "08:30", "end": "09:30"}
    through(context, "step3_start")
    listed = through(context, "step4_start")
    assert buttons(listed) == ["step4_keep", "step4_change"] and [(r["name"], r["type"]) for r in rows(listed)] == [("Maths", "Theory"), ("C programming lab", "Lab")]
    assert not context.state.get("flow_timetable")  # nothing is placed before they say ok
    placed = through(context, "step4_keep")
    assert len(context.state["flow_timetable"]["1CSE01"]["classes"]) == 3 and "step5_start" in buttons(placed)
    assert buttons(through(context, "step4_start"))[0] != "step4_keep"  # asked once
    rooms = through(context, "step5_start")
    assert buttons(rooms) == ["step5_keep", "step5_change"] and {r["room"] for r in rows(rooms)} == {"A901", "A904", "L1", "L2"}
    stopped = through(context, "step5_keep")  # none of these rooms has seats: step 5 waits for them
    assert "step6_start" not in buttons(stopped) and "no seats given" in stopped.parts[0].text and not context.state.get("rooms_ok")
    assert "step6_start" in buttons(seats_given(context, stopped))
    teachers = through(context, "step6_start")
    assert "Are you okay with this data" in teachers.parts[0].text and "Keep and continue" in texts(teachers)
    assert any("what each teacher teaches in the chosen timetable" in t for t in texts(teachers))
    done = through(context, "step6_check")
    assert "Every class has a teacher" in done.parts[0].text
    final = through(context, "step7_start")
    assert pills(final)[0] == "Not saved" and "step7_save" in buttons(final)
    assert memory_docs.docs == before  # the chosen timetable, and the database, are untouched


def test_change_opens_the_boxes_filled_in_and_saving_them_is_the_ok(screen_on, memory_docs):
    context, _ = copied(memory_docs)
    form = turn(context, "step1_change", {})
    assert model_of(a2ui_messages(form))["step1"]["branches"] == "CSE"
    sections = turn(context, *press_form(form, "step1_details"))
    assert title(sections) == "Step 1 · Sections" and model_of(a2ui_messages(sections))["step1b"]["count_CSE"] == "1"
    turn(context, "step1_sections", {"count_CSE": "2", "students_CSE": "55"})
    made = data_of(context.state)["sections"]
    assert [(r["section"], r["students"], r["lab_batches_of"]) for r in made] == [
        ("1CSE01", 55, {"c programming lab": 2}), ("1CSE02", 55, {"c programming lab": 2})]  # the new one is like the others
    through(context, "step2_start", "step3_start", "step4_start")
    turn(context, *press_form(turn(context, "step4_change", {}), "step4_subjects"))
    assert context.state["flow_timetable"] and context.state["start"]["kept"] == [1, 2, 4]


def test_section_names_that_do_not_follow_the_rule_are_kept_and_carried_on(screen_on, memory_docs):
    section = imported(memory_docs)
    memory_docs.delete(f"{TERM}/3/sections/1CSE01")
    memory_docs.set(f"{TERM}/3/sections/1CS07", {**section, "strength": 58})
    context = Context(says="hi")
    turn(context, "home_use", {"key": KEY})
    turn(context, "step1_sections", {"count_CSE": "2", "students_CSE": "58"})
    assert [(r["section"], r["students"]) for r in data_of(context.state)["sections"]] == [("1CS07", 58), ("1CS08", 58)]


def test_another_branch_or_year_asks_for_its_own_data(screen_on, memory_docs):
    context, _ = copied(memory_docs)
    turn(context, "step1_details", {**DETAILS, "year": "1", "branches": "MECH"})
    turn(context, "step1_sections", {"count_MECH": "1", "students_MECH": "60"})
    through(context, "step2_start", "step3_start")
    assert "Upload or paste" in through(context, "step4_start").parts[0].text


def test_typed_changes_show_first_and_come_back_to_the_same_step(screen_on, memory_docs, monkeypatch):
    context, _ = copied(memory_docs)
    through(context, "step2_start")
    monkeypatch.setattr(models, "understand", lambda prompt: json.dumps({"changes": [
        {"sheet": "time_grid", "where": {"year": 1, "period": "P1"}, "set": {"start": "8:00"}}]}))
    assert agent_tools.change_data("start the first period at 8", context)["ok"]
    assert not agent_tools.keep_data(context)["ok"]  # a change is waiting for Save or Cancel
    assert rows(callbacks.draw_screen(context))[0]["sheet"] == "Period times"  # never a code word
    back = turn(context, "change_save", {})
    assert rows(back)[0]["start"] == "08:00" and buttons(back) == ["step3_start", "step2_change"] and "Saved 1 change" in back.parts[0].text
    monkeypatch.setattr(models, "understand", lambda prompt: json.dumps({"changes": [
        {"sheet": "time_grid", "where": {"year": 1, "period": "P1"}, "set": {"end": "10:00"}}]}))
    assert "P1 and P2 overlap" in agent_tools.change_data("end it at 10", context)["problems"][0]
    assert agent_tools.keep_data(context)["ok"]
    assert title(callbacks.draw_screen(context)) == "Step 3 · Empty timetable"
    through(context, "step4_start")
    asked = []
    monkeypatch.setattr(models, "understand", lambda prompt: asked.append(prompt) or json.dumps({"changes": [
        {"sheet": "time_grid", "where": {"year": 1}, "set": {"end": "10:00"}},
        {"sheet": "subjects", "where": {"name": "Maths"}, "set": {"periods_per_week": 4}}]}))
    result = agent_tools.change_data("Maths is 4 periods", context)
    assert result["changes"] == 1 and "time_grid" in result["problems"][0] and "time_grid:" not in asked[0]
    back = turn(context, "change_save", {})
    assert buttons(back) == ["step4_keep", "step4_change"] and rows(back)[0]["periods"].startswith("4 a week")


def test_a_file_updates_and_adds_and_never_removes(tmp_path, screen_on, memory_docs):
    context, _ = copied(memory_docs)
    through(context, "step2_start", "step3_start", "step4_start", "step4_keep", "step5_start", "step5_keep", "step6_start")
    teacher = {"department": "CSE", "designation": "Professor", "theory_subjects": ["MAT"], "lab_subjects": [], "lab_hours": 0}
    data = open(write_converted_file(str(tmp_path / "Staff.xlsx"), {"faculty": [
        {"faculty_id": "T001", "name": "Dr. Sample One", "theory_hours": 14, **teacher},
        {"faculty_id": "T002", "name": "Sample Three", "theory_hours": 10, **teacher}]}), "rb").read()
    context.user_content = types.Content(role="user", parts=sheet_parts_of(data, "Staff.xlsx"))
    shown = run(callbacks.read_uploads(context))
    ids_ok(a2ui_messages(shown))
    assert title(shown) == "Check the change", shown.parts[0].text
    assert any("From Staff.xlsx. Nothing is removed." in t for t in texts(shown))
    changes = {(r["row"], r["column"]): r["new"] for r in rows(shown)}
    assert next(v for (row, column), v in changes.items() if row.startswith("F1") and column == "theory hours") == "14"
    assert len(data_of(context.state)["faculty"]) == 2  # not saved yet
    turn(context, "change_save", {})
    people = data_of(context.state)["faculty"]
    assert [f["faculty_id"] for f in people][:2] == ["F1", "F2"] and len(people) == 3 and people[0]["theory_hours"] == 14
    context.user_content = types.Content(role="user", parts=sheet_parts_of(data, "Staff.xlsx"))
    assert "already in your data" in run(callbacks.read_uploads(context)).parts[0].text


def test_a_pasted_table_is_shown_as_changes_too(screen_on, memory_docs):
    context, _ = copied(memory_docs)
    through(context, "step2_start", "step3_start", "step4_start", "step4_keep", "step5_start")
    context.user_content = types.Content(role="user", parts=[types.Part(text="Room, Type, Seats\nA901, classroom, 70\nA950, classroom, 60")])
    assert agent_tools.add_table("rooms", context)["changes"] == 2
    callbacks.draw_screen(context)
    back = turn(context, "change_save", {})
    found = {r["room"]: r["seats"] for r in rows(back)}
    assert found == {"A901": "70", "A904": "not given", "A950": "60", "L1": "not given", "L2": "not given"} and buttons(back)[0] == "step5_keep"
    context.user_content = types.Content(role="user", parts=[types.Part(text="Section, Students\n1CSE01, 70")])
    assert not agent_tools.add_table("sections", context)["ok"]  # the weeks are already made


def test_saving_over_the_same_timetable_in_a_draft_asks_first(screen_on, memory_docs):
    context, _ = copied(memory_docs)
    through(context, "step2_start", "step3_start", "step4_start", "step4_keep", "step5_start", "step5_keep", "step6_start", "step6_check", "step7_start")
    assert "Saved as draft v4" in turn(context, "step7_save", {}).parts[0].text  # no draft yet: saved at once
    assert "Saved as draft v4" in turn(context, "step7_save", {}).parts[0].text  # its own draft: no question
    other = Context(says="hi")
    answer = turn(other, "home_use", {"key": KEY, "status": "✏️ Draft v4"})
    assert "I will ask before saving over it" in answer.parts[0].text
    through(other, "step2_start", "step3_start", "step4_start", "step4_keep", "step5_start", "step5_keep", "step6_start", "step6_check", "step7_start")
    agent_tools.put_class("1CSE01", "Maths", "Fri", "P6", other)
    saved = dict(memory_docs.docs)
    asked = turn(other, "step7_save", {})
    assert title(asked) == "Replace the saved draft?" and buttons(asked) == ["step7_start", "step7_over"] and memory_docs.docs == saved
    through(other, "step7_start")
    assert title(turn(other, "step7_publish", {})) == "Replace the saved draft?"
    assert title(turn(other, "step7_over", {})) == "Publish" and memory_docs.docs != saved  # goes on with what they pressed
    assert memory_docs.get("meta/published")["versionNo"] == 3


def test_a_branch_the_draft_only_copied_is_saved_without_asking(screen_on, memory_docs):
    context, _ = copied(memory_docs)
    through(context, "step2_start", "step3_start", "step4_start", "step4_keep", "step5_start", "step5_keep", "step6_start", "step6_check", "step7_start", "step7_save")
    other = Context(says="hi")
    assert "Draft" not in turn(other, "home_use", {"key": KEY.replace("CSE", "ECE"), "status": "✅ Published v3"}).parts[0].text
    through(other, "step2_start", "step3_start", "step4_start", "step4_keep", "step5_start", "step5_keep", "step6_start", "step6_check", "step7_start")
    assert "Saved as draft v4" in turn(other, "step7_save", {}).parts[0].text


def test_the_chat_asks_how_to_start_too(screen_on, memory_docs):
    imported(memory_docs)
    context = Context(says="make CSE year 1 semester 1")
    assert not agent_tools.set_scope("2026-27", 1, 1, ["CSE"], context)["ok"]
    assert title(callbacks.draw_screen(context)) == "New timetable"
    agent_tools.new_timetable(context, "existing", "ece")
    assert [r["branch"] for r in rows(callbacks.draw_screen(context))] == ["ECE"]
    assert agent_tools.new_timetable(context, "fresh")["ok"] and agent_tools.set_scope("2026-27", 1, 1, ["CSE"], context)["ok"]
    assert title(callbacks.draw_screen(context)) == "Step 1 · Sections" and context.state["scope"]["branches"] == ["CSE"]


def test_the_chat_knows_the_data_is_waiting_for_an_ok(screen_on, memory_docs):
    context, _ = copied(memory_docs)
    assert "filled in from CSE, Year 1 (Published v3)" in status_text(context.state) and "waiting for their ok" in status_text(context.state)
    for wanted in ("Step 2 · Time slots", "Step 3 · Empty timetable"):
        assert agent_tools.keep_data(context)["ok"] and title(callbacks.draw_screen(context)) == wanted
    turn(context, "home_open", {"key": KEY})
    assert "NEW timetable" not in status_text(context.state) and not agent_tools.keep_data(context)["ok"]


def test_work_that_is_not_saved_is_warned_about_before_it_is_cleared(screen_on, memory_docs):
    context, _ = copied(memory_docs)
    through(context, "step2_start", "step3_start", "step4_start", "step4_keep")
    asked = turn(context, "home_new", {})
    assert any("Save it as a draft first" in t for t in texts(asked)) and context.state["flow_timetable"]
    assert "warning" in agent_tools.new_timetable(context, "fresh") and context.state["flow_timetable"]


def test_a_saved_timetable_that_is_gone_is_said(screen_on, memory_docs):
    imported(memory_docs)
    for key in ("2026-27|1|1|MECH", "rubbish", None):
        answer = turn(Context(says="hi"), "home_use", {"key": key})
        assert "could not be read" in answer.parts[0].text and title(answer) == "Choose a timetable"


def make_fresh(branch, times=YEAR1, names=("One", "Two")):
    context = Context(says="hi")
    turn(context, "home_fresh", {})
    turn(context, "step1_details", {**DETAILS, "year": "1", "branches": branch})
    turn(context, "step1_sections", {f"count_{branch}": "1", f"students_{branch}": "60"})
    turn(context, "step2_times", boxes(times))
    turn(context, "step4_subjects", subjects(("Maths", "3", "theory"), ("C lab", "2", "lab")))
    turn(context, "step6_start", {})
    text = FACULTY.replace("Teacher One", f"{branch} {names[0]}").replace("Teacher Two", f"{branch} {names[1]}").replace(", CSE,", f", {branch},")
    context.user_content = types.Content(role="user", parts=[types.Part(text="\n".join(text.split("\n")[:4]))])
    assert agent_tools.add_table("faculty", context)["ok"]
    turn(context, "step6_check", {})
    turn(context, "step7_save", {})
    return context


def test_two_fresh_timetables_never_mix_their_teachers_rooms_or_times(screen_on, memory_docs):
    early = [("08:00", "09:00"), ("09:00", "10:00"), ("10:15", "11:15"), ("11:15", "12:15"), ("13:00", "14:00"), ("14:00", "15:00")]
    make_fresh("CSE")
    make_fresh("ECE", early)
    people = dict(memory_docs.list(f"{TERM}/1/faculty"))
    name = lambda branch: {people[t["facultyId"]]["fullName"] for t in memory_docs.get(f"{TERM}/1/sections/1{branch}01")["teaching"]}  # noqa: E731
    assert name("CSE") == {"CSE One", "CSE Two"} and name("ECE") == {"ECE One", "ECE Two"}  # both lists began at T001
    grid = lambda branch: memory_docs.get(f"{TERM}/1/periodGrids/{memory_docs.get(f'{TERM}/1/sections/1{branch}01')['periodGridId']}")  # noqa: E731
    assert grid("CSE")["periods"][0]["start"] == "08:30" and grid("ECE")["periods"][0]["start"] == "08:00" and len(grid("ECE")["periods"]) == 6
    for branch, start in (("CSE", "08:30"), ("ECE", "08:00")):
        again = Context(says="hi")
        turn(again, "home_open", {"key": KEY.replace("CSE", branch)})
        data = data_of(again.state)
        assert min(r["start"] for r in data["time_grid"]) == start and {f["name"] for f in data["faculty"]} == {f"{branch} One", f"{branch} Two"}


def test_an_import_brings_hours_periods_without_a_teacher_and_each_sections_own_subjects(screen_on, memory_docs):
    section = imported(memory_docs)
    memory_docs.set(f"{TERM}/3/subjects/LIB", {"name": "Library", "type": "theory"})
    library = {"day": "FRI", "periods": [7], "start": "15:35", "end": "16:30", "subjectId": "LIB", "rooms": []}
    memory_docs.set(f"{TERM}/3/sections/1CSE01", {**section, "classes": section["classes"] + [library]})
    memory_docs.set(f"{TERM}/3/sections/1CSE02", {**section, "classes": section["classes"][:2]})  # no C programming lab, no library
    context = Context(says="hi")
    turn(context, "home_use", {"key": KEY})
    data = data_of(context.state)
    assert {f["faculty_id"]: (f["theory_hours"], f["lab_hours"]) for f in data["faculty"]} == {"F1": (4, 2), "F2": (0, 2)}
    listed = through(context, "step2_start", "step3_start", "step4_start")
    assert {"1CSE01 · 3 subjects", "1CSE02 · 1 subject"} <= set(texts(listed))
    assert {r["name"]: r["taken"] for r in rows(listed)} == {"Maths": "All sections", "C programming lab": "1CSE01", "Library": "1CSE01"}
    through(context, "step4_keep")
    taken = {code: {c["subjectId"] for c in week["classes"]} for code, week in context.state["flow_timetable"].items()}
    assert taken == {"1CSE01": {"Maths", "C programming lab", "Library"}, "1CSE02": {"Maths"}}
    through(context, "step5_start", "step5_keep", "step6_start")
    through(context, "step6_check")
    assert not context.state["step6_doubts"]  # nobody is asked who teaches the library period


def test_more_sections_than_classrooms_without_student_numbers_asks_for_no_made_up_seats(screen_on, memory_docs):
    section = imported(memory_docs)
    for n in (2, 3, 4, 5, 6):
        memory_docs.set(f"{TERM}/3/sections/1CSE0{n}", section)
    context = Context(says="hi")
    turn(context, "home_use", {"key": KEY})
    answer = through(context, "step2_start", "step3_start", "step4_start", "step4_keep", "step5_start", "step5_keep")
    answer = seats_given(context, answer, "")  # blank again is still blank: nothing moves on
    assert not context.state.get("rooms_ok")
    answer = seats_given(context, answer)
    line = next(t for t in texts(answer) if "no classroom" in t)
    assert re.search(r"add \d more classrooms?\.$", line) and "seats" not in line


def two_cycles(docs):
    """CSE with a Physics section (Maths, Physics) and an Electronics one (Maths, Indian Constitution)."""
    section = imported(docs)
    docs.set(f"{TERM}/3/subjects/PHY", {"name": "Engineering Physics", "type": "theory"})
    docs.set(f"{TERM}/3/subjects/ICN", {"name": "Indian Constitution", "type": "theory"})
    maths = [c for c in section["classes"] if c["subjectId"] == "MAT"]
    own = lambda sid: {"day": "FRI", "periods": [3], "start": "10:45", "end": "11:45", "subjectId": sid, "rooms": []}  # noqa: E731
    for code, sid, cycle in (("1CSE01", "PHY", "physics"), ("1CSE02", "ICN", "electronics")):
        docs.set(f"{TERM}/3/sections/{code}", {**section, "cycle": cycle, "classes": maths + [own(sid)]})
    context = Context(says="hi")
    turn(context, "home_use", {"key": KEY})
    return context


def taken(context):
    """{section: the subjects placed in its week}"""
    return {code: {c["subjectId"] for c in week["classes"]} for code, week in context.state["flow_timetable"].items()}


def subjects_file(tmp_path, *lines):
    """A subjects workbook as the university writes it: a title per branch, then its subjects."""
    import openpyxl
    wb = openpyxl.Workbook()
    wb.active.title = "SUBJECTS"
    wb.active.append(["FIRST YEAR SUBJECTS"])
    for line in lines:
        wb.active.append([line] if isinstance(line, str) else list(line))
        if isinstance(line, str):
            wb.active.append(["SUBJECT CODE", "SUBJECT NAME", "TYPE", "CREDITS", "HOURS PER WEEK"])
    wb.save(tmp_path / "Subjects.xlsx")
    return sheet_parts_of((tmp_path / "Subjects.xlsx").read_bytes(), "Subjects.xlsx")


FILE = ("CSE (P-cycle)", ("26P1", "Maths", "THEORY", 4, 3), ("26P2", "Enginering Physics", "THEORY", 3, 2), ("26P3", "Optics", "THEORY", 3, 1),
        "DAS (E-cycle)", ("26E1", "Indian Constitution", "THEORY", 1, 4), ("26E2", "Data Science", "THEORY", 1, 4))


def test_subjects_are_grouped_by_the_sections_that_take_them(screen_on, memory_docs):
    context = two_cycles(memory_docs)
    listed = through(context, "step2_start", "step3_start", "step4_start")
    assert [(r["name"], r["taken"]) for r in rows(listed)] == [
        ("Maths", "All sections"), ("Engineering Physics", "Physics cycle: 1CSE01"), ("Indian Constitution", "Electronics cycle: 1CSE02")]
    assert {"Physics cycle: 1CSE01 · 2 subjects", "Electronics cycle: 1CSE02 · 2 subjects"} <= set(texts(listed))
    form = turn(context, "step4_change", {})
    ids_ok(a2ui_messages(form))
    headings = [c["text"] for c in comps_of(a2ui_messages(form)) if c["component"] == "Text" and c.get("variant") == "h3"]
    assert headings == ["All sections", "Physics cycle: 1CSE01", "Electronics cycle: 1CSE02"]
    added = turn(context, *press_form(form, "step4_add"))
    body = next(c for c in comps_of(a2ui_messages(added)) if any(str(x).endswith("-g4") for x in c.get("children") or []))["children"]
    assert next(i for i, x in enumerate(body) if x.endswith("-g4")) + 1 == next(i for i, x in enumerate(body) if x.endswith("-row4"))
    name, values = press_form(form, "step4_subjects")
    saved = turn(context, name, {**values, "n2": "Engineering Physic"})  # a corrected name is still the same subject, of the same sections
    assert taken(context) == {"1CSE01": {"Maths", "Engineering Physic"}, "1CSE02": {"Maths", "Indian Constitution"}}
    assert "removed" not in saved.parts[0].text and {r["name"]: r["code"] for r in rows(saved)}["Engineering Physic"] == "PHY"
    assert {r["name"]: r["taken"] for r in rows(saved)}["Indian Constitution"] == "Electronics cycle: 1CSE02"


def test_a_file_with_every_branch_gives_this_branch_its_own_subjects_once(tmp_path, screen_on, memory_docs):
    context = two_cycles(memory_docs)
    through(context, "step2_start", "step3_start", "step4_start")
    context.user_content = types.Content(role="user", parts=subjects_file(tmp_path, *FILE))
    shown = run(callbacks.read_uploads(context))
    assert {(r["row"], r["column"]) for r in rows(shown)} == {
        ("CSE · Maths (theory)", "subject code"), ("CSE · Engineering Physics (theory)", "subject code"),
        ("CSE · Engineering Physics (theory)", "periods per week"), ("CSE · Maths (theory)", "periods per week"),
        ("CSE · Optics (theory)", "new row")}
    assert any("not added again" in t and "Enginering Physics = Engineering Physics" in t for t in texts(shown))
    assert any("subjects of DAS were not used" in t for t in texts(shown))
    turn(context, "change_save", {})
    turn(context, "step4_keep", {})
    assert taken(context) == {"1CSE01": {"Maths", "Engineering Physics", "Optics"}, "1CSE02": {"Maths", "Indian Constitution"}}  # Optics: Physics cycle only


def test_a_file_sent_with_a_button_press_is_read_too(tmp_path, screen_on, memory_docs):
    """Seen live on 13 Dec 2026: the file waiting in the message box went out with "Change", and was dropped without a word."""
    context = two_cycles(memory_docs)
    through(context, "step2_start", "step3_start", "step4_start")
    both = lambda name: types.Content(role="user", parts=list(press(name, {}).parts) + list(subjects_file(tmp_path, *FILE)))  # noqa: E731
    context.user_content = both("step4_change")
    shown = run(callbacks.read_uploads(context))
    assert title(shown) == "Check the change" and "I read Subjects.xlsx" in shown.parts[0].text and "which subjects do" not in shown.parts[0].text
    context.user_content = both("change_save")  # saved first, then the same file has nothing new
    again = run(callbacks.read_uploads(context))
    assert again.parts[0].text.startswith("✅ Saved") and "already in your data" in again.parts[0].text
    context.user_content = both("home_list")
    listed = run(callbacks.read_uploads(context))
    assert title(listed) == title(turn(context, "home_list", {})) and "I did not read Subjects.xlsx here" in listed.parts[0].text


def test_a_subject_renamed_in_the_chat_stays_with_its_sections(screen_on, memory_docs, monkeypatch):
    context = two_cycles(memory_docs)
    through(context, "step2_start", "step3_start", "step4_start")
    monkeypatch.setattr(models, "understand", lambda prompt: json.dumps({"changes": [
        {"sheet": "subjects", "where": {"name": "Indian Constitution"}, "set": {"name": "Civics"}}]}))
    assert agent_tools.change_data("call it Civics", context)["ok"]
    turn(context, "change_save", {})
    turn(context, "step4_keep", {})
    assert taken(context) == {"1CSE01": {"Maths", "Engineering Physics"}, "1CSE02": {"Maths", "Civics"}}


def test_aml_in_a_file_is_the_aiml_branch(tmp_path, screen_on, memory_docs):
    section = imported(memory_docs)
    memory_docs.set(f"{TERM}/3/sections/1AML01", {**section, "programme": "AIML"})
    context = Context(says="hi")
    turn(context, "home_use", {"key": KEY.replace("CSE", "AIML")})
    through(context, "step2_start", "step3_start", "step4_start")
    context.user_content = types.Content(role="user", parts=subjects_file(tmp_path, "AML(E CYCLE)", ("25E1", "Maths", "THEORY", 4, 5)))
    assert ("AIML · Maths (theory)", "5") in {(r["row"], r["new"]) for r in rows(run(callbacks.read_uploads(context)))}


def test_a_file_brings_only_this_branchs_labs_and_rooms(screen_on, memory_docs):
    from timetable_builder.agent.data_change import plan_rows
    context = two_cycles(memory_docs)
    data = data_of(context.state)
    physics = {**data["subjects"][0], "name": "Engineering Physics Lab", "subject_code": "PHYL", "type": "lab", "periods_per_week": 2}
    context.state["inputs"]["data"]["subjects"].append(physics)
    context.state["inputs"]["data"]["sections"] = [r for r in data["sections"] if r["section"] == "1CSE01"]  # the Physics cycle only
    context.state["inputs"]["data"]["labs"] = [{"lab_name": "Engineering Physics Lab", "short_name": "Engineering Physics Lab", "programme": "CSE", "rooms": ["L1", "L2"]}]
    lab = lambda name, rooms, **more: {"lab_name": f"{name} LAB", "short_name": name, "rooms": rooms, **more}  # noqa: E731
    result = plan_rows(context.state, {
        "subjects": [], "labs": [lab("PHYL", ["L2"], cycle="Physics"), lab("PHYL", ["L9"], programme="CSE", cycle="Physics"),
                                 lab("BECL", ["L5"], cycle="Electronics"), lab("PHYL", ["L7"], programme="DAS")],
        "rooms": [{"room": "B1", "type": "classroom", "department": "DAS"}, {"room": "C1", "type": "classroom", "department": "CSE"},
                  {"room": "S1", "type": "lab", "department": "Science and Humanities"}]}, "Rooms.xlsx")
    assert [(r["row"], r["column"], r["now"], r["new"]) for r in result["rows"]] == [
        ("CSE · Engineering Physics Lab", "rooms", "L1, L2", "L2, L9"), ("C1", "new row", "", "added"), ("S1", "new row", "", "added")]
    assert any(p.startswith("labs of DAS, the Electronics cycle were not used") for p in result["problems"])
    assert any(p.startswith("rooms of DAS were not used") for p in result["problems"])
