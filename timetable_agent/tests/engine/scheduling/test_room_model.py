"""Tests for engine/scheduling/room_model.py."""
from timetable_builder.engine.scheduling.room_model import classrooms, home_rooms


def section(code, students=60, programme="CSE"):
    return {"section": code, "programme": programme, "year": 1, "semester": 1, "students": students, "lab_batches": 2}


def room(name, seats=60, department="CSE", kind="class"):
    row = {"room": name, "type": kind, "department": department, "seats": seats}
    return {k: v for k, v in row.items() if v is not None}


def test_only_classrooms_are_eligible_and_both_spellings_of_the_type_count():
    data = {"rooms": [room("A1"), room("A2", kind="classroom"), room("L1", kind="lab"), room("L2", kind="Lab")]}
    assert [r["room"] for r in classrooms(data)] == ["A1", "A2"]


def test_a_room_with_no_department_or_seats_is_still_eligible():
    data = {"rooms": [room("A1", seats=None, department=None)]}
    assert classrooms(data) == [{"room": "A1", "department": None, "seats": None}]


def test_a_section_gets_a_room_of_its_own_department_first():
    data = {"sections": [section("S1")], "rooms": [room("A1", department="ECE"), room("A2", department="CSE")]}
    assert home_rooms(data)[0] == {"S1": "A2"}


def test_open_rooms_come_before_other_departments():
    data = {"sections": [section("S1")], "rooms": [room("A1", department="ECE"), room("A2", department=None)]}
    assert home_rooms(data)[0] == {"S1": "A2"}


def test_another_departments_room_is_used_when_nothing_else_fits():
    data = {"sections": [section("S1")], "rooms": [room("A1", department="ECE")]}
    assert home_rooms(data)[0] == {"S1": "A1"}


def test_the_smallest_room_that_fits_is_taken():
    data = {"sections": [section("S1", 50)], "rooms": [room("A1", 120), room("A2", 60), room("A3", 40)]}
    assert home_rooms(data)[0] == {"S1": "A2"}


def test_a_room_is_never_the_home_of_two_sections():
    data = {"sections": [section("S1"), section("S2")], "rooms": [room("A1"), room("A2")]}
    homes = home_rooms(data)[0]
    assert sorted(homes) == ["S1", "S2"] and len(set(homes.values())) == 2


def test_bigger_sections_choose_first():
    data = {"sections": [section("S1", 30), section("S2", 70)], "rooms": [room("A1", 40), room("A2", 80)]}
    assert home_rooms(data)[0] == {"S1": "A1", "S2": "A2"}


def test_a_section_with_no_room_left_has_no_home_and_a_problem():
    data = {"sections": [section("S1"), section("S2")], "rooms": [room("A1")]}
    homes, problems = home_rooms(data)
    assert homes == {"S1": "A1"} and [(p["code"], p["section"]) for p in problems] == [("no_home", "S2")]


def test_a_room_too_small_is_not_a_home():
    data = {"sections": [section("S1", 60)], "rooms": [room("A1", 40)]}
    homes, problems = home_rooms(data)
    assert homes == {} and [p["code"] for p in problems] == ["no_home"]


def test_a_room_with_unknown_seats_fits_but_comes_after_rooms_known_to_fit():
    data = {"sections": [section("S1")], "rooms": [room("A1", seats=None), room("A2", 200)]}
    assert home_rooms(data)[0] == {"S1": "A2"}
    data["rooms"] = [room("A1", seats=None)]
    assert home_rooms(data)[0] == {"S1": "A1"}


def test_only_the_named_sections_get_homes():
    data = {"sections": [section("S1"), section("S2")], "rooms": [room("A1"), room("A2")]}
    assert list(home_rooms(data, sections=["S2"])[0]) == ["S2"]


def test_rooms_already_taken_are_not_offered_as_homes():
    data = {"sections": [section("S1")], "rooms": [room("A1"), room("A2")]}
    assert home_rooms(data, taken={"A1"})[0] == {"S1": "A2"}
