"""Step 3 of the six-step flow: every section's week, empty, built from the step 2 times."""
import pytest

pytest.importorskip("google.adk")

from timetable_builder.agent import state as agent_state  # noqa: E402
from timetable_builder.agent.steps import common as steps_common  # noqa: E402
from timetable_builder.engine.data import combine_inputs  # noqa: E402
from timetable_builder.ui import screens  # noqa: E402

from support.agent import Context, a2ui_messages  # noqa: E402
from support.flow import DETAILS, comps_of, ids_ok, tab_list, turn  # noqa: E402
from support.flow import ready  # noqa: E402


def test_each_section_gets_an_empty_week_with_breaks_from_the_step_2_times(screen_on):
    context = ready()
    answer = turn(context, "step3_start", {})
    comps = ids_ok(a2ui_messages(answer))
    tabs = tab_list(comps)
    assert [t["title"] for t in tabs] == ["1CSE01", "1CSE02", "1CSE03"]
    week = comps[tabs[0]["child"]]
    assert [c["header"] for c in week["columns"]] == ["Day", "P1 08:30–09:30", "P2 09:30–10:30", "Tea 10:30–10:45", "P3 10:45–11:45",
                                                      "P4 11:45–12:45", "Lunch 12:45–13:45", "P5 13:45–14:40", "P6 14:40–15:35", "P7 15:35–16:30"]
    assert [r["day"] for r in week["rows"]] == ["Mon", "Tue", "Wed", "Thu", "Fri"]  # a row for each day, the periods across
    periods = [c["field"] for c in week["columns"] if c["header"].startswith("P")]
    breaks = [c["field"] for c in week["columns"] if c["header"].split()[0] in ("Tea", "Lunch")]
    assert len(periods) == 7 and len(breaks) == 2
    assert all(r[f] == "—" for r in week["rows"] for f in periods) and all(r[f] == "" for r in week["rows"] for f in breaks)
    head = next(c["text"] for c in comps.values() if c["component"] == "Text" and "empty slots" in c.get("text", ""))
    assert "(105 slots)" in answer.parts[0].text and "105 empty slots" in head and context.state["step"] == 3  # 3 x 5 x 7
    buttons = [c["action"]["event"]["name"] for c in comps.values() if c["component"] == "Button"]
    assert buttons == ["step2_change", "step4_start"]


def test_saturday_is_a_column_when_the_week_is_mon_to_sat(screen_on):
    context = ready(count="1", days="Mon-Sat", periods=[("09:00", "10:00"), ("10:00", "11:00")])
    comps = comps_of(a2ui_messages(turn(context, "step3_start", {})))
    week = next(c for c in comps if c["component"] == "DataTable")
    assert [r["day"] for r in week["rows"]][-1] == "Sat" and len(week["rows"]) == 6 and len(week["columns"]) == 3


def test_a_placed_class_shows_in_its_slot(screen_on):
    context = ready(count="1")
    context.state["flow_timetable"] = {"1CSE01": {"classes": [{"subjectId": "MATHS", "day": "Tue", "start": "08:30", "end": "09:30",
                                                          "periods": [1], "rooms": [{"roomId": "A101"}]}], "teaching": []}}
    week = next(c for c in comps_of(a2ui_messages(turn(context, "step3_start", {}))) if c["component"] == "DataTable")
    tue = next(r for r in week["rows"] if r["day"] == "Tue")
    assert (tue["P1"], tue["P1_sub"]) == ("MATHS", "A101") and tue["P2"] == "—" and next(r for r in week["rows"] if r["day"] == "Mon")["P1"] == "—"


def test_step_3_needs_step_1_and_step_2_first(screen_on):
    context = Context(says="hi")
    assert "Step 1 comes first" in turn(context, "step3_start", {}).parts[0].text
    turn(context, "step1_details", {**DETAILS, "year": "1", "branches": "CSE"})
    turn(context, "step1_sections", {"count_CSE": "1", "students_CSE": "60"})
    context.state["inputs"] = combine_inputs.replace_kinds(context.state["inputs"], {"time_grid": []}, "none")
    agent_state.save_all(context.state)
    answer = turn(context, "step3_start", {})
    assert "Step 2" in answer.parts[0].text and context.state["step"] == 2


def test_change_times_goes_back_to_step_2_and_next_moves_to_step_4(screen_on):
    context = ready(count="1")
    turn(context, "step3_start", {})
    assert "Step 2" in turn(context, "step2_change", {}).parts[0].text
    assert "Step 4" in turn(context, "step4_start", {}).parts[0].text and context.state["step"] == 4


def test_twenty_sections_stay_well_under_the_size_limit(screen_on):
    import json
    context = ready(count="20")
    answer = turn(context, "step3_start", {})
    assert sum(len(json.dumps(m)) for m in a2ui_messages(answer)) < 200_000
    assert screens.free_slots(steps_common.section_weeks(context.state)) == 20 * 5 * 7
