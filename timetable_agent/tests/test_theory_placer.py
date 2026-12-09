import copy
from collections import Counter

from builder.checker import check
from builder.lab_placer import place_labs
from builder.theory_placer import place_theory
from test_lab_model import GRID


def subject(code, short, ppw, block=1, kind="theory"):
    return {"programme": "CSE", "semester": 1, "subject_code": code, "short_name": short, "type": kind, "periods_per_week": ppw, "block_periods": block}


def teacher(fid, codes, hours=20, per_day=6):
    return {"faculty_id": fid, "name": fid, "theory_subjects": codes, "theory_hours": hours, "lab_hours": 4, "max_hours_per_day": per_day}


def data(sections=2, hours=20, per_day=6):
    return {
        "time_grid": [dict(r) for r in GRID],
        "sections": [{"section": f"1CSE0{n}", "programme": "CSE", "year": 1, "semester": 1, "cycle": "Physics", "students": 60, "lab_batches": 2}
                     for n in range(1, sections + 1)],
        "subjects": [subject("P", "PHY", 4), subject("M", "MAT", 4), subject("E", "ENG", 2, 2), subject("L", "LIB", 1, kind="activity")],
        "labs": [], "rooms": [],
        "faculty": [teacher("T1", ["P"], hours, per_day), teacher("T2", ["P"], hours, per_day), teacher("T3", ["M"], hours, per_day),
                    teacher("T4", ["M"], hours, per_day), teacher("T5", ["E"], hours, per_day)],
    }


def items(result):
    return [(code, c) for code, s in result["sections"].items() for c in s["classes"]]


def types(d):
    return {s["short_name"]: s["type"] for s in d["subjects"]}


def limits(d):
    return {f["faculty_id"]: {"theory": f["theory_hours"], "lab": f["lab_hours"]} for f in d["faculty"]}


def test_every_hour_is_placed_and_the_clash_checker_finds_nothing():
    d = data()
    result = place_theory(d)
    assert result["unplaced"] == [] and result["ok"] is True and result["problems"] == []
    assert check(result["sections"], types(d), limits(d)) == []
    for code in result["sections"]:
        got = Counter()
        for c in result["sections"][code]["classes"]:
            got[c["subjectId"]] += len(c["periods"])
        assert got == {"PHY": 4, "MAT": 4, "ENG": 2, "LIB": 1}


def test_the_same_input_gives_the_same_timetable():
    assert place_theory(data()) == place_theory(copy.deepcopy(data()))


def test_one_teacher_takes_a_subject_in_a_section_all_week():
    result = place_theory(data(sections=1))
    teaching = result["sections"]["1CSE01"]["teaching"]
    assert sorted((t["subjectId"], t["batch"]) for t in teaching) == [("ENG", ""), ("MAT", ""), ("PHY", "")]
    assert all(t["facultyId"] for t in teaching) and "LIB" not in {t["subjectId"] for t in teaching}


def test_teachers_are_shared_out_by_spare_hours():
    result = place_theory(data(sections=2))
    who = {(code, t["subjectId"]): t["facultyId"] for code, s in result["sections"].items() for t in s["teaching"]}
    assert who["1CSE01", "PHY"] != who["1CSE02", "PHY"] and who["1CSE01", "MAT"] != who["1CSE02", "MAT"]


def test_english_is_two_consecutive_periods_with_no_break_between():
    result = place_theory(data(sections=1))
    eng = [c for _, c in items(result) if c["subjectId"] == "ENG"]
    assert len(eng) == 1 and eng[0]["periods"] in ([1, 2], [3, 4], [5, 6])


def test_a_subject_is_on_different_days_when_it_can_be():
    result = place_theory(data(sections=1))
    phy = [c["day"] for _, c in items(result) if c["subjectId"] == "PHY"]
    assert len(phy) == 4 and len(set(phy)) == 4


def test_a_subject_may_repeat_on_a_day_when_it_has_more_periods_than_days():
    d = data(sections=1)
    d["subjects"][0]["periods_per_week"] = 6
    d["faculty"][0]["theory_hours"] = 6
    result = place_theory(d)
    assert result["unplaced"] == [] and len([c for _, c in items(result) if c["subjectId"] == "PHY"]) == 6


def test_classes_have_no_rooms_yet():
    assert all(c["rooms"] == [] for _, c in items(place_theory(data())))


def test_a_teacher_is_never_over_the_daily_limit():
    d = data(sections=2, per_day=2)
    result = place_theory(d)
    per_day = Counter()
    for code, s in result["sections"].items():
        who = {t["subjectId"]: t["facultyId"] for t in s["teaching"]}
        for c in s["classes"]:
            if c["subjectId"] in who:
                per_day[who[c["subjectId"]], c["day"]] += len(c["periods"])
    assert per_day and max(per_day.values()) <= 2


def test_a_teacher_with_too_few_hours_leaves_the_subject_unplaced_with_the_reason():
    d = data(sections=1, hours=1)
    result = place_theory(d)
    assert {u["reason_code"] for u in result["unplaced"]} == {"teacher_limit"} and result["ok"] is False
    assert {u["subject"] for u in result["unplaced"]} == {"PHY", "MAT", "ENG"}
    assert "hours" in result["unplaced"][0]["reason"] and result["problems"] == []


def test_a_subject_nobody_can_teach_is_unplaced_and_says_so():
    d = data(sections=1)
    d["faculty"] = [f for f in d["faculty"] if f["theory_subjects"] != ["M"]]
    result = place_theory(d)
    assert [(u["subject"], u["reason_code"]) for u in result["unplaced"]] == [("MAT", "no_teacher")]
    assert "MAT" not in {c["subjectId"] for _, c in items(result)}


def test_a_section_with_more_hours_than_periods_is_unplaced_with_a_space_reason():
    d = data(sections=1)
    d["subjects"].append(subject("X", "SCI", 20))
    d["faculty"].append(teacher("T9", ["X"], hours=40, per_day=8))
    result = place_theory(d)
    assert result["unplaced"] and {u["reason_code"] for u in result["unplaced"]} == {"no_space"}
    assert check(result["sections"], types(d), limits(d)) == []


def test_a_teacher_busy_in_every_block_is_a_teacher_reason():
    d = data(sections=2)
    d["faculty"] = [f for f in d["faculty"] if f["faculty_id"] not in ("T2",)]
    d["faculty"][0]["theory_hours"] = 40  # T1 alone teaches PHY to both sections: 8 hours of 30 periods is fine
    d["subjects"][0]["periods_per_week"] = 20  # but 40 periods against 30 slots
    result = place_theory(d)
    assert {u["reason_code"] for u in result["unplaced"]} <= {"teacher_busy", "no_space"} and result["unplaced"]


def test_a_second_teacher_is_tried_when_the_first_is_busy():
    d = data(sections=2)
    d["subjects"][0]["periods_per_week"] = 20
    d["faculty"][0]["theory_hours"] = d["faculty"][1]["theory_hours"] = 40
    result = place_theory(d)
    who = {(code, t["subjectId"]): t["facultyId"] for code, s in result["sections"].items() for t in s["teaching"]}
    assert result["unplaced"] == [] and who["1CSE01", "PHY"] != who["1CSE02", "PHY"]


def test_labs_placed_earlier_are_kept_and_theory_works_around_them():
    d = data(sections=2)
    d["subjects"].append(subject("26PL", "PHYL", 2, 2, "lab"))
    d["labs"] = [{"lab_name": "Phy", "short_name": "PHYL", "programme": "CSE", "rooms": ["LA1", "LA2"], "batch_limit": 40}]
    d["rooms"] = [{"room": "LA1", "type": "lab", "seats": 40}, {"room": "LA2", "type": "lab", "seats": 40}]
    d["faculty"] += [{"faculty_id": "L1", "name": "L1", "lab_subjects": ["26PL"], "lab_hours": 8, "theory_hours": 0},
                     {"faculty_id": "L2", "name": "L2", "lab_subjects": ["26PL"], "lab_hours": 8, "theory_hours": 0}]
    labs = place_labs(d)
    assert labs["ok"]
    result = place_theory(d, fixed=labs["sections"])
    assert result["unplaced"] == [] and result["ok"] is True
    for code, s in result["sections"].items():
        assert [c for c in s["classes"] if c["subjectId"] == "PHYL"] == labs["sections"][code]["classes"]
        assert {t["batch"] for t in s["teaching"] if t["subjectId"] == "PHYL"} == {"B1", "B2"}
    assert check(result["sections"], types(d), {**limits(d), "L1": {"lab": 8}, "L2": {"lab": 8}}) == []


def test_a_lab_teacher_is_not_given_a_theory_class_at_the_time_of_their_lab():
    d = data(sections=1)
    d["faculty"][0]["theory_subjects"] = ["P"]
    fixed = {"1CSE01": {"classes": [{"day": d_, "periods": [p], "start": s, "end": e, "subjectId": "PHYL", "rooms": []}
                                    for d_ in ("Mon", "Tue", "Wed", "Thu", "Fri") for p, s, e in [(1, "08:30", "09:30")]],
                        "teaching": [{"subjectId": "PHYL", "batch": "", "facultyId": "T1"}]}}
    d["faculty"] = [d["faculty"][0], d["faculty"][2], d["faculty"][4]]  # T1 is the only PHY teacher
    result = place_theory(d, fixed=fixed)
    assert not [c for _, c in items(result) if c["subjectId"] == "PHY" and c["periods"] == [1]]


def test_fixed_classes_of_other_sections_make_teachers_busy():
    d = data(sections=2)
    first = place_theory(d, sections=["1CSE01"])
    second = place_theory(d, sections=["1CSE02"], fixed=first["sections"])
    assert second["unplaced"] == [] and set(second["sections"]) == {"1CSE02"}
    assert check({**first["sections"], **second["sections"]}, types(d), limits(d)) == []


def test_hours_already_used_in_fixed_classes_count_towards_the_limit():
    d = data(sections=2, hours=4)
    d["faculty"] = [f for f in d["faculty"] if f["faculty_id"] not in ("T2", "T4")]  # one PHY and one MAT teacher, 4 hours each
    first = place_theory(d, sections=["1CSE01"])
    second = place_theory(d, sections=["1CSE02"], fixed=first["sections"])
    assert check({**first["sections"], **second["sections"]}, types(d), limits(d)) == []
    assert {(u["subject"], u["reason_code"]) for u in second["unplaced"]} == {("PHY", "teacher_limit"), ("MAT", "teacher_limit")}


def test_the_input_is_never_changed():
    d = data()
    fixed = place_theory(data(sections=1))["sections"]
    before = (copy.deepcopy(d), copy.deepcopy(fixed))
    place_theory(d, sections=["1CSE02"], fixed=fixed)
    assert (d, fixed) == before


def test_a_problem_from_the_model_is_reported_as_unplaced():
    d = data(sections=1)
    d["subjects"][0]["periods_per_week"] = 3
    d["subjects"][2]["periods_per_week"] = 3
    got = {(u["subject"], u["reason_code"]) for u in place_theory(d)["unplaced"]}
    assert ("ENG", "bad_block") in got


def test_the_teacher_with_the_most_spare_hours_is_picked_first():
    d = data(sections=1)
    d["faculty"][0]["theory_hours"], d["faculty"][1]["theory_hours"] = 5, 12
    who = {t["subjectId"]: t["facultyId"] for t in place_theory(d)["sections"]["1CSE01"]["teaching"]}
    assert who["PHY"] == "T2"


def test_a_teacher_who_runs_out_of_room_halfway_leaves_nothing_behind():
    d = data(sections=1)
    d["subjects"].append(subject("X", "SCI", 19))
    d["faculty"] += [teacher("T9", ["X"], hours=40, per_day=6), teacher("T8", ["X"], hours=40, per_day=6)]
    busy = [{"day": day, "periods": [n], "start": r["start"], "end": r["end"], "subjectId": "OTH", "rooms": []}
            for day in ("Mon", "Tue", "Wed", "Thu", "Fri") for n, r in enumerate(GRID, start=1) if not (day == "Fri" and n >= 5)]
    fixed = {"1CSE09": {"classes": busy, "teaching": [{"subjectId": "OTH", "batch": "", "facultyId": "T1"}]}}
    result = place_theory(d, sections=["1CSE01"], fixed=fixed)
    # T1 fits two of the four PHY sessions, then fails; T2 takes all four. If T1's two were left booked, the section (30 periods,
    # all needed) would have 2 periods that nobody can use.
    assert result["unplaced"] == [] and sum(len(c["periods"]) for c in result["sections"]["1CSE01"]["classes"]) == 30


def test_a_subject_blocked_only_by_its_teacher_says_the_teacher_is_busy_not_the_section():
    d = data(sections=1)
    d["faculty"] = [f for f in d["faculty"] if f["faculty_id"] != "T2"]
    d["subjects"][0]["periods_per_week"] = 2
    d["subjects"] = [x for x in d["subjects"] if x["short_name"] != "ENG"]  # it would take the two free periods first
    row = lambda day, n, who: {"day": day, "periods": [n], "start": GRID[n - 1]["start"], "end": GRID[n - 1]["end"], "subjectId": who, "rooms": []}
    taken = [row(day, n, "OTH") for day in ("Mon", "Tue", "Wed", "Thu", "Fri") for n in range(1, 7) if not (day == "Fri" and n >= 5)]
    fixed = {"1CSE01": {"classes": taken, "teaching": []},
             "1CSE09": {"classes": [row("Fri", 5, "OTH"), row("Fri", 6, "OTH")], "teaching": [{"subjectId": "OTH", "batch": "", "facultyId": "T1"}]}}
    result = place_theory(d, sections=["1CSE01"], fixed=fixed)
    phy = next(u for u in result["unplaced"] if u["subject"] == "PHY")
    assert phy["reason_code"] == "teacher_busy" and phy["blocked_by"]["teacher"] == 2 and phy["blocked_by"]["section"] > 0
