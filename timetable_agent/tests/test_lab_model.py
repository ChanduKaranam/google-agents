from builder.lab_model import build_groups, parse_days, period_blocks

GRID = [{"year": 1, "working_days": "Mon-Fri", "period": f"P{n}", "start": s, "end": e} for n, (s, e) in enumerate([
    ("08:30", "09:30"), ("09:30", "10:30"), ("10:45", "11:45"), ("11:45", "12:45"), ("13:45", "14:45"), ("14:45", "15:45")], start=1)]


def base():
    return {
        "time_grid": [dict(r) for r in GRID],
        "sections": [{"section": "1CSE01", "programme": "CSE", "year": 1, "semester": 1, "cycle": "Physics", "students": 61, "lab_batches": 2}],
        "subjects": [
            {"programme": "CSE", "semester": 1, "subject_code": "26BEPHY106", "short_name": "PHYL", "type": "lab", "periods_per_week": 2, "block_periods": 2},
            {"programme": "CSE", "semester": 1, "subject_code": "26BEPHY101", "short_name": "PHY", "type": "theory", "periods_per_week": 3, "block_periods": 1}],
        "labs": [{"lab_name": "Physics lab", "short_name": "PHYL", "programme": "CSE", "cycle": "Physics", "rooms": ["LA1", "LA2"], "batch_limit": 31}],
        "rooms": [{"room": "LA1", "type": "lab", "seats": 31}, {"room": "LA2", "type": "lab", "seats": 31}],
        "faculty": [{"faculty_id": "T001", "name": "Dr. A", "lab_subjects": ["26BEPHY106"], "lab_hours": 4}],
    }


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


def test_a_lab_subject_becomes_sessions_with_batches_a_room_pool_and_teachers():
    [group], problems = build_groups(base())
    assert problems == []
    assert (group["section"], group["subject"], group["session"], group["sessions"]) == ("1CSE01", "PHYL", 1, 1)
    assert group["batches"] == ["B1", "B2"] and group["block"] == 2 and group["rooms"] == ["LA1", "LA2"]
    assert group["batch_size"] == 31 and group["teachers"] == ["T001"] and group["year"] == 1
    assert group["seats"] == {"LA1": 31, "LA2": 31}


def test_theory_subjects_are_not_placed_here():
    assert [g["subject"] for g in build_groups(base())[0]] == ["PHYL"]


def test_a_section_with_one_batch_has_one_unnamed_batch():
    data = base()
    data["sections"][0]["lab_batches"] = 1
    assert build_groups(data)[0][0]["batches"] == [""]


def test_each_session_of_a_subject_is_its_own_group():
    data = base()
    data["subjects"][0]["periods_per_week"] = 6
    groups = build_groups(data)[0]
    assert [(g["session"], g["sessions"]) for g in groups] == [(1, 3), (2, 3), (3, 3)]


def test_a_subject_whose_periods_are_not_whole_blocks_is_a_problem():
    data = base()
    data["subjects"][0]["periods_per_week"] = 3
    groups, problems = build_groups(data)
    assert groups == [] and [(p["code"], p["subject"]) for p in problems] == [("bad_block", "PHYL")]


def test_a_lab_subject_with_no_matching_lab_is_a_problem():
    data = base()
    data["labs"][0]["short_name"] = "CHEL"
    assert [p["code"] for p in build_groups(data)[1]] == ["no_lab"]


def test_a_lab_with_no_programme_matches_any_programme_in_its_cycle():
    data = base()
    del data["labs"][0]["programme"]
    assert build_groups(data)[0][0]["rooms"] == ["LA1", "LA2"]
    data["labs"][0]["cycle"] = "Electronics"
    assert [p["code"] for p in build_groups(data)[1]] == ["no_lab"]


def test_a_cycle_written_as_its_first_letter_matches_the_full_name():
    data = base()
    data["sections"][0]["cycle"] = "P"
    assert len(build_groups(data)[0]) == 1


def test_a_lab_subject_with_no_short_name_is_a_problem():
    data = base()
    del data["subjects"][0]["short_name"]
    assert [p["code"] for p in build_groups(data)[1]] == ["no_short_name"]


def test_a_year_with_no_time_grid_is_a_problem():
    data = base()
    data["sections"][0]["year"] = 2
    assert [p["code"] for p in build_groups(data)[1]] == ["no_time_grid"]


def test_a_lab_subject_nobody_can_teach_still_makes_groups_with_no_teachers():
    data = base()
    data["faculty"] = []
    assert build_groups(data)[0][0]["teachers"] == []


def test_only_the_named_sections_are_grouped():
    data = base()
    data["sections"].append({**data["sections"][0], "section": "1CSE02"})
    assert {g["section"] for g in build_groups(data, sections=["1CSE02"])[0]} == {"1CSE02"}
