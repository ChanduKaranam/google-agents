"""The teacher placer (flow step 6): a teacher for every class within the university's faculty rules, and a class moved when its
teacher cannot take it."""
import copy

from timetable_builder.engine.data import setup
from timetable_builder.engine.scheduling.rules import MAX_LABS_A_DAY, MAX_PERIODS_A_DAY
from timetable_builder.engine.scheduling.subject_placer import place_subjects
from timetable_builder.engine.scheduling.teacher_placer import assign_teachers

SCOPE = {"year": 1, "semester": 1, "branches": ["CSE"], "cycle": ""}


def subject(name, code, periods, kind="theory"):
    return {"programme": "CSE", "name": name, "subject_code": code, "type": kind, "periods_per_week": periods}


def teacher(tid, theory=(), labs=(), theory_hours=20, lab_hours=20):
    return {"faculty_id": tid, "name": tid, "theory_subjects": list(theory), "lab_subjects": list(labs),
            "theory_hours": theory_hours, "lab_hours": lab_hours}


def data_with(subjects, faculty, count=2):
    return {"sections": setup.make_sections(1, 1, "CSE", count, 60), "time_grid": setup.standard_time_grid(1),
            "subjects": subjects, "faculty": faculty}


def same_week(data, classes):
    """Every section gets the very same classes at the very same times: the worst case for a shared teacher."""
    return {s["section"]: {"classes": copy.deepcopy(classes), "teaching": []} for s in data["sections"]}


def teacher_of(result, section, subject):
    return next(t["facultyId"] for t in result["timetable"][section]["teaching"] if t["subjectId"] == subject)


def busy(result):
    seen = {}
    for section, mine in result["timetable"].items():
        who = {t["subjectId"]: t["facultyId"] for t in mine["teaching"]}
        for c in mine["classes"]:
            for n in c["periods"]:
                assert seen.setdefault((who[c["subjectId"]], c["day"], n), section) == section, "a teacher is in two places"
    return seen


def rule(result, words):
    return next(ok for text, ok in result["rules"] if words in text)


def theory(name, day, start, end, periods):
    return {"subjectId": name, "name": name, "type": "theory", "day": day, "start": start, "end": end, "periods": periods, "rooms": []}


def test_every_class_gets_one_teacher_who_teaches_its_code():
    data = data_with([subject("Maths", "MA1", 3), subject("C lab", "CL1", 2, "lab")],
                     [teacher("T1", ["MA1"]), teacher("T2", labs=["CL1"]), teacher("T3", ["XX9"], ["MA1"])])
    week = place_subjects(data, SCOPE, data["sections"])["timetable"]
    result = assign_teachers(data, SCOPE, data["sections"], week)
    assert teacher_of(result, "1CSE01", "Maths") == "T1" and teacher_of(result, "1CSE02", "C lab") == "T2"  # T3 has MA1 only as a lab
    assert not result["problems"] and all(ok for _, ok in result["rules"])
    assert result["load"]["T1"]["theory"] == 6 and result["load"]["T2"]["lab"] == 4
    busy(result)


def test_a_busy_teacher_moves_the_class_and_the_step_4_week_is_not_changed():
    data = data_with([subject("Maths", "MA1", 1)], [teacher("T1", ["MA1"])])
    week = same_week(data, [theory("Maths", "Mon", "08:30", "09:30", [1])])
    before = copy.deepcopy(week)
    result = assign_teachers(data, SCOPE, data["sections"], week)
    assert week == before
    assert [(m["section"], m["from"]) for m in result["moved"]] == [("1CSE02", "Mon 08:30")]
    assert result["timetable"]["1CSE02"]["classes"][0]["day"] != "Mon" or result["timetable"]["1CSE02"]["classes"][0]["periods"] != [1]
    busy(result)
    assert rule(result, "two places") and rule(result, "Friday")


def test_a_second_teacher_is_taken_before_moving_a_class():
    data = data_with([subject("Maths", "MA1", 1)], [teacher("T1", ["MA1"]), teacher("T2", ["MA1"])])
    result = assign_teachers(data, SCOPE, data["sections"], same_week(data, [theory("Maths", "Mon", "08:30", "09:30", [1])]))
    assert not result["moved"] and {teacher_of(result, s, "Maths") for s in ("1CSE01", "1CSE02")} == {"T1", "T2"}


def test_a_moved_class_keeps_the_section_rules():
    data = data_with([subject("Maths", "MA1", 2), subject("C lab", "CL1", 2, "lab"), subject("P lab", "PL1", 2, "lab")],
                     [teacher("T1", ["MA1"]), teacher("T2", labs=["CL1"]), teacher("T3", labs=["PL1"])])
    classes = [theory("Maths", "Mon", "08:30", "09:30", [1]), theory("Maths", "Tue", "08:30", "09:30", [1]),
               {**theory("C lab", "Wed", "08:30", "10:30", [1, 2]), "type": "lab"},
               {**theory("P lab", "Thu", "08:30", "10:30", [1, 2]), "type": "lab"}]
    result = assign_teachers(data, SCOPE, data["sections"], same_week(data, classes))
    assert len(result["moved"]) == 4
    mine = result["timetable"]["1CSE02"]["classes"]
    labs = [c for c in mine if c["type"] == "lab"]
    assert all(len(c["periods"]) == 2 for c in labs) and len({c["day"] for c in labs}) == 2
    assert {c["day"] for c in labs}.isdisjoint({"Wed", "Thu"}) or len({c["day"] for c in labs}) == 2
    maths = [c["day"] for c in mine if c["subjectId"] == "Maths"]
    assert len(set(maths)) == 2 and "Fri" not in [c["day"] for c in mine if c["start"] >= "13:00"]
    busy(result)
    assert all(ok for _, ok in result["rules"]), result["rules"]


def test_weekly_hours_are_kept_and_a_missing_teacher_is_said():
    data = data_with([subject("Maths", "MA1", 3), subject("Physics", "PH1", 2)], [teacher("T1", ["MA1"], theory_hours=3)])
    week = place_subjects(data, SCOPE, data["sections"])["timetable"]
    result = assign_teachers(data, SCOPE, data["sections"], week)
    reasons = sorted((p["section"], p["subject"], p["reason"].split(" (")[0]) for p in result["problems"])
    assert ("1CSE02", "Maths", "its only teacher, T1, has used their weekly theory hours") in reasons
    assert ("1CSE01", "Physics", "no teacher in the faculty data teaches PH1") in reasons
    assert result["load"]["T1"]["theory"] == 3
    assert not rule(result, "every class has a teacher") and rule(result, "weekly hours")


def test_a_class_with_nowhere_to_go_is_said_and_never_doubles_up():
    grid = [r for r in setup.standard_time_grid(1)][:1]  # one period a day
    data = {**data_with([subject("Maths", "MA1", 5)], [teacher("T1", ["MA1"])]), "time_grid": grid}
    classes = [theory("Maths", d, "08:30", "09:30", [1]) for d in ("Mon", "Tue", "Wed", "Thu", "Fri")]
    result = assign_teachers(data, SCOPE, data["sections"], same_week(data, classes))
    assert len([p for p in result["problems"] if "could not be moved" in p["reason"]]) == 5
    busy(result)
    assert not rule(result, "every subject gets its periods")


TIMES = {1: ("08:30", "09:30"), 2: ("09:30", "10:30"), 3: ("10:45", "11:45"), 4: ("11:45", "12:45"), 5: ("13:45", "14:40"),
         6: ("14:40", "15:35"), 7: ("15:35", "16:30")}


def lab(name, day, first):
    return {**theory(name, day, TIMES[first][0], TIMES[first + 1][1], [first, first + 1]), "type": "lab"}


def filled(keep, free):
    """A full week of one-period "Fill" classes, apart from the classes in `keep` and the (day, period) slots in `free`."""
    taken = {(c["day"], n) for c in keep for n in c["periods"]} | set(free)
    fill = [theory(f"Fill {d} {h}", d, *TIMES[n], [n]) for d in WEEK for h, ns in HALVES.items() for n in ns if (d, n) not in taken]
    return keep + fill


# The filler is one subject per half day ("Fill Mon am" ...), each with two teachers (one per section), so no teacher goes
# over the periods-a-day limit and only the class under test ever has to move.
WEEK, HALVES = ("Mon", "Tue", "Wed", "Thu", "Fri"), {"am": (1, 2, 3, 4), "pm": (5, 6, 7)}
FILL = [subject(f"Fill {d} {h}", f"F{d}{h}", 4) for d in WEEK for h in HALVES] + [subject("A lab", "LA1", 2, "lab"), subject("B lab", "LB1", 2, "lab")]
STAFF = [teacher(f"F{d}{h}{i}", [f"F{d}{h}"], theory_hours=40) for d in WEEK for h in HALVES for i in (1, 2)] + [
    teacher("A1", labs=["LA1"]), teacher("B1", labs=["LB1"]), teacher("B2", labs=["LB1"])]


def test_a_moved_lab_goes_to_any_two_periods_in_a_row_and_never_across_a_break():
    data = data_with(FILL, STAFF)
    free = [("Tue", 4), ("Tue", 5), ("Wed", 6), ("Wed", 7)]  # Tue P4-P5 has lunch between; Wed P6-P7 does not
    result = assign_teachers(data, SCOPE, data["sections"], same_week(data, filled([lab("A lab", "Mon", 1)], free)))
    assert [(m["section"], m["subject"], m["to"]) for m in result["moved"]] == [("1CSE02", "A lab", "Wed 14:40")]
    busy(result)
    assert rule(result, "2 periods in a row")


def test_a_moved_lab_never_makes_two_labs_on_one_day():
    data = data_with(FILL, STAFF)
    free = [(d, n) for d in ("Tue", "Wed") for n in (3, 4)]  # Tue comes first for 1CSE02, but it already has Lab B
    result = assign_teachers(data, SCOPE, data["sections"], same_week(data, filled([lab("A lab", "Mon", 1), lab("B lab", "Tue", 1)], free)))
    assert [(m["section"], m["subject"], m["to"]) for m in result["moved"]] == [("1CSE02", "A lab", "Wed 10:45")]
    busy(result)
    assert rule(result, "labs a day")


def test_a_teacher_never_gets_more_than_the_periods_a_day_limit():
    data = data_with([subject("Maths", "MA1", 7)], [teacher("T1", ["MA1"], theory_hours=40)], count=1)
    week = same_week(data, [theory("Maths", "Mon", *TIMES[n], [n]) for n in TIMES])  # 7 periods on one day
    result = assign_teachers(data, SCOPE, data["sections"], week)
    days = {}
    for c in result["timetable"]["1CSE01"]["classes"]:
        days[c["day"]] = days.get(c["day"], 0) + len(c["periods"])
    assert max(days.values()) <= MAX_PERIODS_A_DAY and len(result["moved"]) == 7 - MAX_PERIODS_A_DAY
    assert rule(result, f"at most {MAX_PERIODS_A_DAY} periods a day")


def test_a_teacher_never_gets_more_than_two_labs_a_day():
    data = data_with([subject(f"Lab {n}", f"L{n}", 2, "lab") for n in range(3)], [teacher("T1", labs=["Lab 0", "Lab 1", "Lab 2"], lab_hours=40)],
                     count=1)
    week = same_week(data, [lab("Lab 0", "Mon", 1), lab("Lab 1", "Mon", 3), lab("Lab 2", "Mon", 6)])
    result = assign_teachers(data, SCOPE, data["sections"], week)
    labs = [c["day"] for c in result["timetable"]["1CSE01"]["classes"]]
    assert labs.count("Mon") == MAX_LABS_A_DAY and len(result["moved"]) == 1
    assert rule(result, f"at most {MAX_LABS_A_DAY} labs a day")


def test_a_subject_with_two_codes_matches_a_teacher_of_either():
    kannada = {**subject("Kannada Samskruthi/Kali kannada", "25BEEELY109A/25BEELY109B", 1)}
    data = data_with([kannada], [teacher("T1", ["25BEELY109B"])], count=1)
    week = place_subjects(data, SCOPE, data["sections"])["timetable"]
    result = assign_teachers(data, SCOPE, data["sections"], week)
    assert not result["problems"] and teacher_of(result, "1CSE01", "Kannada Samskruthi/Kali kannada") == "T1"


def test_with_no_free_time_the_class_swaps_with_one_whose_teacher_is_free():
    data = data_with([subject("Maths", "MA1", 1), subject("Physics", "PH1", 1)], [teacher("T1", ["MA1"]), teacher("T2", ["PH1"])])
    full = [theory("Maths", "Mon", "08:30", "09:30", [1]), theory("Physics", "Tue", "08:30", "09:30", [1])]
    week = same_week(data, full)
    for s in week.values():  # every other period of the week is taken, so nothing can just move
        s["classes"] += [theory(f"Busy{d}{p}", d, "x", "x", [p]) for d in ("Mon", "Tue", "Wed", "Thu", "Fri") for p in range(1, 8)
                         if (d, p) not in (("Mon", 1), ("Tue", 1))]
    result = assign_teachers(data, SCOPE, data["sections"], week)
    assert not [p for p in result["problems"] if p["type"] == "stuck"]
    mine = result["timetable"]["1CSE02"]["classes"]
    maths = next(c for c in mine if c["subjectId"] == "Maths")
    assert (maths["day"], maths["periods"]) != ("Mon", [1]) and len(mine) == 35  # swapped, nothing lost
    assert [c for c in mine if (c["day"], c["periods"]) == ("Mon", [1])]
    assert {m["subject"] for m in result["moved"]} >= {"Maths", "Physics"} and len(result["moved"]) == 4  # two swaps
    seen = {}
    for section, mine in result["timetable"].items():
        who = {t["subjectId"]: t["facultyId"] for t in mine["teaching"]}
        for c in mine["classes"]:
            if c["subjectId"] in who:
                assert seen.setdefault((who[c["subjectId"]], c["day"], c["periods"][0]), section) == section


def test_a_2_period_class_swaps_with_two_1_period_classes():
    data = data_with([subject("English", "EN1", 2)], [teacher("T1", ["EN1"])])
    english = {**theory("English", "Mon", "08:30", "10:30", [1, 2]), "name": "Communicative English"}
    week = same_week(data, [english])
    for s in week.values():  # every other period is taken by 1-period classes with no teacher
        s["classes"] += [theory(f"F{d}{p}", d, "x", "x", [p]) for d in ("Mon", "Tue", "Wed", "Thu", "Fri") for p in range(1, 8)
                         if (d, p) not in (("Mon", 1), ("Mon", 2))]
    result = assign_teachers(data, SCOPE, data["sections"], week)
    assert not [p for p in result["problems"] if p["type"] == "stuck"]
    mine = result["timetable"]["1CSE02"]["classes"]
    moved = next(c for c in mine if c["subjectId"] == "English")
    assert moved["day"] != "Mon" and len(moved["periods"]) == 2 and len(mine) == 34
    assert sorted(n for c in mine if c["day"] == "Mon" for n in c["periods"]) == [1, 2, 3, 4, 5, 6, 7]


def test_a_lab_moved_for_its_teacher_stays_after_lunch_when_it_can():
    from timetable_builder.engine.data import setup
    from timetable_builder.engine.scheduling.teacher_placer import assign_teachers
    data = {"sections": setup.make_sections(1, 1, "CSE", 2, 60), "time_grid": setup.standard_time_grid(1),
            "subjects": [{"programme": "CSE", "name": "C lab", "type": "lab", "periods_per_week": 2}],
            "faculty": [{"faculty_id": "T1", "name": "One", "lab_subjects": "C lab", "lab_hours": 12}]}
    at = {"subjectId": "C lab", "name": "C lab", "type": "lab", "day": "Mon", "start": "13:45", "end": "15:35", "periods": [5, 6], "rooms": []}
    result = assign_teachers(data, SCOPE, data["sections"], {s["section"]: {"classes": [dict(at)], "teaching": []} for s in data["sections"]})
    assert len(result["moved"]) == 1, result["problems"]
    (first,), (second,) = (m["classes"] for m in result["timetable"].values())
    assert second["start"] >= "13:45" and second["day"] != first["day"]
