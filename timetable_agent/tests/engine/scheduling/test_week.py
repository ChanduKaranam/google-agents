"""The week's building blocks (scheduling/week.py): days, times and runs of periods."""
from timetable_builder.engine.scheduling.week import parse_days, period_blocks

from support.data import GRID


def test_days_are_read_from_a_range_or_a_list():
    assert parse_days("Mon-Fri") == ["Mon", "Tue", "Wed", "Thu", "Fri"]
    assert parse_days("Mon-Sat")[-1] == "Sat" and parse_days("Mon, Wed ,Fri") == ["Mon", "Wed", "Fri"]
    assert parse_days("Monday to Friday") == ["Mon", "Tue", "Wed", "Thu", "Fri"]


def test_a_block_is_consecutive_periods_with_no_break_between():
    blocks = period_blocks(GRID, 2)
    mon = [(b["periods"], b["start"], b["end"]) for b in blocks if b["day"] == "Mon"]
    assert mon == [([1, 2], "08:30", "10:30"), ([3, 4], "10:45", "12:45"), ([5, 6], "13:45", "15:45")]
    assert len(blocks) == 15 and blocks[0]["day"] == "Mon" and blocks[-1]["day"] == "Fri"


def test_one_period_blocks_are_every_period():
    assert len(period_blocks(GRID, 1)) == 30


def test_times_written_without_a_leading_zero_are_the_same_times():
    grid = [{**GRID[0], "start": "8:30"}] + GRID[1:]
    assert period_blocks(grid, 2)[0]["start"] == "08:30"


def test_windows_keep_only_blocks_that_fit_inside_one_window():
    blocks = period_blocks(GRID, 2, windows=[("10:45", "12:45"), ("13:45", "15:35")])
    assert {b["start"] for b in blocks} == {"10:45"}  # 13:45-15:45 runs past 15:35
    assert len(period_blocks(GRID, 1, windows=[("08:30", "09:30")])) == 5


