"""Tests for engine/data/combine_inputs.py."""
import pytest

from timetable_builder.engine.data.combine_inputs import add_input, checklist, new_state, resolve


def src(file, row=1):
    return {"file": file, "sheet": "S", "row": row}


def teacher(name, department="Mathematics", source=None, **more):
    row = {"faculty_id": "T001", "name": name, "department": department, "designation": "Professor",
           "theory_hours": 9, "lab_hours": 6, "source": source or src("a.xlsx"), **more}
    return row


def with_input(state, kind, rows, name="a.xlsx"):
    return add_input(state, {kind: rows}, name)


def test_the_first_file_becomes_the_data_and_faculty_get_fresh_ids():
    state = with_input(new_state(), "faculty", [teacher("Dr. A", faculty_id="X9"), teacher("Dr. B")])
    assert [r["faculty_id"] for r in state["data"]["faculty"]] == ["T001", "T002"]


def test_a_second_file_adds_new_people_and_the_ids_continue():
    state = with_input(new_state(), "faculty", [teacher("Dr. A"), teacher("Dr. B")])
    state = with_input(state, "faculty", [teacher("Dr. C", source=src("b.xlsx"))], "b.xlsx")
    assert [(r["faculty_id"], r["name"]) for r in state["data"]["faculty"]][2] == ("T003", "Dr. C")


def test_the_same_teacher_with_the_same_values_in_two_files_is_merged():
    state = with_input(new_state(), "faculty", [teacher("Dr. A")])
    state = with_input(state, "faculty", [teacher("Dr. A", source=src("b.xlsx", 5))], "b.xlsx")
    rows = state["data"]["faculty"]
    assert len(rows) == 1 and rows[0]["faculty_id"] == "T001"
    assert rows[0]["also_in"] == [src("b.xlsx", 5)] and state["conflicts"] == []
    assert state["inputs"][1]["merged"] == {"faculty": 1} and state["inputs"][1]["added"] == {}


def test_a_blank_is_filled_from_the_other_file():
    first = teacher("Dr. A")
    del first["designation"]
    state = with_input(new_state(), "faculty", [first])
    state = with_input(state, "faculty", [teacher("Dr. A", source=src("b.xlsx"))], "b.xlsx")
    assert state["data"]["faculty"][0]["designation"] == "Professor"


def test_names_match_whatever_the_dots_spaces_and_case():
    state = with_input(new_state(), "faculty", [teacher("Dr. A. Example")])
    state = with_input(state, "faculty", [teacher("DR A EXAMPLE")], "b.xlsx")
    assert len(state["data"]["faculty"]) == 1


def test_the_same_name_in_another_department_is_another_row():
    state = with_input(new_state(), "faculty", [teacher("Dr. A")])
    state = with_input(state, "faculty", [teacher("Dr. A", department="Physics")], "b.xlsx")
    assert [r["faculty_id"] for r in state["data"]["faculty"]] == ["T001", "T002"]


def test_different_values_become_a_conflict_and_the_first_value_stays():
    state = with_input(new_state(), "faculty", [teacher("Dr. A")])
    state = with_input(state, "faculty", [teacher("Dr. A", source=src("b.xlsx", 7), lab_hours=4)], "b.xlsx")
    assert state["data"]["faculty"][0]["lab_hours"] == 6
    assert state["conflicts"] == [{"sheet": "faculty", "who": ["T001"], "key": "lab_hours", "candidates": [
        {"value": 6, "source": src("a.xlsx")}, {"value": 4, "source": src("b.xlsx", 7)}]}]
    assert state["inputs"][1]["conflicts"] == 1


def test_a_conflict_on_one_cell_does_not_stop_other_blanks_being_filled():
    first = teacher("Dr. A")
    del first["designation"]
    state = with_input(new_state(), "faculty", [first])
    state = with_input(state, "faculty", [teacher("Dr. A", lab_hours=4)], "b.xlsx")
    assert state["data"]["faculty"][0]["designation"] == "Professor" and len(state["conflicts"]) == 1


def test_a_third_file_adds_a_candidate_to_the_same_conflict():
    state = with_input(new_state(), "faculty", [teacher("Dr. A")])
    state = with_input(state, "faculty", [teacher("Dr. A", lab_hours=4, source=src("b.xlsx"))], "b.xlsx")
    state = with_input(state, "faculty", [teacher("Dr. A", lab_hours=8, source=src("c.xlsx"))], "c.xlsx")
    assert len(state["conflicts"]) == 1
    assert [c["value"] for c in state["conflicts"][0]["candidates"]] == [6, 4, 8]


def test_resolving_sets_the_value_and_closes_the_conflict():
    state = with_input(new_state(), "faculty", [teacher("Dr. A")])
    state = with_input(state, "faculty", [teacher("Dr. A", lab_hours=4)], "b.xlsx")
    state = resolve(state, "faculty", ["T001"], "lab_hours", "4")
    assert state["data"]["faculty"][0]["lab_hours"] == 4 and state["conflicts"] == []


def test_resolving_something_that_is_not_in_conflict_is_an_error():
    state = with_input(new_state(), "faculty", [teacher("Dr. A")])
    with pytest.raises(KeyError):
        resolve(state, "faculty", ["T001"], "lab_hours", 4)


def test_a_repeat_inside_one_file_is_not_merged():
    state = with_input(new_state(), "faculty", [teacher("Dr. A"), teacher("Dr. A", source=src("a.xlsx", 2))])
    assert len(state["data"]["faculty"]) == 2


def test_a_theory_and_a_lab_with_the_same_code_are_different_subjects():
    base = {"programme": "CSE", "subject_code": "26BEPHY101", "name": "Maths", "periods_per_week": 3}
    state = with_input(new_state(), "subjects", [{**base, "type": "theory"}])
    state = with_input(state, "subjects", [{**base, "type": "lab"}], "b.xlsx")
    assert len(state["data"]["subjects"]) == 2


def test_the_same_subject_with_another_semester_is_a_conflict():
    base = {"programme": "CSE", "subject_code": "26BEPHY101", "type": "theory", "source": src("a.xlsx")}
    state = with_input(new_state(), "subjects", [{**base, "semester": 1}])
    state = with_input(state, "subjects", [{**base, "semester": 2, "source": src("b.xlsx")}], "b.xlsx")
    assert [(c["key"], [x["value"] for x in c["candidates"]]) for c in state["conflicts"]] == [("semester", [1, 2])]
    assert state["conflicts"][0]["who"] == ["CSE", "26BEPHY101", "theory"]


def test_rooms_labs_sections_and_the_time_grid_merge_by_their_own_identity():
    state = new_state()
    for kind, row in [("rooms", {"room": "A101", "type": "Class", "department": "CSE", "seats": 60}),
                      ("sections", {"section": "1CSE01", "programme": "CSE", "students": 60}),
                      ("labs", {"short_name": "MATL", "programme": "CSE", "lab_name": "Maths lab"}),
                      ("time_grid", {"year": 1, "period": "P1", "start": "08:30"})]:
        state = with_input(state, kind, [row])
        state = with_input(state, kind, [dict(row)], "b.xlsx")
        assert len(state["data"][kind]) == 1 and state["conflicts"] == []


def test_the_checklist_says_what_has_arrived_and_what_is_missing():
    state = with_input(new_state(), "faculty", [teacher("Dr. A"), teacher("Dr. B")])
    state = with_input(state, "subjects", [{"programme": "CSE", "subject_code": "X1", "type": "theory"}], "b.xlsx")
    assert checklist(state) == {"received": {"faculty": 2, "subjects": 1},
                                "missing": ["sections", "rooms", "labs", "time_grid"]}
    assert checklist(new_state())["missing"] == ["faculty", "sections", "subjects", "rooms", "labs", "time_grid"]


def test_adding_a_file_leaves_the_earlier_state_alone():
    first = with_input(new_state(), "faculty", [teacher("Dr. A")])
    with_input(first, "faculty", [teacher("Dr. B"), teacher("Dr. A", lab_hours=4)], "b.xlsx")
    assert len(first["data"]["faculty"]) == 1 and first["conflicts"] == [] and len(first["inputs"]) == 1


def test_an_unknown_kind_is_an_error():
    with pytest.raises(KeyError):
        add_input(new_state(), {"canteen": []}, "a.xlsx")
