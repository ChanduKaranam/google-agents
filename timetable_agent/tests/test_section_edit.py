import copy

from builder.checker import check
from builder.section_edit import affected_sections, move_class, redo_sections
from builder.theory_placer import types_and_limits
from test_grid_view import built


def a_class(tt, section, subject):
    return next(c for c in tt[section]["classes"] if c["subjectId"] == subject)


def free_block(tt, section, length=1):
    """A day and first period where the section has nothing, with `length` periods free in a row on the same side of a break."""
    busy = {(c["day"], p) for c in tt[section]["classes"] for p in c["periods"]}
    for day in ("Mon", "Tue", "Wed", "Thu", "Fri"):
        for start in (1, 3, 5):
            if all((day, start + k) not in busy for k in range(length)):
                return day, start
    raise AssertionError("no free block")


GRID_START = {1: "08:30", 2: "09:30", 3: "10:45", 4: "11:45", 5: "13:45", 6: "14:45"}


def test_a_class_moves_to_a_free_time_and_the_whole_timetable_is_still_clean():
    d, tt = built()
    c = a_class(tt, "1CSE01", "MAT")
    day, start = free_block(tt, "1CSE01")
    result = move_class(d, tt, "1CSE01", "MAT", c["day"], c["start"], day, GRID_START[start])
    assert result["ok"] is True and result["asks_first"] is False
    moved = [x for x in result["timetable"]["1CSE01"]["classes"] if x["subjectId"] == "MAT" and (x["day"], x["start"]) == (day, GRID_START[start])]
    assert len(moved) == 1 and moved[0]["rooms"]
    types, limits = types_and_limits(d)
    assert check(result["timetable"], types, limits) == []


def test_the_input_timetable_is_never_changed():
    d, tt = built()
    before = copy.deepcopy(tt)
    c = a_class(tt, "1CSE01", "MAT")
    day, start = free_block(tt, "1CSE01")
    move_class(d, tt, "1CSE01", "MAT", c["day"], c["start"], day, GRID_START[start])
    assert tt == before


def test_a_move_into_a_time_the_section_already_has_a_class_is_refused_with_the_reason():
    d, tt = built()
    a, b = a_class(tt, "1CSE01", "MAT"), a_class(tt, "1CSE01", "PHY")
    result = move_class(d, tt, "1CSE01", "MAT", a["day"], a["start"], b["day"], b["start"])
    assert result["ok"] is False and "clash" in result["error"]


def test_a_move_that_puts_a_teacher_in_two_places_is_refused():
    d, tt = built()
    teacher = next(t["facultyId"] for t in tt["1CSE01"]["teaching"] if t["subjectId"] == "ENG")  # the one ENG teacher teaches both sections
    other = a_class(tt, "1CSE02", "ENG")
    mine = a_class(tt, "1CSE01", "ENG")
    free = [(day, s) for day in ("Mon", "Tue", "Wed", "Thu", "Fri") for s in (1, 3, 5)
            if (day, GRID_START[s]) == (other["day"], other["start"]) and (day, s) not in {(mine["day"], p) for p in mine["periods"]}]
    assert teacher
    # make 1CSE01 free at the time 1CSE02 has English, then try to move 1CSE01's English there
    tt["1CSE01"]["classes"] = [c for c in tt["1CSE01"]["classes"] if not (c["day"] == other["day"] and set(c["periods"]) & set(other["periods"]))]
    result = move_class(d, tt, "1CSE01", "ENG", mine["day"], mine["start"], other["day"], other["start"])
    assert result["ok"] is False and "clash" in result["error"]


def test_a_class_that_is_not_there_is_an_error():
    d, tt = built()
    assert move_class(d, tt, "1CSE01", "MAT", "Mon", "23:00", "Tue", "08:30")["ok"] is False
    assert move_class(d, tt, "nope", "MAT", "Mon", "08:30", "Tue", "08:30")["ok"] is False


def test_a_time_that_is_not_a_block_of_the_grid_is_an_error():
    d, tt = built()
    c = a_class(tt, "1CSE01", "MAT")
    result = move_class(d, tt, "1CSE01", "MAT", c["day"], c["start"], "Mon", "09:00")
    assert result["ok"] is False and "grid" in result["error"]


def test_moving_a_class_of_an_approved_section_asks_first():
    d, tt = built()
    c = a_class(tt, "1CSE01", "MAT")
    day, start = free_block(tt, "1CSE01")
    result = move_class(d, tt, "1CSE01", "MAT", c["day"], c["start"], day, GRID_START[start], approved=["1CSE01"])
    assert result["ok"] is True and result["asks_first"] is True and "approved" in result["why_ask"]


def test_a_two_period_lab_moves_as_a_whole_and_keeps_its_rooms_and_teachers():
    d, tt = built()
    lab = a_class(tt, "1CSE01", "PHYL")
    day, start = free_block(tt, "1CSE01", 2)
    if start not in (1, 3, 5):
        raise AssertionError(start)
    result = move_class(d, tt, "1CSE01", "PHYL", lab["day"], lab["start"], day, GRID_START[start])
    assert result["ok"] is True
    moved = a_class(result["timetable"], "1CSE01", "PHYL")
    assert moved["periods"] == [start, start + 1] and moved["rooms"] == lab["rooms"]
    assert result["timetable"]["1CSE01"]["teaching"] == tt["1CSE01"]["teaching"]


def test_redo_replaces_only_the_named_sections():
    d, tt = built(sections=3)
    result = redo_sections(d, tt, ["1CSE02"])
    assert result["ok"] is True and result["unplaced"] == []
    assert result["timetable"]["1CSE01"] == tt["1CSE01"] and result["timetable"]["1CSE03"] == tt["1CSE03"]
    assert result["timetable"]["1CSE02"]["classes"]
    types, limits = types_and_limits(d)
    assert check(result["timetable"], types, limits) == []


def test_redo_gives_the_section_rooms_when_rooms_were_given_before():
    d, tt = built()
    result = redo_sections(d, tt, ["1CSE01"])
    assert all(c["rooms"] for c in result["timetable"]["1CSE01"]["classes"] if c["subjectId"] != "LIB")


def test_redo_of_an_approved_section_asks_first():
    d, tt = built()
    result = redo_sections(d, tt, ["1CSE01"], approved=["1CSE01"])
    assert result["asks_first"] is True and "approved" in result["why_ask"]


def test_redo_changes_the_data_when_data_is_changed_first():
    d, tt = built()
    d2 = copy.deepcopy(d)
    d2["sections"][0]["students"] = 20
    result = redo_sections(d2, tt, ["1CSE01"])
    assert result["ok"] and result["timetable"]["1CSE01"]["classes"]


def test_an_unknown_section_cannot_be_redone():
    d, tt = built()
    assert redo_sections(d, tt, ["nope"])["ok"] is False


def test_redo_does_not_change_the_input():
    d, tt = built()
    before = (copy.deepcopy(d), copy.deepcopy(tt))
    redo_sections(d, tt, ["1CSE01"])
    assert (d, tt) == before


def test_sections_that_share_a_teacher_are_the_affected_ones():
    d, tt = built(sections=3)
    got = affected_sections(tt, ["1CSE01"])
    assert got == {"1CSE02": sorted({t["facultyId"] for t in tt["1CSE01"]["teaching"]} & {t["facultyId"] for t in tt["1CSE02"]["teaching"]}),
                   "1CSE03": sorted({t["facultyId"] for t in tt["1CSE01"]["teaching"]} & {t["facultyId"] for t in tt["1CSE03"]["teaching"]})}
    assert all(got.values()) and "1CSE01" not in got


def test_a_move_that_puts_a_teacher_over_the_daily_limit_is_refused():
    d, tt = built()
    for f in d["faculty"]:
        f["max_hours_per_day"] = 1  # the maths teacher has one class a day; a second on the same day is over
    mats = [c for c in tt["1CSE01"]["classes"] if c["subjectId"] == "MAT"]
    target = mats[1]
    busy = {(c["day"], p) for c in tt["1CSE01"]["classes"] for p in c["periods"]}
    start = next(s for s in (1, 2, 3, 4, 5, 6) if (target["day"], s) not in busy)
    result = move_class(d, tt, "1CSE01", "MAT", mats[0]["day"], mats[0]["start"], target["day"], GRID_START[start])
    assert result["ok"] is False and "limit" in result["error"]
