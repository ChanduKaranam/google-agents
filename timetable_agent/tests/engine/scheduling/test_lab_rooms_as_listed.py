"""Rooms as the college lists them: a lab's rooms without saying which batch sits where (lab_room_placer.place_lab_rooms)."""
from timetable_builder.engine.scheduling.lab_room_placer import place_lab_rooms

DATA = {"sections": [{"section": "S1", "programme": "ECE", "students": 60, "year": 2, "lab_batches_of": {"x lab": 2, "y lab": 2}}],
        "rooms": [{"room": r, "type": "lab", "seats": 30} for r in ("L1", "L2", "L3", "L4")], "time_grid": []}
LABS = {("ece", "x lab"): ["L1", "L2", "L3", "L4"], ("ece", "y lab"): ["L1", "L2", "L3", "L4"]}
AT = {"type": "lab", "day": "Mon", "start": "08:30", "end": "10:30", "periods": [1, 2]}


def rooms_after(*classes):
    placed, problems = place_lab_rooms(DATA, {"S1": {"classes": list(classes), "teaching": []}}, LABS)
    return [[r["roomId"] for r in c["rooms"]] for c in placed["S1"]["classes"]], problems


def test_rooms_without_batch_names_each_serve_one_batch_so_no_more_are_given():
    assert rooms_after({**AT, "subjectId": "X lab", "rooms": [{"roomId": "L1"}, {"roomId": "L2"}]}) == ([["L1", "L2"]], [])


def test_one_room_for_two_batches_still_gets_one_more():
    assert rooms_after({**AT, "subjectId": "X lab", "rooms": [{"roomId": "L1"}]}) == ([["L1", "L2"]], [])


def test_batches_at_the_same_time_listing_the_same_rooms_keep_them():
    both = [{"roomId": "L1"}, {"roomId": "L2"}]
    assert rooms_after({**AT, "subjectId": "X lab", "batch": "B1", "rooms": both}, {**AT, "subjectId": "Y lab", "batch": "B2", "rooms": both}) == (
        [["L1", "L2"], ["L1", "L2"]], [])


def test_two_batches_in_one_named_room_are_still_put_apart():
    one = [{"roomId": "L1", "batch": "B1"}]
    found, problems = rooms_after({**AT, "subjectId": "X lab", "batch": "B1", "rooms": one}, {**AT, "subjectId": "Y lab", "batch": "B2", "rooms": [{"roomId": "L1", "batch": "B2"}]})
    assert found[0] == ["L1"] and found[1] != ["L1"] and len(found[1]) == 1 and problems == []
