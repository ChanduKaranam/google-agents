"""The session's setup functions: pasted tables, the scope, sections and the checklist."""
from timetable_builder.engine import session as tools
from timetable_builder.engine.data.data_format import missing
from timetable_builder.engine.data.doubt_words import SKIP, card, describe, places, suggest

PASTED_GRID = "year\tworking_days\tperiod\tstart\tend\tsource\tnote\n\n1\tMon-Fri\tP1\t08:30\t09:30\t\t\n\n1\tMon-Fri\tP2\t09:30\t10:30\t\t\n"
PASTED_SECTIONS = "section\tprogramme\tyear\tsemester\tcycle\tstudents\n\n1CSE01\tCSE\t1\t1\t\t60\n\n1CSE02\tCSE\t1\t1\t\t62\n"


def test_a_pasted_time_grid_really_loads():
    state = tools.new_state()
    result = tools.add_table(state, "time_grid", PASTED_GRID)
    assert result["ok"] and result["columns_not_used"] == ["source", "note"]
    grid = state["inputs"]["data"]["time_grid"]
    assert [(r["period"], r["start"], r["year"]) for r in grid] == [("P1", "08:30", 1), ("P2", "09:30", 1)]
    assert grid[0]["source"] == {"file": "pasted in chat", "sheet": "time_grid", "row": 2}


def test_pasted_sections_load_with_two_lab_batches():
    state = tools.new_state()
    assert tools.add_table(state, "sections", PASTED_SECTIONS)["ok"]
    rows = state["inputs"]["data"]["sections"]
    assert [(r["section"], r["students"], r["lab_batches"]) for r in rows] == [("1CSE01", 60, 2), ("1CSE02", 62, 2)]


def test_a_markdown_table_loads_too():
    state = tools.new_state()
    text = "| section | programme | year | semester | students |\n|---|---|---|---|---|\n| 1ECE01 | ECE | 1 | 1 | 58 |"
    assert tools.add_table(state, "sections", text)["ok"]
    assert state["inputs"]["data"]["sections"][0]["students"] == 58


def test_text_that_is_not_a_table_is_refused_and_nothing_changes():
    state = tools.new_state()
    assert not tools.add_table(state, "sections", "use this for now")["ok"]
    assert not tools.add_table(state, "sections", "name\tcolour\nA\tred")["ok"]
    assert not tools.add_table(state, "periods", PASTED_GRID)["ok"]
    assert not state["inputs"]["data"].get("sections")


def test_the_scope_adds_the_university_period_times_once():
    state = tools.new_state()
    result = tools.set_scope(state, "2026-27", 1, 1, ["cse", "ece"], "Physics")
    assert result["ok"] and state["scope"]["branches"] == ["CSE", "ECE"]
    assert result["period_times_added"][0] == "P1 08:30-09:30"
    assert tools.set_scope(state, "2026-27", 1, 1, ["CSE"])["period_times_added"] == []
    assert len(state["inputs"]["data"]["time_grid"]) == 7


def test_given_period_times_are_kept():
    state = tools.new_state()
    tools.add_table(state, "time_grid", PASTED_GRID)
    tools.set_scope(state, "2026-27", 1, 1, ["CSE"])
    assert len(state["inputs"]["data"]["time_grid"]) == 2


def test_sections_are_made_from_the_coordinators_answer():
    state = tools.new_state()
    assert not tools.add_sections(state, "CSE", 3, 60)["ok"]  # no scope yet
    tools.set_scope(state, "2026-27", 1, 1, ["CSE"])
    result = tools.add_sections(state, "cse", 3, 60)
    assert result["added"] == ["1CSE01", "1CSE02", "1CSE03"]
    assert tools.add_sections(state, "CSE", 3, 60)["added"] == []  # asked twice, made once
    assert "| CSE |" in result["checklist"] and "✅ 3 |" in result["checklist"]


def test_the_checklist_shows_the_scope_branches_and_doubts():
    state = tools.new_state()
    text = tools.show_checklist(state)["text"]
    assert "Scope:** ❌" in text and tools.show_checklist(state)["next"] == "scope"
    tools.set_scope(state, "2026-27", 1, 1, ["CSE"])
    assert tools.show_checklist(state)["next"] == "faculty of CSE"
    assert "checklist" in tools.status(state) and "missing" in tools.status(state)


def test_the_checklist_does_not_say_done_while_doubts_are_open():
    from support.data import full_data
    data = full_data()
    state = tools.new_state()
    state["inputs"] = {**state["inputs"], "data": data}
    state["scope"] = {"academic_year": "2026-27", "year": 1, "semester": 1, "branches": []}
    assert tools.show_checklist(state)["next"] == "done"
    data["faculty"][0]["theory_hours"] = None
    assert tools.show_checklist(state)["next"].startswith("answer the doubts (1 must be answered)")


def test_a_teacher_with_no_theory_hours_needs_no_theory_subjects():
    assert "theory_subjects" not in missing("faculty", {"theory_hours": 0})
    assert "theory_subjects" in missing("faculty", {"theory_hours": 4})
    assert "theory_subjects" in missing("faculty", {})


def blank_hours_data():
    teacher = lambda n, hours: {"faculty_id": f"T{n}", "name": f"Teacher {n}", "department": "ECE", "designation": "Professor",
                                "theory_subjects": ["E1"], "theory_hours": hours, "lab_hours": 2,
                                "source": {"file": "faculty.xlsx", "sheet": "BEC", "row": n + 3}}
    return {"faculty": [teacher(1, 4), teacher(2, None), teacher(3, None)]}


def lab_doubt():
    return {"id": "x", "check": "blank_column", "severity": "blocks", "sheet": "labs", "key": "batch_limit", "rows": [1, 2],
            "question": "?", "accepts": ["fill_column", "set_cells", "ignore"]}


def lab_data():
    lab = lambda n: {"lab_name": f"LAB {n}", "source": {"file": "rooms.xlsx", "sheet": "LABS", "row": n + 10}}
    return {"labs": [lab(1), lab(2)]}


def test_a_doubt_card_says_where_why_and_the_suggestion():
    text = card(lab_data(), lab_doubt())
    assert text.startswith("**2 labs with no batch limit** (must be answered)")
    assert "| LAB 2 | rooms.xlsx | LABS | 12 |" in text and "how many students one lab room takes" in text
    assert text.endswith("**My suggestion:** 30 (students per lab batch)")
    for internal in ("fill_column", "set_cells", "answer_doubt", "batch_limit"):
        assert internal not in text
    assert describe(lab_data(), lab_doubt(), {"type": "fill_column", "value": 30}) == "Set batch limit to 30 for these 2 rows"
    assert places(lab_data(), lab_doubt())[0] == {"who": "LAB 1", "file": "rooms.xlsx", "sheet": "LABS", "row": 11}


def test_suggestions_are_defaults_never_guesses():
    subjects = {"subjects": [{"subject_code": "C1", "type": "theory"}, {"subject_code": "C2", "type": "lab"}]}
    blank = lambda key, sheet="subjects": {"check": "blank_column", "sheet": sheet, "key": key, "rows": [1, 2],
                                           "accepts": ["fill_column", "set_cells", "ignore"]}
    assert suggest(subjects, blank("semester"), {"semester": 3})[1] == {"type": "fill_column", "value": 3}
    assert suggest(subjects, blank("block_periods"))[1]["cells"] == [{"row": 1, "key": "block_periods", "value": 1},
                                                                    {"row": 2, "key": "block_periods", "value": 2}]
    assert suggest(subjects, blank("short_name"))[1]["cells"][1]["value"] == "C2"
    assert suggest({}, blank("seats", "rooms"))[1] == {"type": "fill_column", "value": 60}
    assert suggest({}, blank("department", "rooms")) == ("skip for now", SKIP)  # no default for a department: skip, never a guess
    assert suggest({}, {"check": "same_teacher", "sheet": "faculty", "rows": [1, 2], "accepts": ["merge", "remove"]}) == ("you tell me", None)


ITEMS = [{"number": 1, "id": "a", "suggestion": {"type": "fill_column", "value": 30}},
         {"number": 2, "id": "b", "suggestion": SKIP},
         {"number": 3, "id": "c", "suggestion": None}]


def test_ok_takes_every_suggestion():
    read = tools.read_list_reply(ITEMS, "Ok")
    assert read["chosen"] == {"1": ITEMS[0]["suggestion"], "2": SKIP} and read["unclear"] == []


def test_named_items_change_and_the_rest_take_the_suggestion():
    read = tools.read_list_reply(ITEMS, "1: 25, 2 - skip; 3: 4")
    assert read["chosen"] == {"1": {"type": "fill_column", "value": 25}, "2": SKIP, "3": {"type": "fill_column", "value": 4}}
    read = tools.read_list_reply(ITEMS, "2: 12")
    assert read["chosen"] == {"1": ITEMS[0]["suggestion"], "2": {"type": "fill_column", "value": 12}}


def test_words_the_program_cannot_read_are_left_unclear_not_guessed():
    read = tools.read_list_reply(ITEMS, "1: T014 teaches it\n2: skip")
    assert read["unclear"] == [{"number": 1, "said": "t014 teaches it"}] and "1" not in read["chosen"]


def test_a_reply_that_is_not_about_the_list_is_not_understood():
    assert not tools.read_list_reply(ITEMS, "what is a batch limit")["understood"]
    assert not tools.read_list_reply(ITEMS, "7: 30")["understood"]  # no item 7
    assert not tools.read_list_reply(ITEMS, "2")["understood"]  # a bare number says nothing


def test_show_data_lists_the_must_answer_doubts_first_then_the_rest():
    state = tools.new_state()
    state["inputs"] = {**state["inputs"], "data": {**state["inputs"]["data"], **lab_data()}}
    shown = tools.show_data(state)
    assert "things to settle before building" in shown["show_this"] and shown["items"][0]["number"] == 1
    assert "| 1 | 2 labs with no batch limit |" in shown["show_this"]


def test_blank_hours_mean_the_teacher_does_not_teach_that_kind():
    state = tools.new_state()
    tools.add_table(state, "faculty", "faculty_id\tname\tdepartment\tdesignation\ttheory_subjects\ttheory_hours\tlab_hours\n"
                                      "T1\tA\tECE\tProfessor\t\t\t2\nT2\tB\tECE\tProfessor\tE1\t4\t")
    a, b = state["inputs"]["data"]["faculty"]
    assert (a["theory_hours"], a["lab_hours"], b["theory_hours"], b["lab_hours"]) == (0, 2, 4, 0)
    doubts = tools.show_data(state)["doubts"]
    assert not any("hours" in d["id"] or "theory_subjects" in d["id"] for d in tools._open(state))  # nothing to ask about
    assert "**Taken as 0:** 1 teachers with no theory hours will teach no theory; 1 with no lab hours will teach no labs" in \
        tools.show_checklist(state)["text"]


def test_a_later_file_with_real_hours_replaces_the_zero_without_a_conflict():
    state = tools.new_state()
    header = "faculty_id\tname\tdepartment\tdesignation\ttheory_subjects\ttheory_hours\tlab_hours\n"
    tools.add_table(state, "faculty", header + "T1\tA\tECE\tProfessor\tE1\t4\t")
    tools.add_table(state, "faculty", header + "T1\tA\tECE\tProfessor\tE1\t4\t3", name="second")
    row = state["inputs"]["data"]["faculty"][0]
    assert row["lab_hours"] == 3 and row["taken_as_zero"] == [] and state["inputs"]["conflicts"] == []


def test_period_times_given_later_replace_the_standard_ones():
    state = tools.new_state()
    tools.set_scope(state, "2026-27", 1, 1, ["CSE"])
    assert tools.add_table(state, "time_grid", PASTED_GRID)["ok"]
    grid = state["inputs"]["data"]["time_grid"]
    assert [(r["period"], r["start"]) for r in grid] == [("P1", "08:30"), ("P2", "09:30")] and state["inputs"]["conflicts"] == []


def test_section_doubts_wait_while_subject_semesters_are_blank():
    from support.data import full_data
    data = full_data()
    for row in data["subjects"]:
        row["semester"] = None
    state = tools.new_state()
    state["inputs"] = {**state["inputs"], "data": data}
    state["scope"] = {"semester": data["sections"][0]["semester"]}
    shown = tools.show_data(state)
    assert "I found **1 thing to settle" in shown["show_this"]
    assert "no semester" in shown["show_this"] and "has no subjects" not in shown["show_this"]
    read_all = tools.answer_list(state, shown["items"], "ok")
    assert all(d["what"] for d in read_all["done"]) and read_all["failed"] == []
    assert {r["semester"] for r in state["inputs"]["data"]["subjects"]} == {data["sections"][0]["semester"]}
    assert "has no subjects" not in tools.show_data(state)["show_this"]
