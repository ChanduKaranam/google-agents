"""Step 2 of the six-step flow: the period times of the chosen year, and the one-tab panel switch."""
import pytest

pytest.importorskip("google.adk")

from timetable_builder.agent import callbacks  # noqa: E402
from timetable_builder.agent import state as agent_state  # noqa: E402
from timetable_builder.engine.data import combine_inputs  # noqa: E402
from timetable_builder.ui import screens  # noqa: E402

from support.agent import Context, a2ui_messages, run  # noqa: E402
from support.flow import buttons_first, table_rows  # noqa: E402
from support.flow import DETAILS, comps_of, ids_ok, model_of, paths, resolve, tab_list, turn  # noqa: E402
from support.flow import YEAR1, boxes  # noqa: E402


def after_step1(year="1"):
    context = Context(says="hi")
    turn(context, "step1_details", {**DETAILS, "year": year, "branches": "CSE"})
    turn(context, "step1_sections", {"count_CSE": "2", "students_CSE": "60"})
    return context


@pytest.mark.parametrize("year, first", [("1", "08:30"), ("2", "09:00"), ("4", "09:00")])
def test_the_form_is_filled_with_the_universitys_times_for_that_year(screen_on, year, first):
    context = after_step1(year)
    answer = turn(context, "step2_start", {})
    messages = a2ui_messages(answer)
    ids_ok(messages)
    model = model_of(messages)["step2"]
    assert model["s1"] == first and model["days"] == "Mon-Fri" and model["s10"] == "" and context.state["step"] == 2
    breaks = [(model[f"s{i}"], model[f"n{i}"]) for i in range(1, screens.MAX_SLOTS + 1) if model[f"b{i}"]]
    assert [name for _, name in breaks] == ["Tea break", "Lunch"] and not model["b1"]  # 7 periods and 2 breaks
    assert len([c for c in comps_of(messages) if c["component"] == "MaterialCheckbox"]) == screens.MAX_SLOTS
    for c in comps_of(messages):
        for path in paths(c.get("value")) + paths(c.get("action")) + paths(c.get("checked")):
            resolve(model_of(messages), path)


def test_next_saves_the_times_for_that_year_only_and_shows_the_day_with_its_breaks(screen_on):
    context = after_step1("1")
    other = {"year": 2, "working_days": "Mon-Fri", "period": "P1", "start": "09:00", "end": "10:00"}
    context.state["inputs"] = combine_inputs.add_input(context.state["inputs"], {"time_grid": [other]}, "older")
    agent_state.save_all(context.state)
    answer = turn(context, "step2_times", boxes(YEAR1, "Mon-Sat"))
    grid = agent_state.data_of(context.state)["time_grid"]
    mine = [r for r in grid if r["year"] == 1]
    assert [(r["start"], r["end"]) for r in mine] == YEAR1 and {r["working_days"] for r in mine} == {"Mon-Sat"}
    assert [r["period"] for r in mine] == [f"P{n}" for n in range(1, 8)]
    assert any(r["year"] == 2 for r in grid)  # another year's times are kept
    texts = [c.get("text", "") for c in comps_of(a2ui_messages(answer))]
    day = table_rows(answer)
    assert len(day) == 9 and day[:3] == [("P1", "08:30", "09:30"), ("P2", "09:30", "10:30"), ("☕ Tea break", "10:30", "10:45")]
    assert day[5] == ("🍽 Lunch", "12:45", "13:45") and "✅ Year 1 · Mon–Sat · 7 periods" in texts and buttons_first(answer)
    buttons = [c["action"]["event"]["name"] for c in comps_of(a2ui_messages(answer)) if c["component"] == "Button"]
    assert buttons == ["step2_change", "step3_start"]
    from timetable_builder.engine.scheduling.week import period_blocks
    assert len(period_blocks(mine, 2)) == 6 * 4  # the lab placer reads these times: 2-period blocks avoid the breaks


def test_change_reopens_the_form_with_the_saved_times(screen_on):
    context = after_step1("2")
    turn(context, "step2_times", boxes([("9:00", "10:00"), ("10:00", "11:00")]))
    model = model_of(a2ui_messages(turn(context, "step2_change", {})))["step2"]
    assert (model["s1"], model["e2"], model["s3"]) == ("09:00", "11:00", "")


@pytest.mark.parametrize("periods, words", [
    ([("09:00", "08:00")], "ends before it starts"),
    ([("09:00", "10:00"), ("09:30", "10:30")], "starts before the row above ends"),
    ([("25:00", "26:00")], "not a time"),
    ([("09:00", "")], "end is not a time"),
    ([], "at least one period"),
])
def test_wrong_times_are_asked_again_and_nothing_is_saved(screen_on, periods, words):
    context = after_step1("1")
    answer = turn(context, "step2_times", boxes(periods))
    assert words in answer.parts[0].text and not agent_state.data_of(context.state).get("time_grid")
    if periods:
        assert model_of(a2ui_messages(answer))["step2"]["s1"] == periods[0][0]  # what they typed stays in the box


def test_missing_working_days_are_asked():
    assert "choose the working days" in screens.read_times(boxes([("09:00", "10:00")], ""))[3]


def test_times_are_read_the_way_people_write_them():
    days, periods, _, problems = screens.read_times(boxes([("8.30", "9:30"), ("930", "10.30"), ("12:45", "1:45"), ("2", "2:55 pm")]))
    assert problems == [] and periods == [("08:30", "09:30"), ("09:30", "10:30"), ("12:45", "13:45"), ("14:00", "14:55")]


def test_one_tab_kept_up_to_date_is_the_default(screen_on):
    """Checked in GE on 11 Dec 2026: sending a surface again under the same id replaces that tab instead of opening one."""
    context = Context(says="hi")
    first = a2ui_messages(run(callbacks.read_uploads(context)))
    second = a2ui_messages(turn(context, "step1_details", {**DETAILS, "branches": "CSE"}))
    ids = [m["createSurface"]["surfaceId"] for m in first + second if "createSurface" in m]
    assert len(ids) == 2 and len(set(ids)) == 1


def slots(*rows, days="Mon-Fri"):
    """Boxes for step 2 rows: (start, end) for a period, (start, end, name) for a break."""
    values = {"days": days}
    for i, row in enumerate(rows, start=1):
        values[f"s{i}"], values[f"e{i}"] = row[0], row[1]
        values[f"b{i}"], values[f"n{i}"] = len(row) > 2, row[2] if len(row) > 2 else ""
    return values


def test_breaks_are_rows_with_their_own_names_shown_in_every_week(screen_on):
    context = after_step1("1")
    answer = turn(context, "step2_times", slots(("8:30", "9:30"), ("9:30", "10:30"), ("10:30", "10:50", "Snacks"),
                                                ("10:50", "11:50"), ("11:50", "12:50"), ("12:50", "1:30", ""), ("1:30", "2:30")))
    periods = [(r["start"], r["end"]) for r in agent_state.data_of(context.state)["time_grid"]]
    assert periods == [("08:30", "09:30"), ("09:30", "10:30"), ("10:50", "11:50"), ("11:50", "12:50"), ("13:30", "14:30")]
    day = table_rows(answer)
    assert ("☕ Snacks", "10:30", "10:50") in day and ("🍽 Lunch", "12:50", "13:30") in day  # a blank name: Lunch for 30 minutes or more
    week = tab_list(comps_of(a2ui_messages(turn(context, "step3_start", {}))))[0]
    rows = next(c for c in comps_of(a2ui_messages(turn(context, "step3_start", {}))) if c["id"] == week["child"])["rows"]
    assert [(r["period"], r["period_sub"]) for r in rows][2] == ("Snacks", "10:30–10:50")
    form = model_of(a2ui_messages(turn(context, "step2_change", {})))["step2"]
    assert (form["s3"], form["b3"], form["n3"]) == ("10:30", True, "Snacks") and (form["n6"], form["b6"]) == ("Lunch", True)


def test_a_ticked_break_never_becomes_a_period_and_rows_must_not_overlap(screen_on):
    context = after_step1("1")
    turn(context, "step2_times", slots(("9:00", "10:00"), ("10:00", "10:15", "Tea"), ("10:15", "11:15")))
    assert len(agent_state.data_of(context.state)["time_grid"]) == 2
    answer = turn(context, "step2_times", slots(("9:00", "10:00"), ("9:50", "10:15", "Tea"), ("10:15", "11:15")))
    assert "row 2 (the break): starts before the row above ends" in answer.parts[0].text
    model = model_of(a2ui_messages(answer))["step2"]
    assert (model["b2"], model["n2"]) == (True, "Tea")  # what was typed comes back


def test_the_break_name_box_is_locked_until_break_is_ticked(screen_on):
    messages = a2ui_messages(turn(after_step1("1"), "step2_start", {}))
    model = model_of(messages)
    for c in comps_of(messages):
        if c["component"] == "MaterialInput" and c["label"] == "Break name":
            row = c["value"]["path"].removeprefix("/step2/n")
            assert c["disabled"] == {"call": "not", "args": {"value": {"path": f"/step2/b{row}"}}, "returnType": "boolean"}
            resolve(model, c["disabled"]["args"]["value"]["path"])
