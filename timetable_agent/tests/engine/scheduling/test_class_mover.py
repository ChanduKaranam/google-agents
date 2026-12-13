"""Moving or adding one class where the coordinator asks (steps 4-6), with the pushed-out classes placed again by the rules."""
import copy

from timetable_builder.engine.data import setup
from timetable_builder.engine.scheduling.class_mover import put_class, section_problems
from timetable_builder.engine.scheduling.subject_placer import place_subjects

SCOPE = {"year": 1, "semester": 1, "branches": ["CSE"], "cycle": ""}


def subject(name, periods, kind="theory"):
    return {"programme": "CSE", "name": name, "subject_code": name[:3].upper(), "type": kind, "periods_per_week": periods}


def setting(*subjects):
    data = {"sections": setup.make_sections(1, 1, "CSE", 1, 60), "time_grid": setup.standard_time_grid(1), "subjects": list(subjects)}
    return data, data["sections"][0], place_subjects(data, SCOPE, data["sections"])["timetable"]


def at(week, name, day=None):
    return [(c["day"], c["periods"]) for c in week["1CSE01"]["classes"] if c["subjectId"] == name and (day is None or c["day"] == day)]


def slot(week, day, period):
    return [c["subjectId"] for c in week["1CSE01"]["classes"] if c["day"] == day and period in c["periods"]]


def test_a_class_moves_to_a_free_slot_and_keeps_its_periods_a_week():
    data, section, week = setting(subject("Maths", 3), subject("Physics", 2))
    before = copy.deepcopy(week)
    free = next((d, p) for d in ("Mon", "Tue", "Wed", "Thu") for p in range(1, 8) if not slot(week, d, p)
                and not at(week, "Maths", d))
    done = put_class(data, section, week, "maths", free[0], f"P{free[1]}", scope=SCOPE)
    assert done["ok"] and not done["broken"] and week == before  # the week given is not changed
    assert len(at(done["timetable"], "Maths")) == 3 and (free[0], [free[1]]) in at(done["timetable"], "Maths")
    assert "Maths moved from" in done["message"]


def test_a_class_in_the_asked_slot_is_placed_again_keeping_the_rules():
    data, section, week = setting(subject("Maths", 3), subject("Physics", 3), subject("Chemistry", 3))
    day, period = week["1CSE01"]["classes"][0]["day"], week["1CSE01"]["classes"][0]["periods"][0]
    there = slot(week, day, period)[0]
    other = next(c for c in week["1CSE01"]["classes"] if c["subjectId"] != there and c["day"] != day)
    done = put_class(data, section, week, other["subjectId"], day, f"P{period}", scope=SCOPE)
    assert done["ok"] and slot(done["timetable"], day, period) == [other["subjectId"]]
    assert len(at(done["timetable"], there)) == 3 and len(done["moved"]) == 2  # pushed out, placed again
    assert not done["broken"] and not section_problems(data, section, done["timetable"]["1CSE01"]["classes"])


def test_a_move_that_breaks_a_rule_is_kept_and_the_rule_is_said():
    data, section, week = setting(subject("Maths", 3), subject("Physics", 2))
    free = next(p for p in (5, 6, 7) if not slot(week, "Fri", p))
    done = put_class(data, section, week, "Maths", "Fri", f"P{free}", scope=SCOPE)
    assert done["ok"] and done["broken"] == ["Maths (theory) on Friday afternoon"]


def test_a_lab_needs_two_periods_in_a_row_with_no_break():
    data, section, week = setting(subject("C lab", 2, "lab"), subject("Maths", 3))
    no_run = put_class(data, section, week, "C lab", "Tue", "P4", scope=SCOPE)  # lunch comes after P4
    assert not no_run["ok"] and "2 periods in a row" in no_run["error"]
    late = put_class(data, section, week, "C lab", "Fri", "P6", scope=SCOPE)  # labs are fine on Friday afternoon
    assert late["ok"] and not late["broken"]


def test_add_gives_an_extra_period_and_unknown_subjects_are_refused():
    data, section, week = setting(subject("Maths", 3), subject("Kannada", 1))
    day = next(d for d in ("Mon", "Tue", "Wed", "Thu") if not at(week, "Kannada", d))
    free = next(p for p in range(1, 8) if not slot(week, day, p))
    done = put_class(data, section, week, "Kannada", day, f"P{free}", mode="add", scope=SCOPE)
    assert done["ok"] and len(at(done["timetable"], "Kannada")) == 2 and done["message"].startswith("Extra Kannada")
    assert not put_class(data, section, week, "Biology", day, "P1", scope=SCOPE)["ok"]
    assert not put_class(data, section, week, "Maths", "Sun", "P1", scope=SCOPE)["ok"]


def test_open_slots_lists_every_run_of_the_day_and_leaves_a_class_already_there_alone():
    data, section, week = setting(subject("Maths", 3), subject("C lab", 2, "lab"))
    from timetable_builder.engine.scheduling.class_mover import open_slots
    (lab_day, periods), = at(week, "C lab")
    other = next(d for d in ("Mon", "Tue", "Wed", "Thu") if d != lab_day)
    slots, error = open_slots(data, section, week, "C lab", other, scope=SCOPE)
    assert not error and slots and all(d == other and source == lab_day for d, _, source in slots)
    assert "P4" not in [p for _, p, _ in slots]  # lunch comes after P4: no two in a row there
    none, error = open_slots(data, section, week, "C lab", lab_day, scope=SCOPE)
    assert none == [] and "already on" in error
    again, _ = open_slots(data, section, week, "C lab", lab_day, scope=SCOPE, same_day=True)
    assert again and (lab_day, f"P{periods[0]}", lab_day) not in again
    assert {d for d, _, _ in open_slots(data, section, week, "C lab", "", scope=SCOPE)[0]} >= {"Mon", "Fri"}
    assert "working day" in open_slots(data, section, week, "C lab", "Sun", scope=SCOPE)[1]
    assert "not in" in open_slots(data, section, week, "Biology", "Mon", scope=SCOPE)[1]


def test_best_slots_takes_the_clean_one_that_moves_the_fewest_classes():
    from timetable_builder.engine.scheduling.class_mover import best_slots
    quick = {"a": {"ok": True, "broken": ["clash"], "moved": [1]}, "b": {"ok": True, "broken": [], "moved": [1, 2]},
             "c": {"ok": True, "broken": [], "moved": [1]}, "d": {"ok": True, "broken": [], "moved": [1]}}
    full = {**quick, "c": {"ok": True, "broken": ["no room"], "moved": [1]}}
    found, why = best_slots("abcd", quick.get, full.get)
    assert [s for s, _ in found] == ["d"] and why == {"a": "clash", "c": "no room"}
    assert [s for s, _ in best_slots("abcd", quick.get, full.get, most=3)[0]] == ["d", "b"]
