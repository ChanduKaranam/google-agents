"""Tests for engine/reports/grid_view.py."""
from timetable_builder.engine.reports.grid_view import COLOURS, grid_text, section_grid

from support.data import built


def test_a_grid_has_the_days_and_the_periods_of_the_sections_year():
    d, tt = built()
    grid = section_grid(d, tt, "1CSE01")
    assert grid["section"] == "1CSE01" and grid["days"] == ["Mon", "Tue", "Wed", "Thu", "Fri"]
    assert [(p["number"], p["start"], p["end"]) for p in grid["periods"]][:3] == [(1, "08:30", "09:30"), (2, "09:30", "10:30"), (3, "10:45", "11:45")]
    assert [p["break_before"] for p in grid["periods"]] == [False, False, True, False, True, False]


def test_every_period_of_every_day_has_a_cell_and_the_cells_add_up_to_the_classes():
    d, tt = built()
    grid = section_grid(d, tt, "1CSE01")
    cells = [grid["cells"][day][p["number"]] for day in grid["days"] for p in grid["periods"]]
    assert len(cells) == 30
    assert sum(1 for c in cells if c["kind"] != "free") == sum(len(c["periods"]) for c in tt["1CSE01"]["classes"])


def test_cells_are_coloured_by_kind_and_the_colours_are_in_the_legend():
    d, tt = built()
    grid = section_grid(d, tt, "1CSE01")
    kinds = {c["kind"] for row in grid["cells"].values() for c in row.values()}
    assert kinds == {"lab", "theory", "activity", "free"} and grid["legend"] == COLOURS
    assert all(c["colour"] == COLOURS[c["kind"]] for row in grid["cells"].values() for c in row.values())
    assert len(set(COLOURS.values())) == len(COLOURS)


def test_a_two_period_class_fills_both_cells_and_marks_the_first():
    d, tt = built()
    grid = section_grid(d, tt, "1CSE01")
    lab = next(c for c in tt["1CSE01"]["classes"] if c["subjectId"] == "PHYL lab")
    first, second = (grid["cells"][lab["day"]][n] for n in lab["periods"])
    assert (first["first"], second["first"]) == (True, False) and first["subject"] == second["subject"] == "PHYL lab" and first["periods"] == 2


def test_a_theory_cell_says_the_teacher_and_the_room_and_a_lab_cell_its_teacher():
    d, tt = built()
    grid = section_grid(d, tt, "1CSE01")
    theory = next(c for c in tt["1CSE01"]["classes"] if c["subjectId"] == "MAT")
    cell = grid["cells"][theory["day"]][theory["periods"][0]]
    assert cell["teachers"] == [next(t["facultyId"] for t in tt["1CSE01"]["teaching"] if t["subjectId"] == "MAT")] and cell["rooms"] == ["A101"]
    lab = next(c for c in tt["1CSE01"]["classes"] if c["subjectId"] == "PHYL lab")
    cell = grid["cells"][lab["day"]][lab["periods"][0]]
    assert cell["kind"] == "lab" and len(cell["teachers"]) == 1 and cell["rooms"] == [] and cell["batches"] == []  # labs get rooms later


def test_a_class_that_clashes_is_marked_as_a_clash():
    d, tt = built()
    other = tt["1CSE02"]["classes"][0]
    clash = dict(tt["1CSE01"]["classes"][0], rooms=other["rooms"])
    tt["1CSE02"]["classes"].append({**clash, "day": other["day"], "periods": other["periods"], "start": other["start"], "end": other["end"]})
    grid = section_grid(d, tt, "1CSE02")
    assert any(c["kind"] == "clash" for row in grid["cells"].values() for c in row.values())


def test_unplaced_items_of_the_section_are_listed_beside_the_grid():
    d, tt = built()
    items = [{"section": "1CSE01", "subject": "PHY", "reason": "x"}, {"section": "1CSE02", "subject": "MAT", "reason": "y"}]
    assert section_grid(d, tt, "1CSE01", items)["unplaced"] == [items[0]]


def test_an_unknown_section_is_an_error():
    d, tt = built()
    try:
        section_grid(d, tt, "nope")
    except KeyError as error:
        assert "nope" in str(error)
    else:
        raise AssertionError("expected KeyError")


def test_the_text_grid_is_a_table_with_a_row_for_each_day_and_a_column_for_each_period():
    d, tt = built()
    grid = section_grid(d, tt, "1CSE01")
    lines = grid_text(grid).splitlines()
    assert lines[0].startswith("| Day |") and "P1 08:30" in lines[0] and "Mon" not in lines[0]
    assert len(lines) == 2 + len(grid["days"]) and lines[1].startswith("|---")
    assert [line.split("|")[1].strip() for line in lines[2:]] == grid["days"]
    assert lines[0].count("|") == len(grid["periods"]) + 2 and all(line.count("|") == lines[0].count("|") for line in lines)
    from timetable_builder.engine.reports.grid_view import _text
    for line, day in zip(lines[2:], grid["days"]):  # each day's row holds that day's own cells, in period order
        assert [c.strip() for c in line.split("|")[2:-1]] == [_text(grid["cells"][day][p["number"]]) for p in grid["periods"]]
    assert any("PHYL" in line for line in lines)


def test_the_input_is_never_changed():
    import copy
    d, tt = built()
    before = (copy.deepcopy(d), copy.deepcopy(tt))
    section_grid(d, tt, "1CSE01")
    assert (d, tt) == before


def test_a_class_without_a_room_does_not_show_an_empty_room_slot():
    d, tt = built()
    tt = {k: {**v, "classes": [{**c, "rooms": []} for c in v["classes"]]} for k, v in tt.items()}
    text = grid_text(section_grid(d, tt, "1CSE01"))
    assert "(;" not in text and "MAT (T00" in text
