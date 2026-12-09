from builder.teacher_report import teacher_report
from test_theory_placer import data, teacher
from builder.theory_placer import place_theory


def report(d=None, **kw):
    d = d or data(sections=2)
    return teacher_report(d, place_theory(d)["sections"], **kw), d


def by_id(rep):
    return {t["faculty_id"]: t for t in rep["teachers"]}


def test_each_teacher_has_hours_limits_and_what_they_teach():
    rep, _ = report()
    t = [t for t in rep["teachers"] if t["theory_hours"]][0]
    assert {"faculty_id", "name", "theory_hours", "lab_hours", "theory_limit", "lab_limit", "teaches", "busiest_day", "flags"} <= set(t)
    assert t["theory_limit"] == 20 and t["lab_limit"] == 4 and t["flags"] == []
    assert all({"section", "subject", "batch"} == set(x) for x in t["teaches"])


def test_hours_are_the_periods_actually_placed():
    rep, _ = report()
    total = sum(t["theory_hours"] for t in rep["teachers"])
    assert total == 2 * (4 + 4 + 2)  # PHY, MAT, ENG for two sections; LIB has no teacher


def test_busiest_day_is_the_day_with_most_periods():
    rep, _ = report()
    for t in rep["teachers"]:
        if t["theory_hours"]:
            day, hours = t["busiest_day"]
            assert day in {"Mon", "Tue", "Wed", "Thu", "Fri"} and 1 <= hours <= t["theory_hours"]


def test_a_teacher_with_no_classes_is_listed_without_classes():
    d = data(sections=1)
    d["faculty"].append(teacher("T9", ["Z"]))
    rep, _ = report(d)
    assert "T9" in rep["without_classes"] and by_id(rep)["T9"]["teaches"] == [] and by_id(rep)["T9"]["busiest_day"] is None


def test_a_teacher_over_a_limit_is_flagged():
    d = data(sections=1)
    tt = place_theory(d)["sections"]
    d["faculty"][2]["theory_hours"] = 1  # lower the limit after placing
    rep = teacher_report(d, tt)
    flagged = [t for t in rep["teachers"] if t["flags"]]
    assert flagged and all(f["kind"] == "over_theory_limit" for t in flagged for f in t["flags"])


def test_a_teacher_over_the_daily_limit_is_flagged():
    d = data(sections=1)
    tt = place_theory(d)["sections"]
    for f in d["faculty"]:
        f["max_hours_per_day"] = 0
    rep = teacher_report(d, tt)
    assert any(f["kind"] == "over_daily_limit" for t in rep["teachers"] for f in t["flags"])


def test_lab_hours_count_for_each_batch_teacher():
    d = data(sections=1)
    tt = {"1CSE01": {"classes": [{"day": "Mon", "periods": [1, 2], "start": "08:30", "end": "10:30", "subjectId": "PHYL", "rooms": []}],
                     "teaching": [{"subjectId": "PHYL", "batch": "B1", "facultyId": "T1"}, {"subjectId": "PHYL", "batch": "B2", "facultyId": "T2"}]}}
    d["subjects"].append({"programme": "CSE", "semester": 1, "subject_code": "PL", "short_name": "PHYL", "type": "lab", "periods_per_week": 2, "block_periods": 2})
    rep = teacher_report(d, tt)
    assert by_id(rep)["T1"]["lab_hours"] == 2 and by_id(rep)["T2"]["lab_hours"] == 2 and by_id(rep)["T1"]["theory_hours"] == 0


def test_a_batch_class_counts_only_for_its_own_teacher():
    d = data(sections=1)
    tt = {"1CSE01": {"classes": [{"day": "Mon", "periods": [1, 2], "start": "08:30", "end": "10:30", "subjectId": "PHYL", "batch": "B1", "rooms": []}],
                     "teaching": [{"subjectId": "PHYL", "batch": "B1", "facultyId": "T1"}, {"subjectId": "PHYL", "batch": "B2", "facultyId": "T2"}]}}
    d["subjects"].append({"programme": "CSE", "semester": 1, "subject_code": "PL", "short_name": "PHYL", "type": "lab", "periods_per_week": 2, "block_periods": 2})
    rep = teacher_report(d, tt)
    assert by_id(rep)["T1"]["lab_hours"] == 2 and by_id(rep)["T2"]["lab_hours"] == 0


def test_a_class_with_no_teacher_is_listed_and_an_activity_is_not():
    d = data(sections=1)
    tt = place_theory(d)["sections"]
    tt["1CSE01"]["teaching"] = [t for t in tt["1CSE01"]["teaching"] if t["subjectId"] != "MAT"]
    rep = teacher_report(d, tt)
    assert rep["without_teacher"] == [{"section": "1CSE01", "subject": "MAT"}]


def test_the_input_is_never_changed():
    import copy
    d = data(sections=1)
    tt = place_theory(d)["sections"]
    before = (copy.deepcopy(d), copy.deepcopy(tt))
    teacher_report(d, tt)
    assert (d, tt) == before
