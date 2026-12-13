"""Timetable checker (TB-02). All names, rooms and sections are made up."""
from timetable_builder.engine.scheduling.checker import check

SUBJECTS = {"MAT": "theory", "PHY": "theory", "MATL": "lab", "LIB": "activity"}
TIMES = {1: ("08:30", "09:30"), 2: ("09:30", "10:30"), 3: ("10:45", "11:45")}


def cls(day, periods, subject, *rooms, batch="", times=None):
    """A class. `rooms` are room IDs, or (batch, room) pairs for a split lab."""
    start, end = times or (TIMES[periods[0]][0], TIMES[periods[-1]][1])
    rooms = [r if isinstance(r, tuple) else ("", r) for r in rooms]
    item = {"day": day, "periods": periods, "start": start, "end": end, "subjectId": subject,
            "rooms": [{"batch": b, "roomId": r} for b, r in rooms]}
    return {**item, "batch": batch} if batch else item


def teach(subject, faculty, batch=""):
    return {"subjectId": subject, "facultyId": faculty, "batch": batch}


def section(classes, teaching=()):
    return {"classes": classes, "teaching": list(teaching)}


def found(sections, kind, **extra):
    return [p for p in check(sections, SUBJECTS, **extra) if p["kind"] == kind]


def test_clean_timetable_has_no_problems():
    sections = {
        "S1": section([cls("MON", [1], "MAT", "R1"), cls("MON", [2], "PHY", "R1")],
                      [teach("MAT", "T1"), teach("PHY", "T2")]),
        "S2": section([cls("MON", [1], "PHY", "R2"), cls("MON", [2], "MAT", "R2")],
                      [teach("PHY", "T2x"), teach("MAT", "T1x")]),
    }
    assert check(sections, SUBJECTS) == []


def test_teacher_in_two_sections_at_once():
    sections = {
        "S1": section([cls("MON", [1], "MAT", "R1")], [teach("MAT", "T1")]),
        "S2": section([cls("MON", [1], "MAT", "R2")], [teach("MAT", "T1")]),
    }
    assert found(sections, "teacher_clash") == [
        {"kind": "teacher_clash", "who": "T1", "day": "MON", "start": "08:30", "sections": ["S1", "S2"]}]


def test_teacher_clash_when_different_timings_overlap():
    sections = {
        "S1": section([cls("THU", [3], "MAT", "R1", times=("11:15", "12:15"))], [teach("MAT", "T1")]),
        "S2": section([cls("THU", [3], "MAT", "R2", times=("11:45", "12:45"))], [teach("MAT", "T1")]),
    }
    assert [(p["who"], p["start"]) for p in found(sections, "teacher_clash")] == [("T1", "11:45")]


def test_back_to_back_and_other_days_are_not_clashes():
    sections = {
        "S1": section([cls("MON", [1], "MAT", "R1")], [teach("MAT", "T1")]),
        "S2": section([cls("MON", [2], "MAT", "R1"), cls("TUE", [1], "MAT", "R1")],
                      [teach("MAT", "T1")]),
    }
    assert check(sections, SUBJECTS) == []


def test_one_teacher_on_both_lab_batches_is_a_clash():
    sections = {"S1": section([cls("MON", [1, 2], "MATL", ("B1", "R1"), ("B2", "R2"))],
                              [teach("MATL", "T1", "B1"), teach("MATL", "T1", "B2")])}
    assert [(p["who"], p["sections"]) for p in found(sections, "teacher_clash")] == [("T1", ["S1"])]


def test_group_entries_are_not_checked_for_clashes():
    sections = {
        "S1": section([cls("MON", [1], "MAT", "R1")], [teach("MAT", "TRAINERS")]),
        "S2": section([cls("MON", [1], "MAT", "R2")], [teach("MAT", "TRAINERS")]),
    }
    assert found(sections, "teacher_clash", groups={"TRAINERS"}) == []


def test_room_booked_twice():
    sections = {
        "S1": section([cls("TUE", [1], "MAT", "R1")]),
        "S2": section([cls("TUE", [1], "PHY", "R1")]),
    }
    assert found(sections, "room_clash") == [
        {"kind": "room_clash", "who": "R1", "day": "TUE", "start": "08:30", "sections": ["S1", "S2"]}]


def test_section_with_two_classes_at_once():
    sections = {"S1": section([cls("MON", [1], "MAT", "R1"), cls("MON", [1], "PHY", "R2")])}
    assert found(sections, "section_clash") == [
        {"kind": "section_clash", "who": "S1", "day": "MON", "start": "08:30", "sections": ["S1"]}]


def test_different_batches_may_meet_at_the_same_time():
    sections = {"S1": section([cls("MON", [1], "MATL", "R1", batch="B1"),
                               cls("MON", [1], "MATL", "R2", batch="B2")])}
    assert found(sections, "section_clash") == []


def test_teacher_over_the_weekly_limit():
    sections = {"S1": section([cls("MON", [1], "MAT", "R1"), cls("TUE", [1], "MAT", "R1"),
                               cls("WED", [1, 2], "MATL", "R2"), cls("THU", [1], "LIB")],
                              [teach("MAT", "T1"), teach("MATL", "T1"), teach("LIB", "T1")])}
    limits = {"T1": {"theory": 1, "lab": 2}}
    assert found(sections, "over_limit", limits=limits) == [
        {"kind": "over_limit", "who": "T1", "type": "theory", "hours": 2, "limit": 1}]


def test_missing_and_extra_subject_hours():
    sections = {"S1": section([cls("MON", [1], "MAT", "R1"), cls("TUE", [1], "PHY", "R1"),
                               cls("WED", [1], "PHY", "R1")])}
    required = {"S1": {"MAT": 3, "PHY": 1}}
    assert found(sections, "hours", required=required) == [
        {"kind": "hours", "who": "S1", "subject": "MAT", "placed": 1, "needed": 3},
        {"kind": "hours", "who": "S1", "subject": "PHY", "placed": 2, "needed": 1}]


def test_lab_hours_are_counted_for_each_batch():
    sections = {"S1": section([cls("MON", [1, 2], "MATL", "R1", batch="B1"),
                               cls("TUE", [1, 2], "MATL", "R1", batch="B2")])}
    assert found(sections, "hours", required={"S1": {"MATL": 2}}) == []


def test_batches_sharing_a_list_of_rooms_are_not_a_room_clash():
    # The source says which rooms a lab uses, not which batch sits in which.
    sections = {"S1": section([cls("MON", [1], "MATL", "R1", "R2", batch="B1"),
                               cls("MON", [1], "MATL", "R1", "R2", batch="B2")])}
    assert found(sections, "room_clash") == []


def test_two_batches_in_the_same_single_room_are_a_clash():
    sections = {"S1": section([cls("MON", [1], "MATL", "R1", batch="B1"),
                               cls("MON", [1], "MATL", "R1", batch="B2")])}
    assert [p["who"] for p in found(sections, "room_clash")] == ["R1"]


def test_two_sections_with_the_same_list_of_rooms_are_a_clash():
    sections = {"S1": section([cls("MON", [1], "MATL", "R1", "R2", batch="B1")]),
                "S2": section([cls("MON", [1], "MATL", "R1", "R2", batch="B2")])}
    assert [p["who"] for p in found(sections, "room_clash")] == ["R1", "R2"]
