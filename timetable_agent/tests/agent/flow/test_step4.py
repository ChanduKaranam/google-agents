"""Step 4 of the six-step flow: the subjects of the chosen branches, put into every section's week."""
import pytest

pytest.importorskip("google.adk")

from google.genai import types  # noqa: E402

from timetable_builder.agent import callbacks  # noqa: E402
from timetable_builder.agent import state as agent_state  # noqa: E402
from timetable_builder.agent import tools as agent_tools  # noqa: E402
from timetable_builder.ui import screens  # noqa: E402

from support.agent import Context, a2ui_messages, run, sheet_parts_of  # noqa: E402
from support.data import full_data  # noqa: E402
from support.fixture_files import write_converted_file  # noqa: E402
from support.flow import joined  # noqa: E402
from support.flow import DETAILS, comps_of, ids_ok, model_of, paths, resolve, tab_list, turn  # noqa: E402
from support.flow import ready  # noqa: E402
from support.flow import subjects  # noqa: E402
from support.flow import YEAR1, boxes  # noqa: E402


def texts(answer):
    return [c.get("text", "") for c in comps_of(a2ui_messages(answer)) if c["component"] == "Text"]


def weeks(answer):
    comps = {c["id"]: c for c in comps_of(a2ui_messages(answer))}
    tabs = tab_list(comps)
    return {t["title"]: comps[t["child"]] for t in tabs}


def subject_tabs(answer):
    """The subjects of step 4, one tab for each branch: {branch: its DataTable}."""
    comps = comps_of(a2ui_messages(answer))
    by_id = {c["id"]: c for c in comps}
    group = next(c for c in comps if c["component"] == "MaterialTabs" and by_id[by_id[c["children"][0]]["children"][0]]["columns"][0]["header"] == "Code")
    return {by_id[t]["label"]: by_id[by_id[t]["children"][0]] for t in group["children"]}


def filled(week):
    return [v for row in map(joined, week["rows"]) for k, v in row.items() if k != "day" and v not in ("—", "")]


def test_step_3_leads_to_subjects_and_with_none_yet_step_4_asks_for_them(screen_on):
    context = ready()
    buttons = [c["action"]["event"]["name"] for c in comps_of(a2ui_messages(turn(context, "step3_start", {}))) if c["component"] == "Button"]
    assert buttons == ["step2_change", "step4_start"]
    answer = turn(context, "step4_start", {})
    messages = a2ui_messages(answer)
    ids_ok(messages)
    assert context.state["step"] == 4 and "Step 4" in answer.parts[0].text and "CSE" in answer.parts[0].text
    assert any("Upload" in t for t in texts(answer))
    comps = comps_of(messages)
    assert len([c for c in comps if c["component"] == "MaterialInput"]) == 2  # one empty row to start
    assert not [c for c in comps if c["component"] == "MaterialSelect"]  # one branch: no branch box
    for c in comps:
        for path in paths(c.get("value")) + paths(c.get("action")):
            resolve(model_of(messages), path)


def test_typed_subjects_fill_every_section_week(screen_on):
    context = ready(count="2")
    answer = turn(context, "step4_subjects", subjects(("Maths", "3", "theory"), ("Physics", "2", "theory"), ("Physics lab", "2", "lab")))
    assert "Saved 3 subjects" in answer.parts[0].text and "Every subject has its periods" not in answer.parts[0].text
    assert "3 subjects (2 theory, 1 lab)" in answer.parts[0].text  # the step line is the subjects against the week
    shown = weeks(answer)
    assert list(shown) == ["1CSE01", "1CSE02"]
    for week in shown.values():
        cells = filled(week)
        assert len(cells) == 7 and sum(c.startswith("Maths") for c in cells) == 3 and sum(c == "Physics lab" for c in cells) == 2
    assert any("CSE: 3 subjects (2 theory, 1 lab) · 7 of 35 periods a week" in t for t in texts(answer))
    assert list(subject_tabs(answer)) == ["CSE"]
    table = subject_tabs(answer)["CSE"]
    assert [c["header"] for c in table["columns"]] == ["Code", "Subject", "Type", "Periods"]  # the branch is the tab, not a column
    assert [r["periods"] for r in table["rows"]] == ["3 a week, 1 at a time", "2 a week, 1 at a time", "2 a week, 2 in a row"]
    buttons = [c["action"]["event"]["name"] for c in comps_of(a2ui_messages(answer)) if c["component"] == "Button"]
    assert buttons == ["step4_change", "step5_start"]  # Next: rooms


def test_too_many_periods_are_said_plainly(screen_on):
    context = ready(count="1")
    answer = turn(context, "step4_subjects", subjects(*[(f"S{n}", "12", "theory") for n in range(4)]))
    lines = texts(answer)
    assert any("48 of 35 periods a week ⚠️ more than the week has" in t for t in lines)
    assert any("did not fit in 1CSE01" in t for t in lines)


@pytest.mark.parametrize("rows, words", [
    ((("", "3", "theory"),), "give the subject's name"),
    ((("Maths", "0", "theory"),), "periods a week must be a number"),
    ((("Maths", "13", "theory"),), "periods a week must be a number"),
    ((("Maths", "3", "theory"), ("maths", "2", "theory")), "given twice"),
    ((), "at least one subject"),
])
def test_wrong_subjects_are_asked_again_and_nothing_is_saved(screen_on, rows, words):
    context = ready(count="1")
    answer = turn(context, "step4_subjects", subjects(*rows))
    assert words in answer.parts[0].text and not agent_state.data_of(context.state).get("subjects")
    if rows:
        assert model_of(a2ui_messages(answer))["step4"]["n1"] == rows[0][0]


def test_a_lab_and_its_theory_may_share_a_name_and_the_saved_list_is_the_whole_list(screen_on):
    context = ready(count="1")
    turn(context, "step4_subjects", subjects(("Physics", "2", "theory"), ("Physics", "2", "lab")))
    answer = turn(context, "step4_subjects", subjects(("physics", "3", "theory")))
    rows = agent_state.data_of(context.state)["subjects"]
    assert [(r["name"], r["type"], r["periods_per_week"]) for r in rows] == [("physics", "theory", 3)]
    assert "Saved 1 subject, removed 1" in answer.parts[0].text


def test_with_two_branches_each_branch_gets_only_its_own_subjects(screen_on):
    context = Context(says="hi")
    turn(context, "step1_details", {**DETAILS, "year": "1", "branches": "CSE, ECE"})
    turn(context, "step1_sections", {"count_CSE": "1", "students_CSE": "60", "count_ECE": "1", "students_ECE": "60"})
    turn(context, "step2_times", boxes(YEAR1, "Mon-Fri"))
    form = comps_of(a2ui_messages(turn(context, "step4_start", {})))
    assert len([c for c in form if c["component"] == "MaterialSelect"]) == 1
    answer = turn(context, "step4_subjects", subjects(("Maths", "3", "theory", "CSE"), ("Circuits", "4", "theory", "ECE")))
    shown = weeks(answer)
    assert all(c.startswith("Maths") for c in filled(shown["1CSE01"])) and len(filled(shown["1CSE01"])) == 3
    assert all(c.startswith("Circuits") for c in filled(shown["1ECE01"])) and len(filled(shown["1ECE01"])) == 4
    tabs = subject_tabs(answer)  # a tab for each branch with only its own subjects
    assert list(tabs) == ["CSE", "ECE"]
    assert [r["name"] for r in tabs["CSE"]["rows"]] == ["Maths"] and [r["name"] for r in tabs["ECE"]["rows"]] == ["Circuits"]


def test_a_file_uploaded_in_step_4_brings_its_subjects_but_never_changes_the_sections_or_times(tmp_path, screen_on):
    context = ready(count="2")
    turn(context, "step4_start", {})
    other = full_data()
    other["sections"].append({**other["sections"][0], "section": "1CSE09"})
    other["subjects"].append({**other["subjects"][0], "programme": "ECE", "subject_code": "EC1", "short_name": "EC1"})
    book = open(write_converted_file(str(tmp_path / "subjects.xlsx"), other), "rb").read()
    context.user_content = types.Content(role="user", parts=[types.Part(text="subjects")] + sheet_parts_of(book, "subjects.xlsx"))
    answer = run(callbacks.read_uploads(context))
    data = agent_state.data_of(context.state)
    assert [r["section"] for r in data["sections"]] == ["1CSE01", "1CSE02"] and "I read" in answer.parts[0].text
    shown = weeks(answer)
    assert filled(shown["1CSE01"]) and not any("EC1" in c for c in filled(shown["1CSE01"]))


def test_a_subjects_table_pasted_in_the_chat_is_placed(screen_on):
    context = ready(count="1")
    turn(context, "step4_start", {})
    context.user_content = types.Content(role="user", parts=[types.Part(
        text="Our subjects:\nprogramme, semester, subject_code, short_name, name, type, periods_per_week, block_periods\n"
             "CSE, 1, M1, MATHS, Mathematics, theory, 4, 1")])
    assert agent_tools.add_table("subjects", context)["ok"]
    drawn = callbacks.draw_screen(context)
    assert "Step 4" in drawn.parts[0].text and len(filled(weeks(drawn)["1CSE01"])) == 4


def test_step_6_rooms_shows_the_subjects_in_their_rooms(screen_on):
    context = ready(count="1")
    turn(context, "step4_subjects", subjects(("Maths", "3", "theory"), ("C lab", "2", "lab")))
    answer = turn(context, "step5_rooms", {"r1": "A101", "s1": "60", "t1": "classroom"})
    cells = filled(weeks(answer)["1CSE01"])
    assert sorted(c for c in cells if c.startswith("Maths")) == ["Maths · A101"] * 3
    assert cells.count("C lab") == 2 and cells.count("— · A101") == 35 - 5


def test_a_pasted_table_with_only_names_adds_to_typed_subjects(screen_on):
    context = ready(count="1")
    turn(context, "step4_subjects", subjects(("Maths", "3", "theory")))
    context.user_content = types.Content(role="user", parts=[types.Part(
        text="Add these:\nprogramme, name, type, periods_per_week\nCSE, English, theory, 2\nCSE, C programming, theory, 3")])
    assert agent_tools.add_table("subjects", context)["ok"]
    cells = filled(weeks(callbacks.draw_screen(context))["1CSE01"])
    assert len(cells) == 8 and cells.count("English") == 2


def test_step_4_shows_no_rules_but_still_says_what_did_not_fit(screen_on):
    context = ready(count="1")
    answer = turn(context, "step4_subjects", subjects(("Maths", "3", "theory"), ("English", "2", "theory"), ("C lab", "2", "lab")))
    assert not any(t.startswith("Rule") for t in texts(answer))
    assert filled(weeks(answer)["1CSE01"]).count("English") == 2
    full = turn(context, "step4_subjects", subjects(*[(f"S{n}", "6", "theory") for n in range(6)]))  # 36 of 35 periods
    assert not any(t.startswith("Rule") for t in texts(full))
    assert any(t.startswith("⚠️ 1 class of S5 did not fit in 1CSE01: ") for t in texts(full)), texts(full)


def test_add_and_remove_change_only_the_boxes_until_saved(screen_on):
    context = ready(count="1")
    turn(context, "step4_subjects", subjects(("Maths", "3", "theory"), ("Physics", "2", "theory"), ("C lab", "2", "lab")))
    form = a2ui_messages(turn(context, "step4_change", {}))
    model = model_of(form)["step4"]
    assert [model[f"n{i}"] for i in (1, 2, 3)] == ["Maths", "Physics", "C lab"] and "n4" not in model
    remove = [c for c in comps_of(form) if c["component"] == "Button" and c["action"]["event"]["name"] == "step4_remove"]
    add = [c for c in comps_of(form) if c["component"] == "Button" and c["action"]["event"]["name"] == "step4_add"]
    assert len(remove) == 3 and len(add) == 1 and remove[1]["action"]["event"]["context"]["remove"] == "2"
    assert add[0]["action"]["event"]["context"]["count"] == "3"
    typed = subjects(("Maths", "3", "theory"), ("Physics", "2", "theory"), ("C lab", "2", "lab"))
    after = model_of(a2ui_messages(turn(context, "step4_remove", {**typed, "remove": "2"})))["step4"]
    assert (after["n1"], after["n2"], "n3" in after) == ("Maths", "C lab", False)
    grown = model_of(a2ui_messages(turn(context, "step4_add", typed)))["step4"]
    assert (grown["n4"], grown["t4"]) == ("", "theory")
    assert len(agent_state.data_of(context.state)["subjects"]) == 3  # nothing saved by Add or Remove
    answer = turn(context, "step4_subjects", subjects(("Maths", "3", "theory"), ("C lab", "2", "lab")))
    assert [r["name"] for r in agent_state.data_of(context.state)["subjects"]] == ["Maths", "C lab"]
    assert not any(c.startswith("Physics") for c in filled(weeks(answer)["1CSE01"]))


def test_a_subject_from_a_file_keeps_its_code_when_saved_from_the_boxes(tmp_path, screen_on):
    context = ready(count="1")
    turn(context, "step4_start", {})
    data = full_data()
    book = open(write_converted_file(str(tmp_path / "s.xlsx"), data), "rb").read()
    context.user_content = types.Content(role="user", parts=[types.Part(text="subjects")] + sheet_parts_of(book, "s.xlsx"))
    run(callbacks.read_uploads(context))
    model = model_of(a2ui_messages(turn(context, "step4_change", {})))["step4"]
    count = len([k for k in model if k.startswith("n")])
    typed = {k: v for k, v in model.items()}
    typed["count"], typed["p1"] = str(count), "4"
    turn(context, "step4_subjects", typed)
    first = next(r for r in agent_state.data_of(context.state)["subjects"] if r["name"] == model["n1"])
    assert first["periods_per_week"] == 4 and first.get("subject_code")
