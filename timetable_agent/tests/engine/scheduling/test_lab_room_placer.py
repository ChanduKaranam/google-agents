"""Lab rooms: each lab class in batches, each batch in its own room of that lab, never two classes in one room at once."""
from timetable_builder.engine.scheduling.checker import check
from timetable_builder.engine.scheduling.lab_room_placer import batch_count, place_lab_rooms


def lab(day="Mon", periods=(1, 2), subject="C lab"):
    return {"subjectId": subject, "type": "lab", "day": day, "start": f"0{8 + periods[0]}:00", "end": "x", "periods": list(periods), "rooms": []}


def theory(day="Mon", period=3):
    return {"subjectId": "Maths", "type": "theory", "day": day, "start": f"{10 + period}:00", "end": "x", "periods": [period], "rooms": []}


def data(rooms, sections=("S1",), students=60, batches=None):
    return {"rooms": [{"room": n, "type": "lab", "seats": seats} for n, seats in rooms],
            "sections": [{"section": s, "programme": "CSE", "students": students, **({"lab_batches": batches} if batches else {})}
                         for s in sections]}


LABS = {("cse", "c lab"): ["A922", "A905", "A906"]}


def test_how_many_batches_comes_from_the_seats_else_the_section():
    assert batch_count({"students": 60}, 30) == 2 and batch_count({"students": 61}, 30) == 3 and batch_count({"students": 20}, 30) == 1
    assert batch_count({"students": 60, "lab_batches": 3}, None) == 3 and batch_count({"students": 60}, None) == 2


def test_each_batch_gets_its_own_room_of_that_lab():
    placed, problems = place_lab_rooms(data([("A922", 30), ("A905", 30), ("A906", 30)]), {"S1": {"classes": [lab()], "teaching": []}}, LABS)
    assert placed["S1"]["classes"][0]["rooms"] == [{"roomId": "A922", "batch": "B1"}, {"roomId": "A905", "batch": "B2"}] and problems == []


def test_two_sections_at_the_same_time_never_share_a_room_and_the_short_one_is_named():
    timetable = {s: {"classes": [lab()], "teaching": []} for s in ("S1", "S2")}
    placed, problems = place_lab_rooms(data([("A922", 30), ("A905", 30), ("A906", 30)], ("S1", "S2")), timetable, LABS)
    assert [r["roomId"] for r in placed["S2"]["classes"][0]["rooms"]] == ["A906"]
    assert problems == [{"section": "S2", "subject": "C lab", "day": "Mon", "periods": [1, 2], "need": 2, "code": "lab_rooms_short", "got": 1, "free_times": []}]
    assert not [p for p in check(placed, {"C lab": "lab"}, {}) if p.get("code") == "room_clash"]


def test_a_section_keeps_its_rooms_for_a_lab_and_other_times_are_free_again():
    timetable = {"S1": {"classes": [lab("Mon"), lab("Tue")], "teaching": []}, "S2": {"classes": [lab("Tue", (3, 4))], "teaching": []}}
    placed, problems = place_lab_rooms(data([("A922", 30), ("A905", 30), ("A906", 30)], ("S1", "S2")), timetable, LABS)
    assert [[r["roomId"] for r in c["rooms"]] for c in placed["S1"]["classes"]] == [["A922", "A905"]] * 2
    assert [r["roomId"] for r in placed["S2"]["classes"][0]["rooms"]] == ["A922", "A905"] and problems == []


def test_theory_goes_to_the_own_classroom_and_a_lab_with_no_rooms_is_a_problem():
    timetable = {"S1": {"classes": [theory(), lab(subject="Physics lab")], "teaching": []}}
    placed, problems = place_lab_rooms(data([]), timetable, LABS, {"S1": "A101"})
    assert placed["S1"]["classes"][0]["rooms"] == [{"roomId": "A101"}] and placed["S1"]["classes"][1]["rooms"] == []
    assert [p["code"] for p in problems] == ["lab_without_rooms"]


def test_one_batch_has_no_batch_name():
    placed, _ = place_lab_rooms(data([("A922", 70)]), {"S1": {"classes": [lab()], "teaching": []}}, LABS)
    assert placed["S1"]["classes"][0]["rooms"] == [{"roomId": "A922"}]


# --- step 4 with the lab rooms: spread, swap, try again -------------------------------------------------------------------

from timetable_builder.engine.data import setup
from timetable_builder.engine.reports.grid_view import section_grid
from timetable_builder.engine.scheduling import rules
from timetable_builder.engine.scheduling.lab_room_placer import LabRooms, missing_batches, swap_batches
from timetable_builder.engine.scheduling.subject_placer import place_subjects

SCOPE = {"year": 1, "semester": 1, "branches": ["CSE"], "cycle": ""}


def week_data(count, lab_names):
    """`count` CSE sections of 60, a C lab and a Maths lab of 2 periods a week, 30-seat lab rooms."""
    subjects = [{"programme": "CSE", "name": n, "type": "lab", "periods_per_week": 2} for n in ("C lab", "Maths lab")]
    rooms = [{"room": r, "type": "lab", "seats": 30} for names in lab_names.values() for r in names]
    return {"sections": setup.make_sections(1, 1, "CSE", count, 60), "time_grid": setup.standard_time_grid(1),
            "subjects": subjects, "rooms": rooms}


def lab_classes(result):
    return [(s, c) for s, m in result["timetable"].items() for c in m["classes"] if c["type"] == "lab"]


def test_with_the_rooms_the_labs_spread_so_every_batch_has_a_room():
    names = {("cse", "c lab"): ["C1", "C2"], ("cse", "maths lab"): ["M1", "M2"]}
    data = week_data(12, names)
    alone = place_subjects(data, SCOPE, data["sections"])
    assert len({(c["day"], c["start"]) for _, c in lab_classes(alone)}) < 12  # without rooms, labs pile up at the same times
    result = place_subjects(data, SCOPE, data["sections"], names)
    assert result["lab_rooms_short"] == [] and not any(missing_batches(c) for _, c in lab_classes(result))
    booked = [(r["roomId"], c["day"], p) for _, c in lab_classes(result) for r in c["rooms"] for p in c["periods"]]
    assert len(booked) == len(set(booked))  # never two classes in one room at once
    assert all([r["batch"] for r in c["rooms"]] == ["B1", "B2"] for _, c in lab_classes(result))


def test_a_batch_without_a_room_swaps_labs_and_each_batch_still_gets_each_lab_once():
    names = {("cse", "c lab"): ["C1", "C2"], ("cse", "maths lab"): ["M1", "M2", "M3"]}
    data = week_data(1, names)
    section = data["sections"][0]
    rooms = LabRooms(data, names)
    rooms.book({"section": "X"}, "C lab", "Mon", [1, 2], "C2")  # another section has C2 on Monday morning
    c_lab = {"subjectId": "C lab", "type": "lab", "day": "Mon", "start": "08:30", "end": "10:30", "periods": [1, 2], "batches": 2,
             "rooms": rooms.take(section, "C lab", "Mon", [1, 2])}
    maths = {"subjectId": "Maths lab", "type": "lab", "day": "Tue", "start": "08:30", "end": "10:30", "periods": [1, 2], "batches": 2,
             "rooms": rooms.take(section, "Maths lab", "Tue", [1, 2])}
    timetable = {section["section"]: {"classes": [c_lab, maths], "teaching": []}}
    assert missing_batches(c_lab) == ["B2"]
    assert swap_batches([section], timetable, rooms) == 1
    got = {(c["day"], c["batch"]): (c["subjectId"], [r["roomId"] for r in c["rooms"]]) for c in timetable[section["section"]]["classes"]}
    assert got == {("Mon", "B1"): ("C lab", ["C1"]), ("Mon", "B2"): ("Maths lab", ["M1"]),
                   ("Tue", "B1"): ("Maths lab", ["M1"]), ("Tue", "B2"): ("C lab", ["C1"])}
    classes = timetable[section["section"]]["classes"]
    assert not any(missing_batches(c) for c in classes)
    assert [k for k, _ in rules.section_problems(data["time_grid"], classes)] == []  # different labs for different batches is fine
    data["sections"] = [section]
    cell = section_grid(data, timetable, section["section"])["cells"]["Mon"][1]
    assert cell["subject"] == "C lab (B1) / Maths lab (B2)" and cell["room_labels"] == ["B1 C1", "B2 M1"]


def test_when_rooms_cannot_be_found_it_tries_again_and_names_the_sections_left_short():
    names = {("cse", "c lab"): ["C1"], ("cse", "maths lab"): ["M1"]}  # one room each, two batches a section: never enough
    data = week_data(2, names)
    result = place_subjects(data, SCOPE, data["sections"], names)
    assert result["lab_rooms_short"] == ["1CSE01", "1CSE02"]
    assert sum(len(m["classes"]) for m in result["timetable"].values()) >= 4  # every lab is still placed


def test_a_lab_uses_its_own_rooms_before_rooms_other_labs_share():
    names = {("cse", "c lab"): ["S1", "C1", "C2"], ("cse", "maths lab"): ["S1", "M1"]}  # S1 is listed for both labs
    rooms = LabRooms(week_data(1, names), names)
    assert rooms.free({"section": "1CSE01", "programme": "CSE"}, "C lab", "Mon", [1, 2]) == ["C1", "C2", "S1"]


def test_the_repair_moves_a_lab_left_short_to_a_time_its_batches_have_rooms():
    from timetable_builder.engine.scheduling.subject_placer import _Week, _repair
    names = {("cse", "c lab"): ["C1", "C2"]}
    data = week_data(1, names)
    section = data["sections"][0]
    rooms = LabRooms(data, names)
    rooms.book({"section": "X"}, "C lab", "Mon", [1, 2], "C2")
    week = _Week(data, data["subjects"], section, 0)
    c = {"subjectId": "C lab", "type": "lab", "day": "Mon", "start": "08:30", "end": "10:30", "periods": [1, 2], "batches": 2,
         "rooms": rooms.take(section, "C lab", "Mon", [1, 2])}
    week.put(c)
    assert missing_batches(c) == ["B2"]
    _repair({0: week}, rooms)
    assert not missing_batches(c) and (c["day"], c["periods"]) != ("Mon", [1, 2]) and week.classes == [c]
    assert ("C1", "Mon", 1) not in rooms.busy  # its old room is free again


def test_a_short_lab_says_when_a_room_is_free_or_that_none_ever_is():
    from timetable_builder.agent.steps.step5 import lab_room_lines
    names = {("cse", "c lab"): ["C1", "C2"]}
    data = week_data(2, names)
    data["rooms"] = [{"room": n, "type": "lab", "seats": 30} for n in ("C1", "C2")]
    timetable = {s["section"]: {"classes": [lab()], "teaching": []} for s in data["sections"]}  # both on Mon P1–P2
    _, problems = place_lab_rooms(data, timetable, names)
    assert problems[0]["section"] == "1CSE02" and problems[0]["free_times"]  # another time has both rooms
    line = lab_room_lines(problems)[0]
    assert "ask me to move the class there" in line and "1CSE02" in line
    full = {"1CSE01": {"classes": [lab(d, p) for d in ("Mon", "Tue", "Wed", "Thu", "Fri") for p in ((1, 2), (3, 4), (5, 6))], "teaching": []}}
    full["1CSE02"] = {"classes": [lab("Mon")], "teaching": []}
    _, problems = place_lab_rooms(data, full, names)  # 1CSE01 takes both rooms all week
    assert [p["free_times"] for p in problems if p["section"] == "1CSE02"] == [[]]
    assert any("No C lab room is free at any time this section is free: add a room for it, or more seats." in l
               for l in lab_room_lines(problems))


def test_a_lab_takes_a_room_in_the_morning_rather_than_none_after_lunch_and_the_afternoons_are_shared():
    names = {("cse", "c lab"): ["C1", "C2"], ("cse", "maths lab"): ["M1", "M2"]}
    data = week_data(10, names)  # each lab's rooms give 5 sections an afternoon: 10 labs of the 20
    result = place_subjects(data, SCOPE, data["sections"], names)
    assert result["lab_rooms_short"] == []
    assert rules.labs_after_lunch(data["time_grid"], data["sections"], result["timetable"]) == (10, 20)
    each = [sum(c["start"] >= "13:45" for c in m["classes"]) for m in result["timetable"].values()]
    assert each == [1] * 10  # one each, not two for the first five sections


def test_a_lab_with_no_room_is_not_counted_as_after_lunch_and_its_batches_count_once():
    data = week_data(1, {})
    lab = {"subjectId": "C lab", "type": "lab", "day": "Mon", "start": "13:45", "end": "15:35", "periods": [5, 6], "batches": 2}
    both = {"rooms": [{"roomId": "C1", "batch": "B1"}, {"roomId": "C2", "batch": "B2"}]}
    count = lambda *classes: rules.labs_after_lunch(data["time_grid"], data["sections"], {"1CSE01": {"classes": list(classes)}})  # noqa: E731
    assert count({**lab, **both}) == (1, 1) and count({**lab, "rooms": []}) == (0, 1)
    assert count({**lab, "batch": "B1", "rooms": both["rooms"][:1]}, {**lab, "batch": "B2", "rooms": both["rooms"][1:]}) == (1, 1)
