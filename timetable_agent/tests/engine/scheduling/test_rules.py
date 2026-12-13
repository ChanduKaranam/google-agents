"""The university's rules as code (rules.py): each check says what breaks, in words."""
from timetable_builder.engine.data import setup
from timetable_builder.engine.scheduling.rules import MAX_LABS_A_DAY, MAX_PERIODS_A_DAY, faculty_problems, section_problems

GRID = setup.standard_time_grid(1)  # 7 periods: 8:30 ... 4:30, tea break after P2, lunch after P4


def cls(name, day, periods, kind="theory", start="08:30"):
    return {"subjectId": name, "name": name, "type": kind, "day": day, "start": start, "periods": periods}


def test_a_section_with_two_classes_at_once_is_said():
    found = section_problems(GRID, [cls("Maths", "Mon", [1]), cls("Physics", "Mon", [1])])
    assert found == [("double", "Maths and Physics both on Mon P1")]


def test_a_lab_must_be_two_periods_and_theory_avoids_friday_afternoon():
    found = dict(section_problems(GRID, [cls("C lab", "Tue", [1], "lab"), cls("Maths", "Fri", [5], start="13:45"),
                                         cls("P lab", "Fri", [6, 7], "lab", start="14:40")]))
    assert found == {"lab": "C lab on Tue is 1 period, not 2 in a row", "friday": "Maths (theory) on Friday afternoon"}


def test_library_out_of_the_late_afternoon_is_said():
    assert section_problems(GRID, [cls("Library", "Mon", [1])]) == [("late", "Library on Mon is not in the late afternoon")]
    assert section_problems(GRID, [cls("Library", "Mon", [7], start="15:35")]) == []


def week(*classes, teacher="T1"):
    return {"1CSE01": {"classes": list(classes), "teaching": [{"subjectId": c["subjectId"], "batch": "", "facultyId": teacher} for c in classes]}}


def test_a_teacher_over_the_daily_limits_or_in_two_places_is_said():
    many = week(*[cls(f"S{n}", "Mon", [n]) for n in range(1, MAX_PERIODS_A_DAY + 2)])
    assert ("day", f"T1 teaches {MAX_PERIODS_A_DAY + 1} periods on Mon") in faculty_problems(many)
    labs = week(*[cls(f"L{n}", "Tue", [2 * n - 1, 2 * n], "lab") for n in range(1, MAX_LABS_A_DAY + 2)])
    assert ("labs", f"T1 has {MAX_LABS_A_DAY + 1} labs on Tue") in faculty_problems(labs)
    two = {**week(cls("Maths", "Wed", [3])), "1CSE02": week(cls("Maths", "Wed", [3]))["1CSE01"]}
    assert faculty_problems(two) == [("double", "T1 teaches 1CSE01 and 1CSE02 on Wed P3")]
