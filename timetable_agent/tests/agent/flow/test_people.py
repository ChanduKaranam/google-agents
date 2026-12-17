"""The other saved timetables: every teacher's use in one table, a teacher found by name, and nobody in two places across branches."""
import pytest

pytest.importorskip("google.adk")

from google.genai import types  # noqa: E402

from timetable_builder.agent import callbacks  # noqa: E402
from timetable_builder.agent import tools as agent_tools  # noqa: E402
from timetable_builder.storage import docs as docs_module  # noqa: E402

from support.agent import Context, a2ui_messages  # noqa: E402
from support.flow import DETAILS, YEAR1, boxes, comps_of, decision_rows, ids_ok, press_form, subjects, turn  # noqa: E402
from flow.test_home import say, title  # noqa: E402
from flow.test_step7 import TERM, built, checks, imported, opened, pills, texts  # noqa: E402

HEAD = "Here is the faculty:\nFaculty ID, Name, Department, Designation, Theory subjects, Lab subjects, Theory hours, Lab hours\n"


def table(answer):
    ids_ok(a2ui_messages(answer))
    return next(c for c in comps_of(a2ui_messages(answer)) if c["component"] == "DataTable")


def asked(context, **wanted):
    done = agent_tools.show_teachers(context, **wanted)
    return done, callbacks.draw_screen(context) if done["ok"] else None


def saved_cse(docs):
    """CSE, year 1, built in the chat and saved as a draft: T001 Teacher One (Maths, 3 periods), T002 Teacher Two (C lab, 2)."""
    context = built("CSE")
    assert "Could not" not in turn(context, "step7_save", {}).parts[0].text
    return {(c["day"], n) for c in context.state["teacher_timetable"]["1CSE01"]["classes"] for n in c["periods"]}


def ece(faculty, start="step6_check", more=()):
    """ECE of the same year, started fresh later, with this faculty text pasted in step 6."""
    context = Context(says="hi")
    context.state["start"] = {"mode": "fresh"}
    turn(context, "step1_details", {**DETAILS, "year": "1", "branches": "ECE"})
    turn(context, "step1_sections", {"count_ECE": "1", "students_ECE": "60"})
    turn(context, "step2_times", boxes(YEAR1))
    turn(context, "step4_subjects", subjects(("Maths", "3", "theory"), ("C lab", "2", "lab"), *more))
    turn(context, "step6_start", {})
    context.user_content = types.Content(role="user", parts=[types.Part(text=HEAD + faculty)])
    assert agent_tools.add_table("faculty", context)["ok"]
    callbacks.draw_screen(context)
    return context, turn(context, start, {})


def when(context, section, teacher):
    week = context.state["teacher_timetable"][section]
    mine = {t["subjectId"] for t in week["teaching"] if t["facultyId"] == teacher}
    return {(c["day"], n) for c in week["classes"] if c["subjectId"] in mine for n in c["periods"]}


def people(context):
    return {f["name"]: f for f in context.state["inputs"]["data"]["faculty"]}


# --- the table ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("words", ["give me faculty list and their usage counts", "who teaches in both CSE and ECE?", "which labs are free on Tuesday?",
                                   "show the teachers of the CSE timetable", "how many periods does Sample One teach"])
def test_a_question_in_a_new_chat_is_for_the_model_not_the_list(screen_on, memory_docs, words):
    imported(memory_docs)
    context = Context()
    assert say(context, words) is None and context.state["home"]


@pytest.mark.parametrize("words, shown", [("create a new timetable with these teachers", "New timetable"), ("show me the CSE timetable", "Timetables"),
                                          ("hello", "Timetables"), ("which timetables are saved?", "Timetables")])
def test_other_first_messages_still_open_their_screen(screen_on, memory_docs, words, shown):
    imported(memory_docs)
    assert title(say(Context(), words)) == shown


def test_the_faculty_list_shows_where_everyone_teaches_and_how_much(screen_on, memory_docs):
    imported(memory_docs)
    done, answer = asked(Context())
    assert done["count"] == 2 and title(answer) == "Teachers"
    assert answer.parts[0].text.endswith("2 teachers, most periods first. Sample One (8), Sample Two (4).")
    found = {r["name"]: r for r in table(answer)["rows"]}
    assert found["Sample One"] == {"id": "F1", "name": "Sample One", "department": "CSE", "where": "CSE Year 1 (1), ECE Year 1 (1)",
                                   "subjects": "C programming lab, Maths", "theory": "4", "lab": "4", "week": "35", "total": "8"}
    assert found["Sample Two"]["total"] == "4"  # one batch's lab, in each branch
    assert [r["name"] for r in table(answer)["rows"]] == ["Sample One", "Sample Two"]  # the busiest first
    assert [c["header"] for c in table(answer)["columns"]][-2:] == ["Total periods", "Occupied periods"]
    assert [t for t in texts(answer) if "2026-27" in t] == ["Occupied periods are counted from all the saved timetables of 2026-27. Total periods are the periods in a week: Year 1 has 35."]


def test_total_periods_are_those_of_the_longest_week_they_teach_in(screen_on, memory_docs):
    imported(memory_docs)
    grid = memory_docs.get(f"{TERM}/3/periodGrids/first-year")
    memory_docs.set(f"{TERM}/3/periodGrids/second-year", {**grid, "years": [2], "days": grid["days"] + ["SAT"]})
    memory_docs.set(f"{TERM}/3/sections/3CSE01", {"programme": "CSE", "year": 2, "semester": 3, "teaching": [{"subjectId": "MAT", "facultyId": "F2"}], "classes": [
        {"day": "SAT", "periods": [1], "start": "08:30", "end": "09:30", "subjectId": "MAT", "rooms": []}]})
    answer = asked(Context())[1]
    assert {r["id"]: r["week"] for r in table(answer)["rows"]} == {"F1": "35", "F2": "42"}  # F2 teaches in both years
    assert any(t.endswith("Year 1 has 35, Year 2 has 42.") for t in texts(answer))


def test_meetings_are_not_shown_as_subjects_and_nobody_is_said_to_have_no_classes(screen_on, memory_docs):
    section = imported(memory_docs)
    memory_docs.set(f"{TERM}/3/subjects/CAM", {"name": "Class Advisor Meeting", "type": "activity"})
    advisors = [f"F{n}" for n in range(3, 10)]
    for fid in advisors:
        memory_docs.set(f"{TERM}/3/faculty/{fid}", {"fullName": f"Advisor {fid}"})
    memory_docs.set(f"{TERM}/3/sections/1CSE01", {**section, "teaching": section["teaching"] + [{"subjectId": "CAM", "batch": "", "facultyId": f} for f in advisors + ["F1"]],
                    "classes": section["classes"] + [{"day": "FRI", "periods": [1], "start": "08:30", "end": "09:30", "subjectId": "CAM", "rooms": []}]})
    done, answer = asked(Context(), order="fewest")
    assert not any("Meeting" in r["subjects"] for r in table(answer)["rows"])
    assert "7 of them have no teaching periods (for example, only meetings)." in answer.parts[0].text and "no classes" not in answer.parts[0].text
    assert done["count"] == 9 and len(done["teachers"]) == 5  # the table has the rest


def test_teachers_by_branch_year_name_and_the_fewest(screen_on, memory_docs):
    imported(memory_docs)
    ece_only = memory_docs.get(f"{TERM}/3/sections/1ECE01")
    memory_docs.set(f"{TERM}/3/sections/1ECE01", {**ece_only, "teaching": [t for t in ece_only["teaching"] if t["facultyId"] == "F1"]})
    names = lambda **w: [t["name"] for t in asked(Context(), **w)[0]["teachers"]]  # noqa: E731
    assert names(branches=["cse", "ECE"]) == ["Sample One"] and names(branches=["CSE"]) == ["Sample One", "Sample Two"]
    assert names(order="fewest") == ["Sample Two", "Sample One"] and names(name="two") == ["Sample Two"] and names(name="maths") == ["Sample One"]
    assert names(year=2) == []
    assert "No saved timetable for MECH" in agent_tools.show_teachers(Context(), branches=["MECH"])["error"]


def test_the_branch_menu_and_the_way_back(screen_on, memory_docs):
    imported(memory_docs)
    context = Context()
    home = say(context, "hi")
    assert "home_teachers" in [c["action"]["event"]["name"] for c in comps_of(a2ui_messages(home)) if c["component"] == "MaterialButton"]
    all_of_them = turn(context, "home_teachers", {})
    menu = next(c for c in comps_of(a2ui_messages(all_of_them)) if c["component"] == "MaterialMenu")
    assert [o["value"] for o in menu["options"]] == ["all", "CSE", "ECE"] and len(table(turn(context, "home_teachers", {"branch": "all"}))["rows"]) == 2
    assert next(c["label"] for c in comps_of(a2ui_messages(turn(context, "home_teachers", {"branch": "ECE"}))) if c["component"] == "MaterialMenu") == "Branch: ECE"
    assert title(turn(context, "home_list", {})) == "Timetables"
    working = built("CSE")
    asked(working)
    assert working.state["step"] == 6 and "Step 6" in turn(working, "home_back", {}).parts[0].text


def test_with_nothing_saved_or_no_database_it_says_so(screen_on, memory_docs, monkeypatch):
    assert not agent_tools.show_teachers(Context())["ok"]
    monkeypatch.setattr(docs_module, "_OPEN", None)
    assert "cannot be reached" in agent_tools.show_teachers(Context())["error"] and not agent_tools.free_rooms("Mon", Context())["ok"]


def test_free_rooms_at_a_time_over_every_branch(screen_on, memory_docs):
    imported(memory_docs)
    for name, kind in (("A901", "classroom"), ("A904", "classroom"), ("L1", "lab"), ("L2", "lab")):
        memory_docs.set(f"{TERM}/3/rooms/{name}", {"type": kind})
    free = lambda *a, **k: agent_tools.free_rooms(*a, Context(), **k)  # noqa: E731
    assert free("Monday", period="P1")["free"] == ["A904", "L1", "L2"] and free("Monday", period="P1")["when"] == "Mon 08:30 to 09:30"
    assert free("wed", period="10:45", kind="lab")["free"] == [] and free("wed", period="P1", kind="lab")["free"] == ["L1", "L2"]
    assert free("Mon", period="10:31")["when"] == "Mon 10:31"  # the break
    assert free("Mon")["free"] == ["A904", "L1", "L2"]  # A901 is used on Monday
    assert "no period" in free("Mon", period="P9")["error"] and "which day" in free("someday")["error"]


# --- CSE is saved, ECE comes later --------------------------------------------------------------------------------------------

def test_a_cse_teacher_named_in_ece_is_the_same_person_and_never_in_two_places(screen_on, memory_docs):
    saved_cse(memory_docs)
    # the list numbers its teachers from T001: the ID says nothing, the name does
    context, answer = ece("T1, Dr. Teacher Two, , , , C lab, , 12\nT2, Teacher One, , , Maths, , 12,\n")
    assert people(context)["Teacher One"]["faculty_id"] == "T001" and people(context)["Teacher Two"]["faculty_id"] == "T002"
    book = {t: {(c["day"], n) for c in memory_docs_classes(memory_docs, "1CSE01", sid) for n in c["periods"]} for t, sid in (("T001", "MATHS"), ("T002", "C-LAB"))}
    for teacher, cse in book.items():
        mine = when(context, "1ECE01", teacher)
        assert mine and not mine & cse
    assert "Every class has a teacher" in answer.parts[0].text
    final = turn(context, "step7_start", {})
    assert pills(final)[1] == "No clashes"
    turn(context, "step7_save", {})
    assert {t["facultyId"] for t in memory_docs.get(f"{TERM}/1/sections/1ECE01")["teaching"]} == {"T001", "T002"}
    assert sorted((i, d["fullName"]) for i, d in memory_docs.list(f"{TERM}/1/faculty")) == [  # nobody is there twice
        ("T001", "Teacher One"), ("T002", "Teacher Two"), ("T003", "Teacher Three"), ("T004", "Teacher Four")]


def memory_docs_classes(docs, section, sid):
    days = {"MON": "Mon", "TUE": "Tue", "WED": "Wed", "THU": "Thu", "FRI": "Fri"}
    return [{**c, "day": days[c["day"]]} for c in docs.get(f"{TERM}/1/sections/{section}")["classes"] if c["subjectId"] == sid]


def test_only_a_name_brings_their_subjects_and_saved_hours_and_the_hours_used_in_cse_are_counted(screen_on, memory_docs):
    saved_cse(memory_docs)
    context, answer = ece("T1, Teacher One, , , , , , \nT2, Teacher Two, , , , , ,\n", "step6_start")
    one = people(context)["Teacher One"]
    assert (one["department"], one["theory_subjects"], one["theory_hours"]) == ("CSE", ["Maths"], 12)
    row = next(r for r in table(answer)["rows"] if r["id"] == "T001")
    assert row["away"] == "3 (CSE Year 1)" and any("already teach in other saved timetables" in t for t in texts(answer))
    doc = memory_docs.get(f"{TERM}/1/faculty/T001")
    memory_docs.set(f"{TERM}/1/faculty/T001", {**doc, "theoryHours": 5})  # 3 of the 5 are used in CSE: Maths needs 3 more
    context, answer = ece("T1, Teacher One, , , , , , \nT2, Teacher Two, , , , , ,\n")
    assert "Maths has no teacher in 1ECE01" in answer.parts[0].text and "have used" in answer.parts[0].text or "has used" in answer.parts[0].text


def test_hours_nobody_gave_are_asked_for_and_not_called_used_up(screen_on, memory_docs):
    saved_cse(memory_docs)
    doc = memory_docs.get(f"{TERM}/1/faculty/T001")
    memory_docs.set(f"{TERM}/1/faculty/T001", {k: v for k, v in doc.items() if k != "theoryHours"})
    context, listed = ece("T1, Teacher One, , , , , ,\nT2, Teacher Two, , , , , ,\n", "step6_start")
    assert any("Weekly theory hours are not given for Teacher One (T001)" in t and "T001 has 19 theory hours" in t and "all their timetables together" in t for t in texts(listed))
    assert "weekly theory hours of its teachers are not given" in turn(context, "step6_check", {}).parts[0].text
    assert agent_tools.give_teacher("Maths", "T001", context, hours=12)["ok"]
    answer = callbacks.draw_screen(context)
    assert "Every class has a teacher" in turn(context, "step6_check", {}).parts[0].text and not any("not given for" in t for t in texts(answer))


def test_the_missing_hours_are_named_and_giving_one_kind_leaves_the_other(screen_on, memory_docs, monkeypatch):
    import json
    from timetable_builder.agent import models
    saved_cse(memory_docs)
    context, listed = ece("T9, Brand Newperson, , , Maths, C lab, , \n", "step6_start")
    fid = people(context)["Brand Newperson"]["faculty_id"]
    warns = lambda a: [t for t in texts(a) if "Weekly" in t and "hours are not given" in t]  # noqa: E731
    assert len(warns(listed)) == 2 and any("Weekly theory hours are not given for Brand Newperson" in t and f"{fid} has 16 theory hours" in t for t in warns(listed))
    assert any("Weekly lab hours are not given for Brand Newperson" in t and "no lab classes" in t and f"{fid} has 16 lab hours" in t for t in warns(listed))
    monkeypatch.setattr(models, "understand", lambda prompt: json.dumps(
        {"changes": [{"sheet": "faculty", "where": {"faculty_id": fid}, "set": {"theory_hours": 25}}], "unclear": ""}))
    assert agent_tools.change_data(f"{fid} has 25 theory hours", context)["ok"]
    after = turn(context, "change_save", {})
    left = warns(after)
    assert len(left) == 1 and "lab hours are not given" in left[0] and "theory hours are not given" not in left[0]  # only the lab hours are still missing
    monkeypatch.setattr(models, "understand", lambda prompt: json.dumps(
        {"changes": [{"sheet": "faculty", "where": {"faculty_id": fid}, "set": {"lab_hours": 8}}], "unclear": ""}))
    assert agent_tools.change_data(f"{fid} has 8 lab hours", context)["ok"]
    assert warns(turn(context, "change_save", {})) == []


SUBJECT_HOURS = "T1, Teacher A, , , Maths, , 12, \nT2, Teacher B, , , Maths, C lab, 12, 8\nT3, Teacher C, , , , C lab, , 4\n"


def hours_of(context):
    return {n: (f.get("theory_hours"), f.get("lab_hours")) for n, f in people(context).items() if n.startswith("Teacher ")}


def test_hours_for_every_teacher_of_a_subject_are_shown_and_saved_on_save(screen_on, memory_docs):
    saved_cse(memory_docs)
    context, _ = ece(SUBJECT_HOURS, "step6_start")
    before = hours_of(context)
    done = agent_tools.set_subject_hours("Maths", 25, context)
    assert done == {"ok": True, "changes": 2, "teachers": 2, "problems": [], "unclear": ""}
    assert hours_of(context) == before  # nothing is saved until Save changes
    panel = callbacks.draw_screen(context)
    rows = next(c for c in comps_of(a2ui_messages(panel)) if c["component"] == "DataTable")["rows"]
    assert sorted((r["row"], r["column"], r["new"]) for r in rows)[0][1:] == ("theory hours", "25") and len(rows) == 2
    turn(context, "change_save", {})
    assert hours_of(context) == {"Teacher A": (25, before["Teacher A"][1]), "Teacher B": (25, 8), "Teacher C": before["Teacher C"]}


def test_lab_hours_are_set_for_the_teachers_of_a_lab(screen_on, memory_docs):
    saved_cse(memory_docs)
    context, _ = ece(SUBJECT_HOURS, "step6_start")
    assert agent_tools.set_subject_hours("C lab", 10, context)["teachers"] == 2
    turn(context, "change_save", {})
    now = hours_of(context)
    assert now["Teacher B"][1] == 10 and now["Teacher C"][1] == 10 and now["Teacher A"][1] != 10 and now["Teacher B"][0] == 12


def test_hours_can_be_added_on_top_of_what_teachers_have(screen_on, memory_docs):
    saved_cse(memory_docs)
    context, _ = ece(SUBJECT_HOURS, "step6_start")
    assert agent_tools.set_subject_hours("maths", 5, context, more=True)["changes"] == 2
    turn(context, "change_save", {})
    assert hours_of(context)["Teacher A"][0] == 17 and hours_of(context)["Teacher B"][0] == 17


def test_a_part_of_a_subject_name_finds_it(screen_on, memory_docs):
    saved_cse(memory_docs)
    context, _ = ece(SUBJECT_HOURS, "step6_start")
    assert agent_tools.set_subject_hours("Math", 25, context)["teachers"] == 2


def test_a_subject_that_is_not_there_is_said_with_the_ones_that_are(screen_on, memory_docs):
    saved_cse(memory_docs)
    context, _ = ece(SUBJECT_HOURS, "step6_start")
    done = agent_tools.set_subject_hours("Physics", 25, context)
    assert not done["ok"] and "Maths" in done["error"] and "C lab" in done["error"]
    assert not agent_tools.set_subject_hours("Maths", -3, context)["ok"]


def test_hours_that_are_already_so_change_nothing(screen_on, memory_docs):
    saved_cse(memory_docs)
    context, _ = ece(SUBJECT_HOURS, "step6_start")
    done = agent_tools.set_subject_hours("Maths", 12, context)
    assert not done["ok"] and "already" in done["unclear"] and not context.state.get("pending_change")


def test_a_name_typed_in_the_form_or_the_chat_finds_the_saved_teacher(screen_on, memory_docs):
    saved_cse(memory_docs)
    context, _ = ece("T1, Someone New, , , , C lab, , 12\n", "step6_start")
    form = turn(context, "step6_edit", {})
    name, values = press_form(form, "step6_save")
    turn(context, name, {**values, "n2": "Teacher One", "ts2": "Maths", "th2": "12"})
    assert people(context)["Teacher One"]["faculty_id"] == "T001"
    other, _ = ece("T1, Someone New, , , , C lab, , 12\n", "step6_start")
    assert agent_tools.give_teacher("Maths", "Teacher One", other)["ok"]  # not in this list at all
    assert people(other)["Teacher One"]["faculty_id"] == "T001" and people(other)["Teacher One"]["theory_hours"] == 12


def test_an_id_cse_uses_for_someone_else_is_changed_at_once(screen_on, memory_docs):
    saved_cse(memory_docs)
    context, _ = ece("T1, Brand New, ECE, , Maths, , 12,\nT2, Second New, ECE, , , C lab, , 12\n")
    assert {people(context)[n]["faculty_id"] for n in ("Brand New", "Second New")} & {"T001", "T002"} == set()


def test_one_teacher_found_and_one_new_under_the_same_numbers_stay_two_people(screen_on, memory_docs):
    saved_cse(memory_docs)
    context, _ = ece("T1, Teacher Two, , , , C lab, , 12\nT2, Brand New, ECE, , Maths, , 12,\n")
    assert people(context)["Teacher Two"]["faculty_id"] == "T002"
    assert people(context)["Brand New"]["faculty_id"] not in ("T001", "T002", "T003", "T004") and people(context)["Brand New"]["department"] == "ECE"


def test_another_department_or_a_close_spelling_is_asked_and_either_answer_works(screen_on, memory_docs):
    saved_cse(memory_docs)
    context, answer = ece("T1, Teacher One, Physics, , Maths, , 12,\nT2, Teacher Tow, , , , C lab, , 12\n", "step6_start")
    rows = decision_rows(answer)
    assert len(rows) == 2 and not [t for t in texts(answer) if t.startswith("❓ Is")]
    assert "Teacher One" in rows[0][0] and "T001, CSE Year 1" in rows[0][0] and "Teacher Two (T002" in rows[1][0]
    assert rows[0][1]["component"] == "MaterialSelect" and rows[0][2] == ["same:T001", "new"] and rows[0][3] == "same:T001"
    assert rows[1][2] == ["same:T002", "new"] and "Apply fixes" in texts(answer)
    assert people(context)["Teacher One"]["faculty_id"] not in ("T001", "T002")
    done = turn(context, "step6_answer", {"count": "2", "a1": "new", "a2": "same:T002"})
    assert not decision_rows(done) and "step6_answer" not in str([c for c in comps_of(a2ui_messages(done)) if c["component"] == "Button"])
    assert people(context)["Teacher Two"]["faculty_id"] == "T002" and people(context)["Teacher One"]["faculty_id"] != "T001"
    assert not agent_tools.same_teacher("Teacher One", context, saved_id="F999")["ok"]


def test_the_chat_can_still_answer_the_saved_teacher_questions(screen_on, memory_docs):
    saved_cse(memory_docs)
    context, _ = ece("T1, Teacher One, Physics, , Maths, , 12,\nT2, Teacher Tow, , , , C lab, , 12\n", "step6_start")
    assert agent_tools.same_teacher("Teacher Tow", context, saved_id="t002")["ok"]
    assert agent_tools.same_teacher("Teacher One", context)["ok"]  # a new person
    assert not decision_rows(callbacks.draw_screen(context))


def test_a_saved_teacher_answer_that_is_not_one_of_the_choices_is_refused_and_asked_again(screen_on, memory_docs):
    saved_cse(memory_docs)
    context, _ = ece("T1, Teacher One, Physics, , Maths, , 12,\nT2, Teacher Tow, , , , C lab, , 12\n", "step6_start")
    wrong = turn(context, "step6_answer", {"count": "2", "a1": "same:F999", "a2": "same:T002"})
    assert len(decision_rows(wrong)) == 1 and "F999 is not one of the choices" in wrong.parts[0].text and "Teacher Two is the saved teacher T002" in wrong.parts[0].text
    assert people(context)["Teacher Two"]["faculty_id"] == "T002"


def test_two_saved_teachers_to_pick_from_are_one_dropdown_and_the_choice_is_kept(screen_on, memory_docs):
    imported(memory_docs)
    memory_docs.set(f"{TERM}/3/faculty/F2", {"fullName": "Mr. Sample One", "department": "ECE"})
    context, answer = ece("T1, Sample One, , , Maths, C lab, 12, 12\n", "step6_start")
    [(question, _, values, shown)] = decision_rows(answer)
    assert values[:2] == ["same:F1", "same:F2"] and values[-1] == "new" and "F1" in question and "F2" in question
    turn(context, "step6_answer", {"count": "1", "a1": "same:F2"})
    assert "F2" in {f["faculty_id"] for f in people(context).values()} and "F1" not in {f["faculty_id"] for f in people(context).values()}


def test_the_saved_teacher_questions_come_before_the_problems_in_the_check(screen_on, memory_docs):
    saved_cse(memory_docs)
    context, answer = ece("T2, Teacher Tow, , , , C lab, , 12\n")
    rows = decision_rows(answer)
    assert len(rows) == 2 and "saved teacher" in rows[0][0] and "nobody in the faculty file teaches it" in rows[1][0]
    assert rows[0][2] == ["same:T002", "new"] and rows[1][2][-1] == "skip" and rows[1][3] == rows[1][2][0]
    fixed = turn(context, "step6_answer", {"count": "2", "a1": "same:T002", "a2": "use:T001"})  # the answers go to the right rows
    assert people(context)["Teacher Two"]["faculty_id"] == "T002" and "Teacher Two is the saved teacher T002" in fixed.parts[0].text
    assert not decision_rows(fixed) and "T001" in fixed.parts[0].text


def test_every_decision_is_part_of_the_panel_in_the_list_and_in_the_check(screen_on, memory_docs):
    saved_cse(memory_docs)
    for start in ("step6_start", "step6_check"):
        _, answer = ece("T2, Teacher Tow, , , , C lab, , 12\n", start)
        comps = ids_ok(a2ui_messages(answer))
        reached, todo = set(), ["root"]
        while todo:
            cid = todo.pop()
            reached.add(cid)
            todo += [r for r in ([comps[cid]["child"]] if "child" in comps[cid] else []) + list(comps[cid].get("children") or []) if r not in reached]
        assert {"flow-1-q1", "flow-1-a1", "flow-1-save"} <= reached, start


def test_the_other_timetables_line_is_only_a_warning_when_they_could_not_be_read(monkeypatch):
    from timetable_builder.agent.steps import people
    monkeypatch.setattr(people, "others", lambda state, published=False: None)
    monkeypatch.setattr(people, "reachable", lambda state: False)
    assert people.checked_line({}) == [people.NOT_CHECKED]
    monkeypatch.setattr(people, "reachable", lambda state: True)
    assert people.checked_line({}) == []
    monkeypatch.setattr(people, "others", lambda state, published=False: {"weeks": {"a": 1}})
    monkeypatch.setattr(people, "reachable", lambda state: False)
    assert people.checked_line({}) == []


def test_several_answers_at_once_are_all_applied(screen_on, memory_docs):
    saved_cse(memory_docs)
    context, answer = ece("T1, Teacher One, Physics, , Maths, , 12,\nT2, Teacher Tow, , , , C lab, , 12\n", "step6_start")
    assert len(decision_rows(answer)) == 2
    done = agent_tools.same_teachers([{"name": "Teacher Tow", "saved_id": "t002"}, {"name": "Teacher One", "saved_id": ""}], context)
    assert done["ok"] and len(done["saved"]) == 2 and not done["failed"] and done["still_asked"] == 0
    assert not decision_rows(callbacks.draw_screen(context))
    assert people(context)["Teacher Two"]["faculty_id"] == "T002" and people(context)["Teacher One"]["faculty_id"] not in ("T001", "T002")


def test_one_wrong_answer_among_several_does_not_stop_the_others(screen_on, memory_docs):
    saved_cse(memory_docs)
    context, _ = ece("T1, Teacher One, Physics, , Maths, , 12,\nT2, Teacher Tow, , , , C lab, , 12\n", "step6_start")
    done = agent_tools.same_teachers([{"name": "Teacher One", "saved_id": "F999"}, {"name": "Teacher Tow", "saved_id": "T002"},
                                      {"name": "Nobody Here", "saved_id": ""}], context)
    assert len(done["saved"]) == 1 and len(done["failed"]) == 2 and done["still_asked"] == 1
    assert people(context)["Teacher Two"]["faculty_id"] == "T002"


def test_all_of_them_accepts_every_question_that_has_one_saved_teacher(screen_on, memory_docs):
    saved_cse(memory_docs)
    context, _ = ece("T1, Teacher One, Physics, , Maths, , 12,\nT2, Teacher Tow, , , , C lab, , 12\n", "step6_start")
    done = agent_tools.same_teachers([], context, all_saved=True)
    assert done["ok"] and len(done["saved"]) == 2 and done["still_asked"] == 0
    assert people(context)["Teacher One"]["faculty_id"] == "T001" and people(context)["Teacher Two"]["faculty_id"] == "T002"
    assert not decision_rows(callbacks.draw_screen(context))


def test_all_of_them_still_asks_where_two_saved_teachers_could_be_meant(screen_on, memory_docs):
    imported(memory_docs)
    memory_docs.set(f"{TERM}/3/faculty/F2", {"fullName": "Mr. Sample One", "department": "ECE"})
    context, _ = ece("T1, Sample One, , , Maths, C lab, 12, 12\nT2, Teacher Tow, , , , C lab, , 12\n", "step6_start")
    done = agent_tools.same_teachers([], context, all_saved=True)
    assert done["still_asked"] == 1 and any("F1" in r[0] and "F2" in r[0] for r in decision_rows(callbacks.draw_screen(context)))


def test_the_several_answers_tool_works_only_in_step_6(screen_on, memory_docs):
    context = Context(says="hi")
    assert not agent_tools.same_teachers([], context, all_saved=True)["ok"]


def test_two_saved_teachers_with_one_name_are_asked_about(screen_on, memory_docs):
    imported(memory_docs)
    memory_docs.set(f"{TERM}/3/faculty/F2", {"fullName": "Mr. Sample One", "department": "ECE"})
    context, answer = ece("T1, Sample One, , , Maths, C lab, 12, 12\n", "step6_start")
    assert any("F1" in r[0] and "F2" in r[0] for r in decision_rows(answer))


def test_rooms_another_branch_uses_are_left_free(screen_on, memory_docs):
    """CSE has the only classroom that fits and a lab at some times; ECE gets another room then."""
    imported(memory_docs)
    context = Context(says="hi")
    context.state["start"] = {"mode": "fresh"}
    turn(context, "step1_details", {**DETAILS, "year": "1", "branches": "AIML"})
    turn(context, "step1_sections", {"count_AIML": "1", "students_AIML": "60"})
    turn(context, "step2_times", boxes(YEAR1))
    data = context.state["inputs"]["data"]
    data["rooms"] = [{"room": "A901", "type": "classroom", "seats": 60}, {"room": "A 904", "type": "classroom", "seats": 60},
                     {"room": "L1", "type": "lab", "seats": 60}, {"room": "L3", "type": "lab", "seats": 60}]
    data["labs"] = [{"lab_name": "C lab", "programme": "AIML", "rooms": ["L1", "L3"]}]
    context.state["inputs"] = {**context.state["inputs"], "data": data}
    turn(context, "step4_subjects", subjects(*[(f"Theory {i}", "5", "theory") for i in range(1, 7)], ("C lab", "2", "lab")))
    context.state["rooms_ok"] = True
    from timetable_builder.agent.steps.step5 import step5_result, with_rooms
    answer = step5_result(context.state)
    week = with_rooms(context.state)["1AIML01"]["classes"]
    at = {(r["roomId"], c["day"], n) for c in week for r in c["rooms"] for n in c["periods"]}
    cse = {("A901", "Mon", 1), ("A 904", "Tue", 1), ("L1", "Wed", 3), ("L1", "Wed", 4), ("A901", "Mon", 7), ("A 904", "Tue", 7), ("L1", "Wed", 6), ("L1", "Wed", 7)}
    assert not at & cse and all(c["rooms"] for c in week)
    assert {r["roomId"] for c in week if c["type"] == "theory" for r in c["rooms"]} == {"A901", "A 904"}  # its own, and the other one just then
    assert not any("kept free of the other saved timetables" in t for t in texts(answer)) and not any("is used by" in t for t in texts(answer))
    data["rooms"] = [r for r in data["rooms"] if r["room"] != "A 904"]  # no other classroom: said now, not only in step 7
    context.state["inputs"] = {**context.state["inputs"], "data": data}
    lines = texts(step5_result(context.state))
    assert any("Room A901 is used by 1AIML01 and 1CSE01 at the same time (Mon P1)" in t and "add a room" in t for t in lines)


def test_another_years_class_is_compared_by_clock_time(screen_on, memory_docs):
    from timetable_builder.storage import term_use
    imported(memory_docs)
    second = {"programme": "CSE", "year": 2, "semester": 3, "teaching": [{"subjectId": "MAT", "facultyId": "F1"}],
              "classes": [{"day": "FRI", "periods": [1], "start": "09:00", "end": "10:00", "subjectId": "MAT", "rooms": [{"roomId": "A901"}]}]}
    memory_docs.set(f"{TERM}/3/sections/3CSE01", second)
    scope = {"academic_year": "2026-27", "year": 1, "semester": 1, "branches": ["CSE", "ECE"]}
    grid = [{"period": f"P{i}", "start": s, "end": e, "working_days": "Mon-Fri"} for i, (s, e) in enumerate(YEAR1, 1)]
    found = term_use.others(term_use.read(memory_docs, scope), scope, grid)
    assert found["teachers"] == {("F1", "Fri", 1), ("F1", "Fri", 2)} and found["rooms"] == {("A901", "Fri", 1), ("A901", "Fri", 2)}
    assert found["load"] == {"F1": {"theory": 1, "lab": 0}}
    memory_docs.set(f"{TERM}/3/faculty/F1", {"fullName": "The whole department", "kind": "group"})  # not one person
    assert term_use.others(term_use.read(memory_docs, scope), scope, grid)["teachers"] == set()


# --- an opened timetable ------------------------------------------------------------------------------------------------------

def test_a_move_onto_a_time_the_teacher_is_in_another_branch_is_a_clash_and_stops_publishing(screen_on, memory_docs):
    context, _ = opened(memory_docs)
    done = agent_tools.put_class("1CSE01", "Maths", "Tue", "P7", context, from_day="Mon")  # F1 teaches 1ECE01 then
    line = "Sample One is in 1CSE01 and 1ECE01 at the same time (Tue P7)"
    assert done["ok"] and line in " ".join(done["broken"]).replace("1CSE01, 1ECE01", "1CSE01 and 1ECE01")
    assert done["free_times"] and "Tue P7" not in done["free_times"]
    answer = callbacks.draw_screen(context)
    assert "clash" in pills(answer)[1] and any(kind == "Clash" for kind, _ in checks(answer))
    turn(context, "step7_save", {})  # saved in the draft it is still a new clash
    assert "must be fixed before publishing" in turn(context, "step7_start", {}).parts[0].text


def test_a_clash_the_published_timetable_already_has_is_said_but_does_not_stop_publishing(screen_on, memory_docs):
    imported(memory_docs)
    code = f"{TERM}/3/sections/1ECE01"
    doc = memory_docs.get(code)
    memory_docs.set(code, {**doc, "classes": [{**doc["classes"][0], "periods": [1], "start": "08:30", "end": "09:30", "rooms": [{"roomId": "A950"}]}]})
    context = Context(says="hi")
    answer = turn(context, "home_open", {"key": "2026-27|1|1|CSE"})
    assert pills(answer)[1:3] == ["No clashes", "1 to check"]
    assert "The published timetable already has this clash" in str(checks(answer)) and "1ECE01" in str(checks(answer))


def test_the_other_timetables_out_of_reach_is_said(screen_on, memory_docs, monkeypatch):
    context, _ = opened(memory_docs)
    monkeypatch.setattr(docs_module, "_OPEN", None)
    assert "I could not reach the other saved timetables" in str(checks(turn(context, "step7_start", {})))


def test_saving_one_branch_keeps_what_is_known_of_the_teachers(screen_on, memory_docs):
    imported(memory_docs)
    doc = memory_docs.get(f"{TERM}/3/faculty/F1")
    memory_docs.set(f"{TERM}/3/faculty/F1", {**doc, "kind": "group", "theoryHours": 16})
    context = Context(says="hi")
    turn(context, "home_open", {"key": "2026-27|1|1|CSE"})
    turn(context, "step7_save", {})
    after = memory_docs.get(f"{TERM}/4/faculty/F1")
    assert after["kind"] == "group" and after["theoryHours"] == 16 and after["department"] == "CSE"


def test_a_teachers_day_counts_the_other_branches(screen_on, memory_docs):
    """F1 teaches 6 periods of 1ECE01 on Thursday: a 1CSE01 class may go to Thursday only with that said."""
    imported(memory_docs)
    code = f"{TERM}/3/sections/1ECE01"
    doc = memory_docs.get(code)
    full = [{"day": "THU", "periods": [i], "start": s, "end": e, "subjectId": "MAT", "rooms": []} for i, (s, e) in enumerate(YEAR1, 1) if i != 3]
    memory_docs.set(code, {**doc, "classes": full})
    context = Context(says="hi")
    turn(context, "home_open", {"key": "2026-27|1|1|CSE"})
    done = agent_tools.put_class("1CSE01", "Maths", "Thu", "P3", context, from_day="Mon")
    assert any("Sample One teaches 7 periods on Thu, counting the other saved timetables" in b for b in done["broken"])


def test_a_day_filled_in_other_branches_gets_no_more_classes():
    from timetable_builder.engine.scheduling.teacher_placer import assign_teachers
    from support.data import GRID, SCOPE, subject, teacher
    section = {"section": "1CSE01", "programme": "CSE", "year": 1, "semester": 1, "students": 60}
    data = {"time_grid": GRID, "faculty": [teacher(i, i, ["MA1"]) for i in ("T1", "T2")], "subjects": [subject("MA1", "MAT", ppw=1)], "sections": [section]}
    last = GRID[-1]
    week = {"1CSE01": {"classes": [{"day": "Mon", "periods": [6], "start": last["start"], "end": last["end"], "subjectId": "MA1", "type": "theory", "rooms": []}]}}
    who = lambda away: [t["facultyId"] for t in assign_teachers(data, SCOPE, [section], week, away)["timetable"]["1CSE01"]["teaching"]]  # noqa: E731
    [first] = who(None)
    full = {"days": [(first, "Mon", 1, False)] * 6, "teachers": {(first, "Mon", n) for n in range(1, 6)}}  # P6 itself is free
    assert who(full) == sorted({"T1", "T2"} - {first})


def test_an_opened_timetable_keeps_its_saved_rooms_even_where_another_branch_has_them(screen_on, memory_docs):
    imported(memory_docs)
    code = f"{TERM}/3/sections/1ECE01"
    doc = memory_docs.get(code)
    cse = memory_docs.get(f"{TERM}/3/sections/1CSE01")
    memory_docs.set(code, {**doc, "teaching": [], "classes": cse["classes"]})  # the same rooms at the same times
    context = Context(says="hi")
    turn(context, "home_open", {"key": "2026-27|1|1|CSE"})
    turn(context, "step7_save", {})
    assert memory_docs.get(f"{TERM}/4/sections/1CSE01") == cse


def test_free_times_leave_out_when_the_teacher_is_in_another_branch(screen_on, memory_docs):
    context, _ = opened(memory_docs)
    done = agent_tools.put_class("1CSE01", "Maths", "Tue", "P7", context, from_day="Mon")
    assert done["free_times"] and not {"Mon P7", "Wed P6", "Wed P7"} & {t[:6] for t in done["free_times"]}


def test_making_the_same_branch_again_with_a_new_list_mixes_up_nobody(screen_on, memory_docs):
    """CSE is made again: T001 and T002 teach only there, so their IDs may go to others, but never a saved person's details."""
    saved_cse(memory_docs)
    context = Context(says="hi")
    context.state["start"] = {"mode": "fresh"}
    turn(context, "step1_details", {**DETAILS, "year": "1", "branches": "CSE"})
    turn(context, "step1_sections", {"count_CSE": "1", "students_CSE": "60"})
    turn(context, "step2_times", boxes(YEAR1))
    turn(context, "step4_subjects", subjects(("Maths", "3", "theory"), ("C lab", "2", "lab")))
    turn(context, "step6_start", {})
    context.user_content = types.Content(role="user", parts=[types.Part(text=HEAD + "T1, New Person, , , , , ,\nT2, Brand New, , , , , ,\nT3, Teacher Two, , , , , ,\nT4, Fourth New, , , , , ,\n")])
    assert agent_tools.add_table("faculty", context)["ok"]
    callbacks.draw_screen(context)
    found = people(context)
    assert found["Teacher Two"]["faculty_id"] == "T002" and found["Teacher Two"]["lab_subjects"]
    assert found["New Person"]["faculty_id"] == "T001" and not found["New Person"].get("theory_subjects")
    assert len({f["faculty_id"] for f in found.values()}) == 4 and found["Fourth New"]["faculty_id"] not in ("T003", "T004")
