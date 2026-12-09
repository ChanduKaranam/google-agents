import copy

from builder.checker import check
from builder.lab_placer import place_labs
from test_lab_model import GRID, base


def lab_subject(code, short, ppw=2):
    return {"programme": "CSE", "semester": 1, "subject_code": code, "short_name": short, "type": "lab", "periods_per_week": ppw, "block_periods": 2}


def data(sections=2, rooms_per_lab=2, hours=4):
    d = base()
    d["sections"] = [{"section": f"1CSE0{n}", "programme": "CSE", "year": 1, "semester": 1, "cycle": "Physics", "students": 60, "lab_batches": 2}
                     for n in range(1, sections + 1)]
    d["subjects"] = [lab_subject("26BEPHY106", "PHYL"), lab_subject("26BEMAT106", "MATL")]
    d["labs"] = [{"lab_name": "Physics lab", "short_name": "PHYL", "programme": "CSE", "rooms": [f"LA{n}" for n in range(1, rooms_per_lab + 1)], "batch_limit": 30},
                 {"lab_name": "Maths lab", "short_name": "MATL", "programme": "CSE", "rooms": [f"LB{n}" for n in range(1, rooms_per_lab + 1)], "batch_limit": 30}]
    d["rooms"] = [{"room": r, "type": "lab", "seats": 30} for lab in d["labs"] for r in lab["rooms"]]
    d["faculty"] = [{"faculty_id": f"T00{n}", "name": f"Teacher {n}", "lab_subjects": [code], "lab_hours": hours}
                    for n, code in [(1, "26BEPHY106"), (2, "26BEPHY106"), (3, "26BEMAT106"), (4, "26BEMAT106")]]
    return d


def classes(result):
    return [(code, c) for code, s in result["sections"].items() for c in s["classes"]]


def verified(result, d):
    types = {s["short_name"]: "lab" for s in d["subjects"]}
    limits = {f["faculty_id"]: {"lab": f["lab_hours"]} for f in d["faculty"]}
    return check(result["sections"], types, limits)


def test_every_lab_is_placed_and_the_clash_checker_finds_nothing():
    d = data()
    result = place_labs(d)
    assert result["unplaced"] == [] and result["ok"] is True and result["problems"] == []
    assert verified(result, d) == []
    assert sum(len(c["periods"]) for _, c in classes(result)) == 2 * 2 * 2  # 2 sections x 2 labs x 2 periods, run once for both batches


def test_the_same_input_gives_the_same_timetable():
    assert place_labs(data()) == place_labs(copy.deepcopy(data()))


def test_batches_run_at_the_same_time_in_different_rooms_when_they_can():
    result = place_labs(data(sections=1))
    phyl = next(c for _, c in classes(result) if c["subjectId"] == "PHYL")
    assert "batch" not in phyl and phyl["periods"] in ([1, 2], [3, 4], [5, 6])
    assert sorted(r["batch"] for r in phyl["rooms"]) == ["B1", "B2"] and len({r["roomId"] for r in phyl["rooms"]}) == 2


def test_batches_go_one_after_another_when_there_is_only_one_room():
    d = data(sections=1, rooms_per_lab=1)
    result = place_labs(d)
    phyl = [c for _, c in classes(result) if c["subjectId"] == "PHYL"]
    assert sorted(c["batch"] for c in phyl) == ["B1", "B2"] and len({(c["day"], c["start"]) for c in phyl}) == 2
    assert result["unplaced"] == [] and verified(result, d) == []


def test_one_teacher_takes_a_batch_for_the_whole_week_and_each_batch_has_its_own():
    d = data(sections=1)
    d["subjects"][0]["periods_per_week"] = 4  # two sessions a week
    result = place_labs(d)
    teaching = [t for t in result["sections"]["1CSE01"]["teaching"] if t["subjectId"] == "PHYL"]
    assert sorted(t["batch"] for t in teaching) == ["B1", "B2"] and len({t["facultyId"] for t in teaching}) == 2
    assert len([c for _, c in classes(result) if c["subjectId"] == "PHYL"]) == 2


def test_a_section_with_one_batch_has_no_batch_name():
    d = data(sections=1)
    d["sections"][0].update(lab_batches=1, students=30)
    result = place_labs(d)
    assert result["unplaced"] == [] and classes(result) and all(r["batch"] == "" and len(c["rooms"]) == 1 for _, c in classes(result) for r in c["rooms"])
    assert {t["batch"] for t in result["sections"]["1CSE01"]["teaching"]} == {""}


def test_a_batch_is_never_in_two_labs_at_once():
    d = data(sections=1, rooms_per_lab=1)
    assert verified(place_labs(d), d) == []


def test_a_teacher_over_their_limit_leaves_the_lab_unplaced_with_the_reason():
    d = data(sections=2, hours=2)  # each teacher can take one batch of one section: 4 PHYL batches, 2 teachers
    result = place_labs(d)
    reasons = {u["reason_code"] for u in result["unplaced"]}
    assert result["ok"] is False and reasons == {"teacher_limit"}
    assert {(u["section"], u["subject"]) for u in result["unplaced"]} <= {("1CSE01", "PHYL"), ("1CSE02", "PHYL"), ("1CSE01", "MATL"), ("1CSE02", "MATL")}
    assert "limit" in result["unplaced"][0]["reason"]
    assert verified(result, d) == []  # what was placed is still clash free


def test_a_lab_nobody_can_teach_is_unplaced_and_says_so():
    d = data(sections=1)
    d["faculty"] = [f for f in d["faculty"] if f["lab_subjects"] != ["26BEMAT106"]]
    result = place_labs(d)
    assert {u["reason_code"] for u in result["unplaced"]} == {"no_teacher"} and {u["subject"] for u in result["unplaced"]} == {"MATL"}
    assert [c["subjectId"] for _, c in classes(result)] == ["PHYL"]


def test_too_few_rooms_for_all_the_sections_is_unplaced_with_a_room_reason():
    d = data(sections=8, rooms_per_lab=1, hours=40)  # 8 sections x 2 batches in one room: 16 blocks, only 15 exist
    d["faculty"] += [{"faculty_id": f"X{n}", "name": "x", "lab_subjects": ["26BEPHY106", "26BEMAT106"], "lab_hours": 40} for n in range(10)]
    result = place_labs(d)
    assert result["unplaced"] and {u["reason_code"] for u in result["unplaced"]} == {"no_room"}
    assert all(u["blocked_by"]["room"] > 0 for u in result["unplaced"]) and verified(result, d) == []


def test_a_room_too_small_for_a_batch_is_not_used():
    d = data(sections=1)
    d["rooms"][0]["seats"] = 10
    result = place_labs(d)
    used = {r["roomId"] for _, c in classes(result) for r in c["rooms"]}
    assert "LA1" not in used and used and result["unplaced"] == []


def test_a_room_with_unknown_seats_is_used():
    d = data(sections=1)
    for row in d["rooms"]:
        del row["seats"]
    assert place_labs(d)["unplaced"] == []


def test_a_lab_that_does_not_fit_any_time_is_unplaced_with_a_time_reason():
    d = data(sections=1)
    result = place_labs(d, windows=[("08:30", "09:30")])  # no window holds a 2-period block
    assert {u["reason_code"] for u in result["unplaced"]} == {"no_block"} and result["sections"]["1CSE01"]["classes"] == []


def test_windows_limit_where_labs_are_placed():
    result = place_labs(data(sections=2), windows=[("10:45", "12:45"), ("13:45", "15:45")])
    assert result["unplaced"] == [] and {c["start"] for _, c in classes(result)} <= {"10:45", "13:45"}


def test_a_sections_labs_are_spread_over_different_days_when_possible():
    d = data(sections=1)
    result = place_labs(d)
    days = [c["day"] for _, c in classes(result)]
    assert len(set(days)) == len(days)


def test_fixed_classes_are_kept_and_everything_else_works_around_them():
    d = data(sections=2)
    first = place_labs(d, sections=["1CSE01"])
    second = place_labs(d, sections=["1CSE02"], fixed=first["sections"])
    assert set(second["sections"]) == {"1CSE02"} and second["unplaced"] == []
    both = {**first["sections"], **second["sections"]}
    types = {"PHYL": "lab", "MATL": "lab"}
    assert check(both, types, {f["faculty_id"]: {"lab": f["lab_hours"]} for f in d["faculty"]}) == [] and second["problems"] == []


def test_a_room_booked_by_a_fixed_class_is_not_used_at_that_time():
    d = data(sections=1, rooms_per_lab=1)
    other = {"1CSE09": {"classes": [{"day": "Mon", "periods": [1, 2], "start": "08:30", "end": "10:30", "subjectId": "PHYL",
                                     "rooms": [{"batch": "", "roomId": "LA1"}]}], "teaching": [{"subjectId": "PHYL", "batch": "", "facultyId": "T009"}]}}
    result = place_labs(d, fixed=other)
    assert result["unplaced"] == [] and result["problems"] == []
    assert not [c for _, c in classes(result) if c["day"] == "Mon" and c["start"] == "08:30" and any(r["roomId"] == "LA1" for r in c["rooms"])]


def test_fixed_classes_count_towards_teacher_limits():
    d = data(sections=2, hours=2)
    first = place_labs(d, sections=["1CSE01"])
    second = place_labs(d, sections=["1CSE02"], fixed=first["sections"])
    assert second["unplaced"] and verified({"sections": {**first["sections"], **second["sections"]}}, d) == []


def test_the_input_is_never_changed():
    d, fixed = data(), place_labs(data(sections=1))["sections"]
    before = (copy.deepcopy(d), copy.deepcopy(fixed))
    place_labs(d, sections=["1CSE02"], fixed=fixed)
    assert (d, fixed) == before


def test_a_problem_from_the_model_is_reported_as_unplaced():
    d = data(sections=1)
    d["labs"][0]["short_name"] = "CHEL"
    result = place_labs(d)
    assert [(u["subject"], u["reason_code"]) for u in result["unplaced"]] == [("PHYL", "no_lab")]


def test_each_year_uses_its_own_time_grid():
    d = data(sections=1)
    d["sections"][0]["year"] = 2
    d["time_grid"] += [{**r, "year": 2} for r in GRID if r["period"] in ("P5", "P6")]  # year 2 has only one block a day
    result = place_labs(d)
    assert {c["start"] for _, c in classes(result)} == {"13:45"} and len({c["day"] for _, c in classes(result)}) == 2
    assert result["unplaced"] == []


def test_a_year_with_no_grid_is_unplaced_with_a_clear_reason():
    d = data(sections=1)
    d["sections"][0]["year"] = 3
    assert {u["reason_code"] for u in place_labs(d)["unplaced"]} == {"no_time_grid"}


def day_hours(result):
    from collections import Counter
    hours = Counter()
    for code, s in result["sections"].items():
        for c in s["classes"]:
            for t in s["teaching"]:
                if t["subjectId"] == c["subjectId"] and (not c.get("batch") or t["batch"] == c["batch"]):
                    hours[t["facultyId"], c["day"]] += len(c["periods"])
    return hours


def test_a_teacher_is_never_over_their_daily_limit():
    d = data(sections=3, hours=40)
    for f in d["faculty"]:
        f["max_hours_per_day"] = 2
    d["faculty"] += [{"faculty_id": "X1", "name": "x", "lab_subjects": ["26BEPHY106", "26BEMAT106"], "lab_hours": 40, "max_hours_per_day": 2}]
    result = place_labs(d)
    assert classes(result) and max(day_hours(result).values()) <= 2


def test_a_lab_blocked_only_by_the_daily_limit_says_so():
    d = data(sections=1, hours=40)
    d["faculty"] = [f for f in d["faculty"] if f["faculty_id"] in ("T001", "T003")]  # one teacher for each lab
    d["faculty"][0]["max_hours_per_day"] = 1  # a 2-period lab block can never fit under 1 hour a day
    result = place_labs(d)
    assert {u["reason_code"] for u in result["unplaced"]} == {"teacher_day"} and "daily" in result["unplaced"][0]["reason"]


def test_hours_a_teacher_already_has_in_fixed_classes_count_towards_the_daily_limit():
    d = data(sections=2, hours=40)
    for f in d["faculty"]:
        f["max_hours_per_day"] = 2
    first = place_labs(d, sections=["1CSE01"])
    second = place_labs(d, sections=["1CSE02"], fixed=first["sections"])
    both = {"sections": {**first["sections"], **second["sections"]}}
    assert max(day_hours(both).values()) <= 2


def test_a_batch_keeps_its_teacher_but_a_second_session_is_refused_when_that_is_over_the_daily_limit():
    d = data(sections=1, hours=40)
    d["subjects"][0]["periods_per_week"] = 4  # two sessions a week for PHYL
    for row in d["time_grid"]:
        row["working_days"] = "Mon"  # only one day, so both sessions would land on it
    for f in d["faculty"]:
        f["max_hours_per_day"] = 2
    result = place_labs(d)
    assert [u["reason_code"] for u in result["unplaced"] if u["subject"] == "PHYL"] and \
        {u["reason_code"] for u in result["unplaced"] if u["subject"] == "PHYL"} == {"teacher_day"}
    assert max(day_hours(result).values()) <= 2
