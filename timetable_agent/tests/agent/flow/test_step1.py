"""Step 1 of the six-step flow: academic details and sections, chosen in the side panel and read by the program."""
import datetime

import pytest

pytest.importorskip("google.adk")

from timetable_builder.agent import callbacks  # noqa: E402
from timetable_builder.agent import state as agent_state  # noqa: E402
from timetable_builder.agent import tools as agent_tools  # noqa: E402
from timetable_builder.ui import screens  # noqa: E402

from support.agent import Context, a2ui_messages, roots, run  # noqa: E402
from support.flow import buttons_first, table_rows  # noqa: E402
from support.flow import DETAILS, comps_of, ids_ok, model_of, paths, resolve, tab_list, turn  # noqa: E402


def test_a_new_chat_opens_the_step_1_form_by_itself(screen_on):
    context = Context(says="hi")
    answer = run(callbacks.read_uploads(context))
    comps = ids_ok(a2ui_messages(answer))
    kinds = [c["component"] for c in comps.values()]
    assert "MaterialSelect" in kinds and kinds.count("MaterialButtonToggle") == 2 and "MaterialInput" in kinds
    assert "Step 1" in answer.parts[0].text and context.state["step"] == 1
    assert "Step 1 of 7" in comps[f"{comps['root']['children'][0][:-4]}-bar"]["text"]


def test_details_typed_in_words_go_to_the_model(screen_on):
    assert run(callbacks.read_uploads(Context(says="year 2 semester 3 CSE"))) is None


def test_every_box_and_button_reads_a_path_the_form_fills():
    for messages in (screens.details_form("a"), screens.sections_form("b", {"academic_year": "2026-27", "year": 2, "semester": 3,
                                                                             "branches": ["CSE", "AI&ML"]})):
        model = model_of(messages)
        for c in comps_of(messages):
            for path in paths(c.get("value")) + paths(c.get("action")):
                resolve(model, path)


def test_next_saves_the_details_works_out_the_semester_and_asks_for_sections(screen_on):
    context = Context(says="hi")
    run(callbacks.read_uploads(context))
    answer = turn(context, "step1_details", DETAILS)
    scope = context.state["scope"]
    assert (scope["academic_year"], scope["year"], scope["semester"], scope["branches"]) == ("2026-27", 2, 3, ["CSE", "ECE"])
    assert not (agent_state.data_of(context.state).get("time_grid") or [])  # times are asked in step 2, not added
    labels = [c["label"] for c in comps_of(a2ui_messages(answer)) if c["component"] == "MaterialInput"]
    assert labels == ["CSE: sections", "CSE: students in each", "ECE: sections", "ECE: students in each"]


@pytest.mark.parametrize("values, words", [
    ({**DETAILS, "branches": "  "}, "type the branches"),
    ({**DETAILS, "year": ""}, "year of study"),
    ({**DETAILS, "half": ""}, "odd or even"),
    ({**DETAILS, "academic_year": "next year"}, "academic year"),
])
def test_a_missing_choice_is_asked_again_and_nothing_is_saved(screen_on, values, words):
    context = Context(says="hi")
    answer = turn(context, "step1_details", values)
    assert words in answer.parts[0].text and not context.state["scope"]
    assert roots(a2ui_messages(answer)) == ["Canvas"]


def test_sections_are_made_with_the_universitys_names_and_a_second_answer_replaces_them(screen_on):
    context = Context(says="hi")
    turn(context, "step1_details", DETAILS)
    answer = turn(context, "step1_sections", {"count_CSE": "8", "students_CSE": "60", "count_ECE": 4.0, "students_ECE": "55"})
    rows = agent_state.data_of(context.state)["sections"]
    assert [r["section"] for r in rows if r["programme"] == "CSE"] == [f"2CSE{n:02d}" for n in range(1, 9)]
    assert {r["semester"] for r in rows} == {3} and {r["students"] for r in rows if r["programme"] == "ECE"} == {55}
    assert "12 sections" in answer.parts[0].text
    assert table_rows(answer) == [("CSE", "8", "2CSE01 … 2CSE08", "60"), ("ECE", "4", "2ECE01, 2ECE02, 2ECE03, 2ECE04", "55")]
    assert buttons_first(answer)
    buttons = [c["action"]["event"]["name"] for c in comps_of(a2ui_messages(answer)) if c["component"] == "Button"]
    assert buttons == ["step1_change", "step2_start"]
    turn(context, "step1_sections", {"count_CSE": "3", "students_CSE": "60", "count_ECE": "4", "students_ECE": "55"})
    assert len(agent_state.data_of(context.state)["sections"]) == 7


@pytest.mark.parametrize("values", [
    {"count_CSE": "0", "students_CSE": "60"}, {"count_CSE": "abc", "students_CSE": "60"},
    {"count_CSE": "3", "students_CSE": "400"}, {"count_CSE": "2.5", "students_CSE": "60"}, {},
])
def test_wrong_section_numbers_are_asked_again_and_nothing_is_made(screen_on, values):
    context = Context(says="hi")
    turn(context, "step1_details", {**DETAILS, "branches": "CSE"})
    answer = turn(context, "step1_sections", values)
    assert "Please fix" in answer.parts[0].text and not agent_state.data_of(context.state).get("sections")


def test_change_reopens_the_form_with_the_earlier_choices(screen_on):
    context = Context(says="hi")
    turn(context, "step1_details", DETAILS)
    model = model_of(a2ui_messages(turn(context, "step1_change", {})))
    assert model["step1"] == {"academic_year": "2026-27", "year": "2", "half": "odd", "branches": "CSE, ECE"}


def test_changing_the_branches_keeps_no_sections_of_a_dropped_branch_in_the_summary(screen_on):
    context = Context(says="hi")
    turn(context, "step1_details", DETAILS)
    turn(context, "step1_sections", {"count_CSE": "2", "students_CSE": "60", "count_ECE": "2", "students_ECE": "60"})
    turn(context, "step1_details", {**DETAILS, "branches": "CSE"})
    answer = turn(context, "step1_sections", {"count_CSE": "2", "students_CSE": "60"})
    assert "2 sections made" in answer.parts[0].text


def test_time_slots_wait_until_step_1_is_done(screen_on):
    context = Context(says="hi")
    answer = turn(context, "step2_start", {})
    assert "Step 1 comes first" in answer.parts[0].text and context.state.get("step") != 2


def test_details_typed_in_chat_open_the_next_step_1_screen():
    context = Context(says="2026-27, year 2, semester 3, CSE")
    assert agent_tools.set_scope("2026-27", 2, 3, ["CSE"], context)["ok"]
    assert not (agent_state.data_of(context.state).get("time_grid") or [])
    drawn = callbacks.draw_screen(context)
    assert [c["label"] for c in comps_of(a2ui_messages(drawn)) if c["component"] == "MaterialInput"] == \
        ["CSE: sections", "CSE: students in each"]
    context.user_content.parts[0].text = "CSE has 3 sections of 60"
    assert agent_tools.add_sections("CSE", 3, 60, context)["ok"]
    card = callbacks.draw_screen(context)
    assert [c["action"]["event"]["name"] for c in comps_of(a2ui_messages(card)) if c["component"] == "Button"] == \
        ["step1_change", "step2_start"]


def test_small_helpers():
    assert screens.semester_of("2", "odd") == 3 and screens.semester_of(4, "even") == 8
    assert screens.parse_branches("cse, ece / mech and civil cse") == ["CSE", "ECE", "MECH", "CIVIL"]
    assert screens.academic_years(datetime.date(2026, 12, 10)) == ("2026-27", "2027-28")
    assert screens.academic_years(datetime.date(2027, 3, 1)) == ("2026-27", "2027-28")
    assert screens.read_sections({"count_CSE": "8.0", "students_CSE": 60}, ["CSE"]) == ({"CSE": (8, 60)}, [])


def test_a_branch_may_have_up_to_99_sections(screen_on):
    context = Context(says="hi")
    turn(context, "step1_details", {**DETAILS, "year": "1", "branches": "CSE"})
    turn(context, "step1_sections", {"count_CSE": "38", "students_CSE": "60"})
    names = [r["section"] for r in agent_state.data_of(context.state)["sections"]]
    assert len(names) == 38 and names[-1] == "1CSE38"
    assert "1 to 99" in turn(context, "step1_sections", {"count_CSE": "100", "students_CSE": "60"}).parts[0].text


def test_every_panel_has_side_padding(screen_on):
    answer = turn(Context(says="hi"), "step1_details", {**DETAILS, "year": "1", "branches": "CSE"})
    column = next(c for c in comps_of(a2ui_messages(answer)) if c["component"] == "MaterialColumn")
    assert column["style"]["paddingInline"] == "24px"


