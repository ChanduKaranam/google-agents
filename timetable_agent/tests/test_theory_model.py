from builder.theory_model import build_theory_groups
from test_lab_model import base


def theory_base():
    d = base()
    d["subjects"] = [
        {"programme": "CSE", "semester": 1, "subject_code": "26BEPHY101", "short_name": "PHY", "type": "theory", "periods_per_week": 3, "block_periods": 1},
        {"programme": "CSE", "semester": 1, "subject_code": "26BEENG101", "short_name": "ENG", "type": "theory", "periods_per_week": 2, "block_periods": 2},
        {"programme": "CSE", "semester": 1, "subject_code": "LIB", "short_name": "LIB", "type": "activity", "periods_per_week": 1, "block_periods": 1},
        {"programme": "CSE", "semester": 1, "subject_code": "26BEPHY106", "short_name": "PHYL", "type": "lab", "periods_per_week": 2, "block_periods": 2}]
    d["faculty"] = [{"faculty_id": "T001", "name": "A", "theory_subjects": ["26BEPHY101", "26BEENG101"], "theory_hours": 10, "max_hours_per_day": 4}]
    return d


def test_theory_and_activity_subjects_become_groups_and_labs_do_not():
    groups, problems = build_theory_groups(theory_base())
    assert problems == [] and [g["subject"] for g in groups] == ["PHY", "ENG", "LIB"]
    phy, eng, lib = groups
    assert (phy["sessions"], phy["block"], phy["kind"], phy["teachers"]) == (3, 1, "theory", ["T001"])
    assert (eng["sessions"], eng["block"]) == (1, 2)
    assert (lib["kind"], lib["teachers"]) == ("activity", [])


def test_a_teacher_is_eligible_by_subject_code_ignoring_case():
    d = theory_base()
    d["faculty"][0]["theory_subjects"] = ["26bephy101"]
    assert build_theory_groups(d)[0][0]["teachers"] == ["T001"]
    assert build_theory_groups(d)[0][1]["teachers"] == []


def test_each_teacher_carries_hours_and_a_daily_limit():
    group = build_theory_groups(theory_base())[0][0]
    assert group["limits"] == {"T001": {"hours": 10, "per_day": 4}}


def test_a_subject_of_another_programme_or_semester_is_skipped():
    d = theory_base()
    d["subjects"][0]["programme"] = "ECE"
    d["subjects"][1]["semester"] = 3
    assert [g["subject"] for g in build_theory_groups(d)[0]] == ["LIB"]


def test_periods_that_are_not_whole_blocks_are_a_problem():
    d = theory_base()
    d["subjects"][1]["periods_per_week"] = 3
    groups, problems = build_theory_groups(d)
    assert "ENG" not in [g["subject"] for g in groups] and [p["code"] for p in problems] == ["bad_block"]


def test_a_subject_with_no_short_name_is_a_problem():
    d = theory_base()
    del d["subjects"][0]["short_name"]
    assert [p["code"] for p in build_theory_groups(d)[1]] == ["no_short_name"]


def test_a_section_whose_year_has_no_time_grid_is_a_problem():
    d = theory_base()
    d["sections"][0]["year"] = 4
    groups, problems = build_theory_groups(d)
    assert groups == [] and {p["code"] for p in problems} == {"no_time_grid"}


def test_only_the_named_sections_are_grouped():
    d = theory_base()
    d["sections"].append({**d["sections"][0], "section": "1CSE02"})
    assert {g["section"] for g in build_theory_groups(d, sections=["1CSE02"])[0]} == {"1CSE02"}
