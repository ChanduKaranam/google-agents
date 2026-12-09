import copy

from builder.checker import check
from builder.lab_placer import place_labs
from builder.room_placer import place_rooms
from builder.theory_placer import place_theory
from test_room_model import room
from test_theory_placer import data as theory_data, items, limits, types


def data(sections=2, rooms=2, seats=60):
    d = theory_data(sections=sections)
    d["rooms"] = [room(f"A{n}", seats) for n in range(1, rooms + 1)]
    return d


def timetable(d):
    return place_theory(d)["sections"]


def rooms_of(result, kind=None):
    return [(code, c, r["roomId"]) for code, s in result["sections"].items() for c in s["classes"] for r in c["rooms"]]


def no_double_booking(result):
    seen = {}
    for code, c, room_id in rooms_of(result):
        for period in c["periods"]:
            key = (room_id, c["day"], period)
            assert key not in seen or seen[key] == code, key
            seen[key] = code


def test_every_theory_class_gets_a_room_and_the_activity_gets_none():
    d = data()
    result = place_rooms(d, timetable(d))
    assert result["unplaced"] == [] and result["ok"] is True and result["problems"] == []
    for _, c in items(result):
        assert (c["rooms"] == []) == (c["subjectId"] == "LIB")
        assert all(r["batch"] == "" for r in c["rooms"])


def test_a_section_stays_in_its_home_room_when_there_are_rooms_enough():
    d = data(sections=2, rooms=2)
    result = place_rooms(d, timetable(d))
    for code in result["sections"]:
        used = {r["roomId"] for c in result["sections"][code]["classes"] for r in c["rooms"]}
        assert used == {result["homes"][code]}
    assert result["homes"]["1CSE01"] != result["homes"]["1CSE02"]


def test_the_clash_checker_finds_no_room_clash():
    d = data(sections=3, rooms=3)
    result = place_rooms(d, timetable(d))
    assert check(result["sections"], types(d), limits(d)) == [] and result["ok"]
    no_double_booking(result)


def test_with_fewer_rooms_than_sections_rooms_are_shared_by_time():
    d = data(sections=3, rooms=2)
    grid = {1: ("08:30", "09:30"), 2: ("09:30", "10:30"), 3: ("10:45", "11:45")}
    tt = {f"1CSE0{n}": {"classes": [{"day": "Mon", "periods": [p], "start": grid[p][0], "end": grid[p][1], "subjectId": "PHY", "rooms": []}
                                    for p in (1, 2, 3) if p != n], "teaching": []} for n in (1, 2, 3)}  # never all three at once
    result = place_rooms(d, tt)
    assert result["unplaced"] == [] and "1CSE03" not in result["homes"] and len(result["homes"]) == 2
    no_double_booking(result)
    assert any(r != result["homes"].get(code) for code, _, r in rooms_of(result))  # the section without a home borrows a room


def test_a_class_with_no_room_free_is_unplaced_with_the_reason():
    d = data(sections=2, rooms=1)  # 2 sections, 11 theory periods each, 1 room: some classes cannot be housed
    result = place_rooms(d, timetable(d))
    assert result["unplaced"] and {u["reason_code"] for u in result["unplaced"]} == {"no_room"}
    assert {"section", "subject", "day", "start", "reason"} <= set(result["unplaced"][0])
    no_double_booking(result)
    assert result["ok"] is False


def test_a_room_too_small_is_never_used():
    d = data(sections=1, rooms=2)
    d["rooms"][0]["seats"] = 10
    result = place_rooms(d, timetable(d))
    assert {r for _, _, r in rooms_of(result)} == {"A2"} and result["unplaced"] == []


def test_every_room_too_small_leaves_all_theory_unplaced():
    d = data(sections=1, rooms=2, seats=10)
    result = place_rooms(d, timetable(d))
    assert {u["reason_code"] for u in result["unplaced"]} == {"no_room"} and rooms_of(result) == []


def test_lab_rooms_are_never_used_for_theory():
    d = data(sections=1, rooms=1)
    d["rooms"].append(room("L1", kind="lab"))
    result = place_rooms(d, timetable(d))
    assert {r for _, _, r in rooms_of(result)} == {"A1"}


def test_rooms_booked_by_lab_classes_are_busy_for_theory():
    d = data(sections=1, rooms=1)
    tt = timetable(d)
    other = {"1CSE09": {"classes": [{"day": c["day"], "periods": c["periods"], "start": c["start"], "end": c["end"], "subjectId": "PHYL",
                                      "rooms": [{"batch": "", "roomId": "A1"}]} for c in tt["1CSE01"]["classes"][:3]],
                        "teaching": []}}
    result = place_rooms(d, {**tt, **other}, sections=["1CSE01"])
    taken = {(c["day"], c["start"]) for c in other["1CSE09"]["classes"]}
    assert result["unplaced"] and {(u["day"], u["start"]) for u in result["unplaced"]} <= taken
    assert not [1 for _, c, r in rooms_of(result) if (c["day"], c["start"]) in taken]


def test_only_the_named_sections_are_given_rooms_and_the_others_are_left_alone():
    d = data(sections=2, rooms=2)
    tt = timetable(d)
    result = place_rooms(d, tt, sections=["1CSE02"])
    assert set(result["sections"]) == {"1CSE02"} and result["homes"] == {"1CSE02": "A1"}


def test_sections_given_rooms_earlier_keep_them_and_their_rooms_stay_busy():
    d = data(sections=2, rooms=2)
    tt = timetable(d)
    first = place_rooms(d, tt, sections=["1CSE01"])
    both = {**tt, **first["sections"]}
    second = place_rooms(d, both, sections=["1CSE02"])
    assert second["homes"]["1CSE02"] != first["homes"]["1CSE01"]
    assert check({**first["sections"], **second["sections"]}, types(d), limits(d)) == []


def test_a_room_with_unknown_seats_is_used_and_noted():
    d = data(sections=1, rooms=1)
    del d["rooms"][0]["seats"]
    result = place_rooms(d, timetable(d))
    assert result["unplaced"] == [] and [n["code"] for n in result["notes"]] == ["unknown_seats"] and result["notes"][0]["room"] == "A1"


def test_a_section_with_no_home_is_noted():
    d = data(sections=2, rooms=1)
    assert ("no_home", "1CSE02") in {(n["code"], n["section"]) for n in place_rooms(d, timetable(d))["notes"]}


def test_times_and_teachers_are_not_changed():
    d = data()
    tt = timetable(d)
    result = place_rooms(d, tt)
    for code, s in result["sections"].items():
        assert s["teaching"] == tt[code]["teaching"]
        assert [(c["day"], c["periods"], c["subjectId"]) for c in s["classes"]] == [(c["day"], c["periods"], c["subjectId"]) for c in tt[code]["classes"]]


def test_the_input_is_never_changed_and_the_result_is_repeatable():
    d = data()
    tt = timetable(d)
    before = (copy.deepcopy(d), copy.deepcopy(tt))
    first = place_rooms(d, tt)
    assert (d, tt) == before and first == place_rooms(copy.deepcopy(d), copy.deepcopy(tt))


def test_lab_classes_keep_their_rooms():
    d = data(sections=1, rooms=1)
    d["subjects"].append({"programme": "CSE", "semester": 1, "subject_code": "26PL", "short_name": "PHYL", "type": "lab", "periods_per_week": 2, "block_periods": 2})
    d["labs"] = [{"lab_name": "Phy", "short_name": "PHYL", "programme": "CSE", "rooms": ["L1", "L2"], "batch_limit": 40}]
    d["rooms"] += [room("L1", kind="lab"), room("L2", kind="lab")]
    d["faculty"] += [{"faculty_id": "L1T", "name": "x", "lab_subjects": ["26PL"], "lab_hours": 8, "theory_hours": 0},
                     {"faculty_id": "L2T", "name": "x", "lab_subjects": ["26PL"], "lab_hours": 8, "theory_hours": 0}]
    labs = place_labs(d)
    tt = place_theory(d, fixed=labs["sections"])["sections"]
    result = place_rooms(d, tt)
    lab = [c for _, c in items(result) if c["subjectId"] == "PHYL"]
    assert lab and lab == [c for c in labs["sections"]["1CSE01"]["classes"]] and result["unplaced"] == []
