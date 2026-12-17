"""Step 7: the final timetable, saved as the term's draft and published; and step 1 opening a saved version (in-memory database)."""
import json

import pytest

pytest.importorskip("google.adk")

from google.genai import types  # noqa: E402

from timetable_builder.agent import callbacks  # noqa: E402
from timetable_builder.agent import tools as agent_tools  # noqa: E402
from timetable_builder.storage import docs as docs_module  # noqa: E402

from support.agent import Context, a2ui_messages, run  # noqa: E402
from support.flow import DETAILS, YEAR1, boxes, comps_of, ids_ok, joined, press_form, subjects, tab_list, turn  # noqa: E402

FACULTY = ("Here is the faculty:\nFaculty ID, Name, Department, Designation, Theory subjects, Lab subjects, Theory hours, Lab hours\n"
           "T1, Teacher One, CSE, Professor, Maths, , 12, 0\nT2, Teacher Two, CSE, Professor, , C lab, 0, 12\n"
           "T3, Teacher Three, ECE, Professor, Maths, , 12, 0\nT4, Teacher Four, ECE, Professor, , C lab, 0, 12")
TERM = "terms/2026-09/versions"


def built(branch="CSE", count="1"):
    """A session through step 6 for one branch of year 1, odd semester 2026-27."""
    context = Context(says="hi")
    turn(context, "step1_details", {**DETAILS, "year": "1", "branches": branch})
    turn(context, "step1_sections", {f"count_{branch}": count, f"students_{branch}": "60"})
    turn(context, "step2_times", boxes(YEAR1))
    turn(context, "step4_subjects", subjects(("Maths", "3", "theory"), ("C lab", "2", "lab")))
    turn(context, "step6_start", {})
    context.user_content = types.Content(role="user", parts=[types.Part(text=FACULTY)])
    assert agent_tools.add_table("faculty", context)["ok"]
    callbacks.draw_screen(context)
    turn(context, "step6_check", {})
    return context


def buttons(answer):
    return [c["action"]["event"]["name"] for c in comps_of(a2ui_messages(answer)) if c["component"] in ("Button", "MaterialButton")]


def texts(answer):
    return [c.get("text", "") for c in comps_of(a2ui_messages(answer)) if c["component"] == "Text"]


def pills(answer):
    return [c["text"] for c in comps_of(a2ui_messages(answer)) if c["component"] == "MaterialText"]


def test_step_6_leads_to_the_final_timetable_with_save_and_publish(screen_on, memory_docs):
    context = built()
    answer = turn(context, "step7_start", {})
    ids_ok(a2ui_messages(answer))
    assert context.state["step"] == 7 and "timetable is beside the chat" in answer.parts[0].text
    assert buttons(answer) == ["home_list", "step7_save", "step7_publish", "step7_export"]
    assert pills(answer) == ["Not saved", "No clashes", "1 section"] and "Step 7 of 7 · Final timetable" in texts(answer)
    assert memory_docs.docs == {}  # looking saves nothing


def test_save_draft_writes_the_whole_section_and_saving_again_keeps_one_draft(screen_on, memory_docs):
    context = built()
    answer = turn(context, "step7_save", {})
    assert "Saved as draft v1 of term 2026-09" in answer.parts[0].text
    version = memory_docs.get(f"{TERM}/1")
    assert version["status"] == "draft" and version["basedOn"] is None and version["counts"]["sections"] == 1
    section = memory_docs.get(f"{TERM}/1/sections/1CSE01")
    assert section["programme"] == "CSE" and section["year"] == 1 and section["semester"] == 1
    assert {c["subjectId"] for c in section["classes"]} == {"MATHS", "C-LAB"}
    assert {(t["subjectId"], t["facultyId"]) for t in section["teaching"]} == {("MATHS", "T001"), ("C-LAB", "T002")}
    assert all(c["day"] in ("MON", "TUE", "WED", "THU", "FRI") for c in section["classes"])
    assert [n for n, _ in memory_docs.list(f"{TERM}/1/agent")] == ["1-1-CSE"]  # with its own rooms, teachers and times
    assert memory_docs.get("meta/published") is None  # saving never publishes
    turn(context, "step7_save", {})
    assert [n for n, _ in memory_docs.list(TERM)] == ["1"]


def test_publish_shows_what_changes_and_only_confirm_makes_it_live(screen_on, memory_docs):
    context = built()
    answer = turn(context, "step7_publish", {})
    ids_ok(a2ui_messages(answer))
    table = next(c for c in comps_of(a2ui_messages(answer)) if c["component"] == "DataTable")
    assert table["rows"] == [{"branch": "CSE", "added": "1", "changed": "0", "same": "0", "removed": "0"}]
    assert buttons(answer) == ["step7_start", "step7_confirm"] and memory_docs.get("meta/published") is None
    done = turn(context, "step7_confirm", {})
    assert "Published v1" in done.parts[0].text
    assert memory_docs.get("meta/published")["versionNo"] == 1 and memory_docs.get(f"{TERM}/1")["status"] == "published"
    assert len(memory_docs.list("publishLog")) == 1


def test_a_published_branch_opens_filled_in_and_changes_make_a_new_draft(screen_on, memory_docs):
    first = built()
    turn(first, "step7_publish", {})
    turn(first, "step7_confirm", {})
    context = Context(says="hi")
    answer = turn(context, "step1_details", {**DETAILS, "year": "1", "branches": "CSE"})
    assert context.state["step"] == 7 and "published v1" in answer.parts[0].text
    assert context.state["flow_timetable"].keys() == {"1CSE01"} and context.state["teacher_timetable"]["1CSE01"]["teaching"]
    saved = turn(context, "step7_save", {})
    assert "draft v2" in saved.parts[0].text
    assert memory_docs.get(f"{TERM}/2")["basedOn"] == {"termId": "2026-09", "versionNo": 1}
    assert memory_docs.get(f"{TERM}/1")["status"] == "published"  # stays live until v2 is published
    again = Context(says="hi")
    reopened = turn(again, "step1_details", {**DETAILS, "year": "1", "branches": "CSE"})
    assert "draft v2" in reopened.parts[0].text  # one draft per term: it is opened, not a new one
    turn(again, "step7_publish", {})
    turn(again, "step7_confirm", {})
    assert memory_docs.get(f"{TERM}/1")["status"] == "archived" and memory_docs.get("meta/published")["versionNo"] == 2


def test_a_new_branch_is_added_to_the_term_and_the_others_are_kept(screen_on, memory_docs):
    first = built("CSE")
    turn(first, "step7_publish", {})
    turn(first, "step7_confirm", {})
    context = Context(says="hi")
    answer = turn(context, "step1_details", {**DETAILS, "year": "1", "branches": "ECE"})
    assert context.state["step"] == 1 and "ECE is not in it" in answer.parts[0].text and "CSE" in answer.parts[0].text
    turn(context, "step1_sections", {"count_ECE": "1", "students_ECE": "60"})
    turn(context, "step2_times", boxes(YEAR1))
    turn(context, "step4_subjects", subjects(("Maths", "3", "theory"), ("C lab", "2", "lab")))
    turn(context, "step6_start", {})
    context.user_content = types.Content(role="user", parts=[types.Part(text=FACULTY)])
    agent_tools.add_table("faculty", context)
    turn(context, "step6_check", {})
    shown = turn(context, "step7_publish", {})
    rows = next(c for c in comps_of(a2ui_messages(shown)) if c["component"] == "DataTable")["rows"]
    assert {r["branch"]: (r["added"], r["same"]) for r in rows} == {"CSE": ("0", "1"), "ECE": ("1", "0")}
    turn(context, "step7_confirm", {})
    assert sorted(n for n, _ in memory_docs.list(f"{TERM}/2/sections")) == ["1CSE01", "1ECE01"]
    assert memory_docs.get(f"{TERM}/2/sections/1CSE01") == memory_docs.get(f"{TERM}/1/sections/1CSE01")


def test_a_database_that_cannot_be_reached_saves_nothing_and_says_so(screen_on, monkeypatch):
    context = built()

    class Broken(docs_module.MemoryDocs):
        def write(self, batch):
            raise PermissionError("no access")
    monkeypatch.setattr(docs_module, "_OPEN", Broken())
    answer = turn(context, "step7_save", {})
    assert "Could not save to the database (PermissionError). Nothing was saved." in answer.parts[0].text
    assert not (context.state.get("version") or {}).get("number")
    assert buttons(turn(context, "step7_publish", {})) == ["home_list", "step7_save", "step7_publish", "step7_export"]  # no confirm


def imported(docs):
    """A published v3 written by the import: one CSE section moving between classrooms, a lab in two batch rooms, an advisor."""
    base = f"{TERM}/3"
    docs.set("terms/2026-09", {"label": "September 2026", "academicYear": "2026-27", "lastVersionNo": 3})
    docs.set(base, {"status": "published", "source": "import"})
    docs.set("meta/published", {"termId": "2026-09", "versionNo": 3})
    docs.set(f"{base}/subjects/MAT", {"name": "Maths", "type": "theory"})
    docs.set(f"{base}/subjects/PSCL", {"name": "C programming", "type": "lab"})
    docs.set(f"{base}/faculty/F1", {"fullName": "Sample One", "department": "CSE"})
    docs.set(f"{base}/faculty/F2", {"fullName": "Sample Two", "department": "CSE"})
    docs.set(f"{base}/periodGrids/first-year", {"years": [1], "days": ["MON", "TUE", "WED", "THU", "FRI"],
                                                "periods": [{"no": i, "start": s, "end": e} for i, (s, e) in enumerate(YEAR1, 1)]})
    section = {"programme": "CSE", "year": 1, "semester": 1, "cycle": "physics", "batches": ["B1", "B2"],
               "classAdvisorId": "F1", "periodGridId": "first-year",
               "teaching": [{"subjectId": "MAT", "batch": "", "facultyId": "F1"}, {"subjectId": "PSCL", "batch": "B1", "facultyId": "F2"},
                            {"subjectId": "PSCL", "batch": "B2", "facultyId": "F1"}],
               "classes": [{"day": "MON", "periods": [1], "start": "08:30", "end": "09:30", "subjectId": "MAT", "rooms": [{"batch": "", "roomId": "A901"}]},
                           {"day": "TUE", "periods": [1], "start": "08:30", "end": "09:30", "subjectId": "MAT", "rooms": [{"batch": "", "roomId": "A904"}]},
                           {"day": "WED", "periods": [3, 4], "start": "10:45", "end": "12:45", "subjectId": "PSCL",
                            "rooms": [{"batch": "B1", "roomId": "L1"}, {"batch": "B2", "roomId": "L2"}]}]}
    docs.set(f"{base}/sections/1CSE01", section)
    later = {"MON": ([7], "15:35", "16:30"), "TUE": ([7], "15:35", "16:30"), "WED": ([6, 7], "14:40", "16:30")}  # the same teachers and rooms, free then
    docs.set(f"{base}/sections/1ECE01", {**section, "programme": "ECE", "classes": [
        {**c, **dict(zip(("periods", "start", "end"), later[c["day"]]))} for c in section["classes"]]})
    return section


def test_opening_an_imported_version_and_saving_it_unchanged_keeps_every_section_as_it_was(screen_on, memory_docs):
    section = imported(memory_docs)
    context = Context(says="hi")
    answer = turn(context, "step1_details", {**DETAILS, "year": "1", "branches": "CSE"})
    assert "published v3" in answer.parts[0].text and pills(answer) == ["Published v3", "No clashes", "1 section"]
    turn(context, "step7_save", {})
    saved = memory_docs.get(f"{TERM}/4/sections/1CSE01")
    assert saved == section
    assert [n for n, _ in memory_docs.list(f"{TERM}/4/periodGrids")] == ["first-year"]


# --- an opened timetable: the week first, changes made in place --------------------------------------------------------------

KEY = "2026-27|1|1|CSE"


def opened(docs):
    imported(docs)
    context = Context(says="hi")
    return context, turn(context, "home_open", {"key": KEY})


def two_sections(docs):
    """v3 with a second CSE section whose Maths teacher (F1) is in class 1CSE01 could want to move into."""
    section = imported(docs)
    docs.set(f"{TERM}/3/sections/1CSE02", {**section, "classes": [
        {"day": "THU", "periods": [2], "start": "09:30", "end": "10:30", "subjectId": "MAT", "rooms": [{"batch": "", "roomId": "A902"}]}]})
    context = Context(says="hi")
    return context, turn(context, "home_open", {"key": KEY})


def week_of(answer, code="1CSE01"):
    comps = {c["id"]: c for c in comps_of(a2ui_messages(answer))}
    child = next(t["child"] for t in tab_list(comps) if t["title"] == code)
    return {r["day"]: joined(r) for r in comps[child]["rows"]}


def break_headers(answer, code="1CSE01"):
    comps = {c["id"]: c for c in comps_of(a2ui_messages(answer))}
    child = next(t["child"] for t in tab_list(comps) if t["title"] == code)
    return [c["header"] for c in comps[child]["columns"]]


def checks(answer):
    return [(r["kind"], r["what"]) for c in comps_of(a2ui_messages(answer)) if c["id"].endswith("-c") for r in c["rows"]]


def test_an_opened_timetable_shows_the_week_with_short_labels_and_no_save_until_something_changes(screen_on, memory_docs):
    context, answer = opened(memory_docs)
    ids_ok(a2ui_messages(answer))
    assert "CSE, Year 1, Semester 1" in texts(answer)
    assert not any("Step" in t for t in texts(answer))
    assert next(c["cardTitle"] for c in comps_of(a2ui_messages(answer)) if c["component"] == "Canvas") == "Timetable"
    assert buttons(answer) == ["home_list", "step7_export"]
    menu = next(c for c in comps_of(a2ui_messages(answer)) if c["component"] == "MaterialMenu")
    assert [o["label"] for o in menu["options"]] == ["Subjects", "Rooms", "Teachers"]
    week = week_of(answer)
    assert week["Mon"]["P1"] == "Maths · Sample One · A901" and "Tea 10:30–10:45" in break_headers(answer)
    assert week["Wed"]["P3"] == "C programming lab · Sample One, Sample Two · B1 L1, B2 L2"
    saved = turn(context, "step7_save", {})
    assert buttons(saved) == ["home_list", "step7_publish", "step7_export"] and pills(saved)[0] == "Draft v4"


def test_with_nothing_to_check_there_is_no_list(screen_on, memory_docs):
    context, answer = opened(memory_docs)
    assert checks(answer) == [] and not any(t.startswith(("Clashes", "To check")) for t in texts(answer))


def test_looking_at_a_step_changes_nothing_and_leads_back(screen_on, memory_docs):
    context, _ = opened(memory_docs)
    before = {k: context.state[k] for k in ("flow_timetable", "teacher_timetable", "homes")}
    for what, title in (("subjects", "Subjects"), ("rooms", "Rooms"), ("teachers", "Teachers")):
        screen = turn(context, "step7_edit", {"what": what})
        ids_ok(a2ui_messages(screen))
        root = next(c for c in comps_of(a2ui_messages(screen)) if c["id"] == "root")
        assert title in root["cardTitle"] and "Step" not in root["cardTitle"]
        assert "step7_start" in buttons(screen) and not any("of 7" in t for t in texts(screen))
        back = turn(context, "step7_start", {})
        assert buttons(back) == ["home_list", "step7_export"] and {k: context.state[k] for k in before} == before
    assert any("places every class again" in t for t in texts(turn(context, "step7_edit", {"what": "subjects"})))
    assert buttons(turn(context, "step7_edit", {"what": None})) == ["home_list", "step7_export"]


def test_saving_the_subjects_or_rooms_form_unchanged_keeps_every_class_where_it_is(screen_on, memory_docs):
    context, first = opened(memory_docs)
    for what, button in (("subjects", "step4_subjects"), ("rooms", "step5_rooms")):
        form = turn(context, "step7_edit", {"what": what})
        answer = turn(context, *press_form(form, button))
        assert context.state["step"] == 7 and week_of(answer) == week_of(first), what


def test_a_class_moved_by_typing_changes_only_that_section_and_can_be_undone(screen_on, memory_docs):
    context, first = two_sections(memory_docs)
    done = agent_tools.put_class("1CSE02", "Maths", "Fri", "P3", context)
    assert done["ok"] and done["broken"] == [] and "Save draft" in done["next"]
    answer = callbacks.draw_screen(context)
    assert week_of(answer, "1CSE02")["Fri"]["P3"] == "Maths · Sample One · A902" and week_of(answer, "1CSE02")["Thu"]["P2"] == "—"
    assert week_of(answer) == week_of(first)  # the other section is as it was
    assert next(c for c in comps_of(a2ui_messages(answer)) if c["component"] == "MaterialTabs")["activeTab"] == 1  # the changed one is shown
    assert buttons(answer) == ["home_list", "step7_undo", "step7_save", "step7_publish", "step7_export"] and pills(answer)[0] == "Not saved"
    back = turn(context, "step7_undo", {})
    assert week_of(back, "1CSE02") == week_of(first, "1CSE02") and buttons(back) == ["home_list", "step7_export"]
    assert not agent_tools.undo_class_change(context)["ok"]
    agent_tools.put_class("1CSE02", "Maths", "Fri", "P3", context)
    turn(context, "step7_save", {})
    assert [c["day"] for c in memory_docs.get(f"{TERM}/4/sections/1CSE02")["classes"]] == ["FRI"]
    assert memory_docs.get(f"{TERM}/4/sections/1CSE01") == memory_docs.get(f"{TERM}/3/sections/1CSE01")
    assert memory_docs.get(f"{TERM}/3/sections/1CSE02")["classes"][0]["day"] == "THU"  # the live one is untouched


def test_a_move_onto_a_time_the_teacher_is_busy_is_said_listed_and_blocks_publishing(screen_on, memory_docs):
    context, _ = two_sections(memory_docs)
    done = agent_tools.put_class("1CSE02", "Maths", "Mon", "P1", context)  # F1 teaches 1CSE01 then, in A901
    line = "Sample One is in 1CSE01, 1CSE02 at the same time (Mon P1)"
    assert done["ok"] and line in done["broken"]
    answer = callbacks.draw_screen(context)
    assert pills(answer)[1] == "1 clash" and checks(answer) == [("Clash", line)]
    ids_ok(a2ui_messages(answer))
    body = next(c for c in comps_of(a2ui_messages(answer)) if c["component"] == "DataTable" and c["id"].endswith("-c"))
    order = next(c["children"] for c in comps_of(a2ui_messages(answer)) if body["id"] in (c.get("children") or []))
    assert order[-1] == body["id"] and order[-3].endswith("-tabs")  # on the screen, right under the weeks
    assert "Clashes (1)" in texts(answer) and [c["field"] for c in body["columns"]] == ["what"]  # one kind: no Kind column
    assert week_of(answer, "1CSE02")["Mon"]["P1"] == "⚠️ Maths · Sample One · A902"
    assert buttons(turn(context, "step7_publish", {})) == ["step7_start"]  # no Confirm publish


def test_a_class_keeps_its_own_room_when_free_and_the_library_never_clashes(screen_on, memory_docs):
    context, _ = opened(memory_docs)
    done = agent_tools.put_class("1CSE01", "Maths", "Thu", "P1", context, from_day="Tue")
    assert done["ok"] and done["broken"] == []
    assert "Sample One" in week_of(callbacks.draw_screen(context))["Thu"]["P1"]
    from timetable_builder.engine.scheduling.checker import check
    at = {"day": "Mon", "periods": [1], "start": "08:30", "end": "09:30", "rooms": [{"roomId": "A1"}]}
    weeks = {"S1": {"classes": [{**at, "subjectId": "LIB"}]}, "S2": {"classes": [{**at, "subjectId": "MAT"}]}}
    assert check(weeks, {"LIB": "activity", "MAT": "theory"}) == []
    assert [p["kind"] for p in check(weeks, {"LIB": "theory", "MAT": "theory"})] == ["room_clash"]


def test_moving_in_the_teachers_step_of_an_opened_timetable_does_not_place_every_week_again(screen_on, memory_docs):
    context, first = two_sections(memory_docs)
    turn(context, "step7_edit", {"what": "teachers"})
    assert agent_tools.put_class("1CSE02", "Maths", "Fri", "P3", context)["ok"]
    answer = callbacks.draw_screen(context)
    assert context.state["step"] == 7 and week_of(answer) == week_of(first)


def test_a_moved_class_goes_to_another_of_its_sections_rooms_when_its_classroom_is_taken(screen_on, memory_docs):
    section = imported(memory_docs)
    memory_docs.set(f"{TERM}/3/sections/1CSE02", {**section, "teaching": [], "classes": [
        {"day": "THU", "periods": [1], "start": "08:30", "end": "09:30", "subjectId": "MAT", "rooms": [{"batch": "", "roomId": room}]}
        for room in ("A901",)]})
    context = Context(says="hi")
    turn(context, "home_open", {"key": KEY})
    context.state["homes"] = {**context.state["homes"], "1CSE01": "A901"}
    assert agent_tools.put_class("1CSE01", "Maths", "Thu", "P1", context, from_day="Tue")["broken"] == []
    assert week_of(callbacks.draw_screen(context))["Thu"]["P1"] in ("Maths · Sample One · A904",)


def test_a_class_pushed_out_does_not_go_where_its_teacher_is_busy(screen_on, memory_docs):
    section = imported(memory_docs)
    memory_docs.set(f"{TERM}/3/subjects/ENG", {"name": "English", "type": "theory"})
    memory_docs.set(f"{TERM}/3/sections/1CSE02", {**section, "teaching": [
        {"subjectId": "MAT", "batch": "", "facultyId": "F1"}, {"subjectId": "ENG", "batch": "", "facultyId": "F2"}], "classes": [
        {"day": "MON", "periods": [1], "start": "08:30", "end": "09:30", "subjectId": "ENG", "rooms": [{"batch": "", "roomId": "A902"}]},
        {"day": "THU", "periods": [2], "start": "09:30", "end": "10:30", "subjectId": "MAT", "rooms": [{"batch": "", "roomId": "A902"}]}]})
    context = Context(says="hi")
    turn(context, "home_open", {"key": KEY})
    done = agent_tools.put_class("1CSE02", "English", "Thu", "P2", context)  # Maths is pushed out; Mon P1 is free, but F1 is in 1CSE01
    assert done["ok"] and done["broken"] == []
    assert week_of(callbacks.draw_screen(context), "1CSE02")["Mon"]["P1"] == "—"


def busy_teacher(docs, day, periods):
    """two_sections, with F1 (1CSE02's Maths teacher, "Dr. Sample One") in class 1CSE01 in these periods of `day` too."""
    section = imported(docs)
    docs.set(f"{TERM}/3/faculty/F1", {"fullName": "Dr. Sample One", "department": "CSE"})
    docs.set(f"{TERM}/3/sections/1CSE01", {**section, "classes": section["classes"] + [
        {"day": day.upper(), "periods": [p], "start": YEAR1[p - 1][0], "end": YEAR1[p - 1][1], "subjectId": "MAT", "rooms": [{"batch": "", "roomId": "A901"}]}
        for p in periods]})
    docs.set(f"{TERM}/3/sections/1CSE02", {**section, "classes": [
        {"day": "THU", "periods": [2], "start": "09:30", "end": "10:30", "subjectId": "MAT", "rooms": [{"batch": "", "roomId": "A902"}]}]})
    context = Context(says="hi")
    return context, turn(context, "home_open", {"key": KEY})


def test_any_time_that_day_takes_a_time_the_teacher_is_free(screen_on, memory_docs):
    context, first = busy_teacher(memory_docs, "Fri", [1, 2, 3])
    done = agent_tools.put_class("1CSE02", "Maths", "Friday", "", context)
    assert done["ok"] and done["broken"] == []
    answer = callbacks.draw_screen(context)
    assert "Maths" in week_of(answer, "1CSE02")["Fri"]["P4"] and pills(answer)[1] == "No clashes" and week_of(answer) == week_of(first)
    assert len(context.state["edits"]) == 1  # the times it tried are not changes
    assert week_of(turn(context, "step7_undo", {}), "1CSE02") == week_of(first, "1CSE02")


def test_when_no_time_that_day_is_free_nothing_moves_and_each_time_has_its_reason(screen_on, memory_docs):
    context, first = busy_teacher(memory_docs, "Wed", range(1, 8))
    before = json.dumps(context.state["teacher_timetable"], sort_keys=True)
    done = agent_tools.put_class("1CSE02", "Maths", "Wed", "", context)
    assert not done["ok"] and "nothing was moved" in done["error"]
    assert "Wed P1: Dr. Sample One teaches 1CSE01 and 1CSE02 on Wed P1" in done["error"]
    assert done["free_times"] and not any(t.startswith("Wed") for t in done["free_times"])
    assert json.dumps(context.state["teacher_timetable"], sort_keys=True) == before and not context.state.get("edits")


def test_a_time_they_named_that_clashes_comes_with_free_times_of_that_day(screen_on, memory_docs):
    context, _ = busy_teacher(memory_docs, "Fri", [1])
    done = agent_tools.put_class("1CSE02", "Maths", "Fri", "P1", context)
    assert done["ok"] and any("Dr. Sample One is in" in b for b in done["broken"])  # still put where they asked
    assert done["free_times"] and all(t.startswith("Fri") and t != "Fri P1" for t in done["free_times"])
    moved = agent_tools.put_class("1CSE02", "Maths", "Fri", "", context)  # "any time that day is fine", while it clashes there
    assert moved["ok"] and moved["broken"] == [] and pills(callbacks.draw_screen(context))[1] == "No clashes"
    again = agent_tools.put_class("1CSE02", "Maths", "Fri", "", context)  # it is fine there now: nothing to do
    assert not again["ok"] and "already on" in again["error"]


def test_any_day_and_an_extra_class_find_a_free_time_too(screen_on, memory_docs):
    context, _ = busy_teacher(memory_docs, "Fri", [1])
    done = agent_tools.put_class("1CSE02", "Maths", "", "", context)
    assert done["ok"] and done["broken"] == []
    extra = agent_tools.put_class("1CSE02", "Maths", "Fri", "", context, mode="add")
    assert extra["ok"] and extra["broken"] == [] and "Extra" in extra["done"] and "Fri P1" not in extra["done"]


def test_any_time_for_a_lab_skips_times_with_no_free_lab_room(screen_on, memory_docs):
    section = imported(memory_docs)
    lab = section["classes"][2]
    memory_docs.set(f"{TERM}/3/faculty/F3", {"fullName": "Sample Three", "department": "CSE"})
    memory_docs.set(f"{TERM}/3/sections/1CSE01", {**section, "classes": [{**lab, "day": "THU", "periods": [1, 2], "start": "08:30", "end": "10:30"}]})
    memory_docs.set(f"{TERM}/3/sections/1CSE02", {**section, "teaching": [{"subjectId": "PSCL", "batch": "", "facultyId": "F3"}], "classes": [lab]})
    context = Context(says="hi")
    turn(context, "home_open", {"key": KEY})
    done = agent_tools.put_class("1CSE02", "C programming lab", "Thu", "", context)
    assert done["ok"] and done["broken"] == [] and "Thu P1" not in done["done"] and "Thu P2" not in done["done"]
    assert "Thu P" in done["done"]


def test_any_time_in_step_4_keeps_the_chosen_time_when_the_weeks_are_placed_again(screen_on, memory_docs):
    context = Context(says="hi")
    turn(context, "step1_details", {**DETAILS, "year": "1", "branches": "CSE"})
    turn(context, "step1_sections", {"count_CSE": "1", "students_CSE": "60"})
    turn(context, "step2_times", boxes(YEAR1))
    turn(context, "step4_subjects", subjects(("Maths", "3", "theory"), ("C lab", "2", "lab")))
    lab = next(c for c in context.state["flow_timetable"]["1CSE01"]["classes"] if c["type"] == "lab")
    day = next(d for d in ("Mon", "Tue", "Wed") if d != lab["day"])
    done = agent_tools.put_class("1CSE01", "C lab", day, "", context)
    assert done["ok"] and done["broken"] == []
    change = context.state["class_changes"][-1]
    assert change["day"] == day and change["period"].startswith("P")
    callbacks.draw_screen(context)
    placed = next(c for c in context.state["flow_timetable"]["1CSE01"]["classes"] if c["type"] == "lab")
    assert (placed["day"], f"P{placed['periods'][0]}") == (day, change["period"])


def says(context, text):
    context.user_content = types.Content(role="user", parts=[types.Part(text=text)])


def test_show_me_the_timetable_opens_it_as_it_is_now_and_changes_nothing(screen_on, memory_docs):
    context, _ = two_sections(memory_docs)
    agent_tools.put_class("1CSE02", "Maths", "Fri", "P3", context)
    moved = week_of(callbacks.draw_screen(context), "1CSE02")
    assert agent_tools.show_this_timetable(context)["ok"]
    answer = callbacks.draw_screen(context)
    assert "timetable is beside the chat" in answer.parts[0].text and week_of(answer, "1CSE02") == moved
    assert pills(answer)[0] == "Not saved" and len(context.state["edits"]) == 1
    active = lambda a: next(c for c in comps_of(a2ui_messages(a)) if c["component"] == "MaterialTabs").get("activeTab", 0)  # noqa: E731
    for code, tab in (("1cse01", 0), ("1CSE02", 1)):
        assert agent_tools.show_this_timetable(context, code)["ok"] and active(callbacks.draw_screen(context)) == tab
    wrong = agent_tools.show_this_timetable(context, "1CSE09")
    assert not wrong["ok"] and "1CSE01, 1CSE02" in wrong["error"] and callbacks.draw_screen(context) is None
    turn(context, "step7_edit", {"what": "teachers"})  # in the teachers' form of an opened timetable: the weeks again
    agent_tools.show_this_timetable(context)
    assert week_of(callbacks.draw_screen(context), "1CSE02") == moved


def test_show_me_the_timetable_before_it_is_finished_shows_that_step_and_with_none_open_the_list(screen_on, memory_docs):
    building = built()  # before anything is saved, so this one is made fresh
    imported(memory_docs)
    context = Context(says="show me the timetable")
    assert "none is open" in agent_tools.show_this_timetable(context)["panel"]
    assert "home_new" in buttons(callbacks.draw_screen(context))
    step = building.state["step"]
    assert f"step {step}" in agent_tools.show_this_timetable(building)["panel"]
    assert a2ui_messages(callbacks.draw_screen(building)) and building.state["step"] == step


def test_no_excel_is_made_when_they_only_ask_to_see_the_timetable(screen_on, memory_docs):
    context, _ = two_sections(memory_docs)
    for text in ("show me the timetable again", "Can I see the timetable?"):
        says(context, text)
        refused = run(agent_tools.make_reports("class", context))
        assert not refused["ok"] and "show_this_timetable" in refused["error"] and not getattr(context, "saved", None)
    for text in ("show me the timetable as an Excel file", "give me the class timetables", "3"):
        says(context, text)
        assert run(agent_tools.make_reports("class", context))["ok"], text
    says(context, "show me the faculty timetable")  # no screen has it by teacher
    assert run(agent_tools.make_reports("faculty", context))["ok"]


def surface(answer):
    return next(m["createSurface"]["surfaceId"] for m in a2ui_messages(answer) if "createSurface" in m)


def test_a_screen_asked_for_again_opens_in_a_new_tab_because_a_closed_one_stays_closed(screen_on, memory_docs):
    """Gemini Enterprise only updates a tab it knows: one the coordinator has closed is not opened again (seen 14 Dec 2026)."""
    context, first = opened(memory_docs)
    assert agent_tools.show_this_timetable(context)["ok"]
    again = callbacks.draw_screen(context)
    assert surface(again) != surface(first)
    assert surface(turn(context, "home_list", {})) == surface(again)  # buttons stay in the tab they are in
    agent_tools.show_teachers(context)
    assert surface(callbacks.draw_screen(context)) != surface(again)


def test_step_4_asked_for_again_before_any_subject_shows_the_same_form(screen_on, memory_docs):
    context = Context(says="hi")
    context.state["start"] = {"mode": "fresh"}
    turn(context, "step1_details", {**DETAILS, "year": "1", "branches": "ECE"})
    turn(context, "step1_sections", {"count_ECE": "1", "students_ECE": "60"})
    turn(context, "step2_times", boxes(YEAR1))
    form = turn(context, "step4_start", {})
    agent_tools.show_this_timetable(context)
    again = callbacks.draw_screen(context)
    assert buttons(again) == buttons(form) and "which subjects do ECE study" in again.parts[0].text


def test_showing_the_screen_again_is_answered_by_the_program_alone(screen_on, memory_docs):
    from types import SimpleNamespace
    context, _ = opened(memory_docs)
    context.actions = SimpleNamespace(skip_summarization=None)
    agent_tools.show_this_timetable(context, "1CSE99")
    assert not context.actions.skip_summarization  # a section that is not there: the model says so
    agent_tools.show_this_timetable(context)
    assert context.actions.skip_summarization is True


def test_editing_the_rooms_of_a_saved_timetable_does_not_ask_for_seats_it_never_had(screen_on, memory_docs):
    context, first = opened(memory_docs)
    from timetable_builder.agent.state import data_of
    assert not all(r.get("seats") for r in data_of(context.state).get("rooms") or [])  # the saved rooms have no seats
    form = turn(context, "step7_edit", {"what": "rooms"})
    answer = turn(context, *press_form(form, "step5_rooms"))
    assert context.state["step"] == 7 and "no seats given" not in " ".join(texts(answer))
