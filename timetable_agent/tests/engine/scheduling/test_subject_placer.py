"""The subject placer (flow step 4): each section's subjects in its week, no teachers or rooms yet."""
from collections import Counter

from timetable_builder.engine.data import setup
from timetable_builder.engine.scheduling.subject_placer import block_of, branch_subjects, label, place_subjects
from timetable_builder.engine.scheduling.week import period_blocks

SCOPE = {"year": 1, "semester": 1, "branches": ["CSE"], "cycle": ""}


def subject(name, periods, kind="theory", programme="CSE", **more):
    return {"programme": programme, "name": name, "type": kind, "periods_per_week": periods, **more}


def data_with(subjects, count=2):
    return {"sections": setup.make_sections(1, 1, "CSE", count, 60), "time_grid": setup.standard_time_grid(1), "subjects": subjects}


CSE = [subject("Maths", 3), subject("Physics", 2), subject("C programming", 3), subject("Physics lab", 2, "lab"),
       subject("C lab", 2, "lab"), subject("English", 2)]


def test_only_the_chosen_branch_and_semester_count():
    rows = [subject("Maths", 3), subject("Maths", 3, programme="ECE"), subject("Old", 2, semester=2), subject("Open", 2, semester=None),
            subject("Now", 2, semester=1)]
    assert [r["name"] for r in branch_subjects({"subjects": rows}, SCOPE)] == ["Maths", "Open", "Now"]
    cycle = [subject("A", 2, cycle="Physics"), subject("B", 2, cycle="Chemistry"), subject("C", 2)]
    assert [r["name"] for r in branch_subjects({"subjects": cycle}, {**SCOPE, "cycle": "physics"})] == ["A", "B", "C"]  # never the cycle


def test_every_subject_gets_its_periods_and_nothing_overlaps():
    data = data_with(CSE)
    result = place_subjects(data, SCOPE, data["sections"])
    assert not result["unplaced"]
    for section in ("1CSE01", "1CSE02"):
        classes = result["timetable"][section]["classes"]
        periods = Counter()
        for c in classes:
            periods[c["subjectId"]] += len(c["periods"])
        assert periods == {label(s): s["periods_per_week"] for s in CSE}
        slots = [(c["day"], n) for c in classes for n in c["periods"]]
        assert len(slots) == len(set(slots))
    assert result["load"]["1CSE01"] == (14, 35)


def test_a_lab_is_two_periods_in_a_row_that_never_cross_a_break_and_theory_is_on_different_days():
    data = data_with(CSE, count=1)
    classes = place_subjects(data, SCOPE, data["sections"])["timetable"]["1CSE01"]["classes"]
    runs = {(b["day"], tuple(b["periods"])) for b in period_blocks(data["time_grid"], 2)}
    for c in classes:
        if c["type"] == "lab":
            assert (c["day"], tuple(c["periods"])) in runs
    maths = [c["day"] for c in classes if c["subjectId"] == "Maths"]
    assert len(maths) == 3 and len(set(maths)) == 3


def test_sections_do_not_all_get_the_same_week():
    data = data_with(CSE, count=3)
    weeks = place_subjects(data, SCOPE, data["sections"])["timetable"]
    firsts = [[(c["day"], c["start"], c["subjectId"]) for c in weeks[s]["classes"]] for s in ("1CSE01", "1CSE02", "1CSE03")]
    assert firsts[0] != firsts[1] != firsts[2]


def test_more_periods_than_the_week_has_are_listed_with_a_reason_and_a_missing_count_too():
    data = data_with([subject(f"S{n}", 6) for n in range(7)] + [subject("No count", None)], count=1)
    result = place_subjects(data, SCOPE, data["sections"])
    reasons = Counter(u["reason"].split(" left")[0] for u in result["unplaced"])
    assert reasons["periods a week is not given"] == 1 and reasons["no free run of 1 period"] == 42 - 35
    assert sum(len(c["periods"]) for c in result["timetable"]["1CSE01"]["classes"]) == 35


def test_the_same_input_gives_the_same_weeks_and_labels_stay_apart():
    data = data_with(CSE)
    assert place_subjects(data, SCOPE, data["sections"]) == place_subjects(data, SCOPE, data["sections"])
    assert label(subject("Problem solving using C", 3)) != label(subject("Problem solving using C lab", 2, "lab"))
    assert label(subject("Graphics", 2, "lab")) == "Graphics lab" and block_of(subject("X", 3, block_periods=3)) == 3


def test_a_subject_is_not_twice_on_one_day_while_another_day_is_still_free_of_it():
    data = data_with([subject("Lab A", 2, "lab"), subject("Lab B", 2, "lab"), subject("Five", 5)], count=1)
    days = [c["day"] for c in place_subjects(data, SCOPE, data["sections"])["timetable"]["1CSE01"]["classes"] if c["subjectId"] == "Five"]
    assert sorted(days) == sorted(["Mon", "Tue", "Wed", "Thu", "Fri"])


def classes_of(subjects, count=1, section="1CSE01"):
    data = data_with(subjects, count=count)
    result = place_subjects(data, SCOPE, data["sections"])
    return result["timetable"][section]["classes"], dict(result["rules"])


def rules_of(subjects, count=1):
    return classes_of(subjects, count)[1]


RULE = {"hours": "must: every subject gets its periods a week", "lab": "must: a lab is 2 periods in a row with no break between",
        "friday": "preferred: no theory on Friday afternoon (labs are fine)", "late": "preferred: library, sports and CAM in the late afternoon",
        "double": "must: a section never has two classes at once"}


def test_theory_is_one_period_a_lab_two_in_a_row_and_a_block_column_wins():
    classes, rules = classes_of(CSE)
    sizes = {c["subjectId"]: len(c["periods"]) for c in classes}
    assert sizes["English"] == 1 and sizes["Maths"] == 1 and sizes["C lab"] == 2 and rules[RULE["lab"]] and rules[RULE["double"]]
    blocked, _ = classes_of([subject("English", 2, block_periods=2)])
    assert [len(c["periods"]) for c in blocked] == [2]


def test_a_lab_never_runs_across_a_break():
    classes, rules = classes_of([subject(f"Lab {n}", 2, "lab") for n in range(10)])
    runs = {(b["day"], tuple(b["periods"])) for b in period_blocks(data_with([])["time_grid"], 2)}
    assert len(classes) == 10 and all((c["day"], tuple(c["periods"])) in runs for c in classes) and rules[RULE["lab"]]


def test_labs_go_on_different_days_when_they_can():
    classes, _ = classes_of([subject(f"Lab {n}", 2, "lab") for n in range(4)] + [subject("Maths", 3)])
    assert len({c["day"] for c in classes if c["type"] == "lab"}) == 4


def test_theory_avoids_friday_afternoon_and_says_so_when_it_cannot():
    classes, rules = classes_of(CSE)
    assert not [c for c in classes if c["day"] == "Fri" and c["start"] >= "13:45" and c["type"] == "theory"] and rules[RULE["friday"]]
    full, rules = classes_of([subject(f"S{n}", 5) for n in range(7)])
    assert any(c["day"] == "Fri" and c["start"] >= "13:45" for c in full) and not rules[RULE["friday"]]


def test_a_nearly_full_week_of_theory_still_keeps_friday_afternoon_free_of_theory():
    classes, rules = classes_of([subject(f"S{n}", 4) for n in range(8)])
    assert sum(len(c["periods"]) for c in classes) == 32 and rules[RULE["friday"]]


def test_labs_may_go_on_friday_afternoon():
    classes, rules = classes_of([subject(f"Lab {n}", 2, "lab") for n in range(15)])
    assert len(classes) == 15 and rules[RULE["friday"]]


def test_library_sports_and_cam_go_in_the_late_afternoon():
    classes, rules = classes_of(CSE + [subject("Library", 1), subject("Sports", 1), subject("CAM", 1)])
    late = [c for c in classes if c["subjectId"] in ("Library", "Sports", "CAM")]
    assert len(late) == 3 and all(c["start"] >= "14:40" for c in late) and rules[RULE["late"]]
    assert RULE["late"] not in rules_of(CSE)  # listed only when there is such a subject


def test_names_are_shown_in_full():
    assert label(subject("Design thinking and Innovation", 3)) == "Design thinking and Innovation"
    assert label(subject("Computer aided Engineering Graphics", 2, "lab")) == "Computer aided Engineering Graphics lab"
    assert label(subject("Problem solving using C lab", 2, "lab")) == "Problem solving using C lab"


def test_labs_go_after_lunch_and_theory_fills_the_morning():
    classes, _ = classes_of([subject(f"Lab {n}", 2, "lab") for n in range(4)] + [subject(f"S{n}", 3) for n in range(6)])
    assert all(c["start"] >= "13:45" for c in classes if c["type"] == "lab")
    assert all(c["start"] < "13:00" for c in classes if c["type"] == "theory")  # 18 periods fit in 20 mornings
    assert len({c["day"] for c in classes if c["type"] == "lab"}) == 4


def test_a_sixth_lab_goes_in_the_morning_and_library_still_goes_late():
    classes, rules = classes_of([subject(f"Lab {n}", 2, "lab") for n in range(6)] + [subject("Library", 1), subject("Maths", 3)])
    assert sum(c["start"] >= "13:45" for c in classes if c["type"] == "lab") == 5  # one run of two a day after lunch
    assert rules[RULE["late"]] and all(rules.values())


def test_with_no_lunch_break_labs_are_placed_as_before():
    data = data_with(CSE, count=1)
    data["time_grid"] = [{"year": 1, "period": i, "start": f"{8 + i:02d}:00", "end": f"{9 + i:02d}:00", "working_days": "Mon-Fri"} for i in range(1, 6)]
    result = place_subjects(data, SCOPE, data["sections"])
    assert not result["unplaced"]
    from timetable_builder.engine.scheduling.rules import labs_after_lunch
    assert labs_after_lunch(data["time_grid"], data["sections"], result["timetable"]) == (0, 0)


def test_theory_goes_in_the_morning_of_a_lab_day_before_the_afternoon_of_an_emptier_day():
    classes, _ = classes_of([subject(f"Lab {n}", 2, "lab") for n in range(3)] + [subject(f"S{n}", 3) for n in range(6)])
    assert all(c["start"] < "13:00" for c in classes if c["type"] == "theory")
