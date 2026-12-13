"""Tests for engine/reading/known_layout_reader.py."""
from timetable_builder.engine.reading.known_layout_reader import read_known_layout

FACULTY_HEAD = ["Sl.No", "Name of the Faculty", "Designation", "Theory\n (hours)", "subject handled",
                "Lab\n (Hours)", "subject handled", "Total\n (Units)"]


def faculty_sheet():
    return [
        ["DEAPRTMENT: ECE"],
        FACULTY_HEAD,
        [1, "Dr. A. Example", "Professor", 4, "26BEELY105/25BELY105(Theory)", 2, "26BEELY105/25BELY105(Lab)", 6],
        [2, "Ms. B. Sample", "Assistant Professor", None, None, 4, "26BEELY105-lab", 4],
    ]


def test_faculty_rows_are_read_with_department_codes_and_hours(make_book):
    data, notes = read_known_layout(make_book("f.xlsx", {"BEC": faculty_sheet()}))
    first, second = data["faculty"]
    assert first == {
        "faculty_id": "T001", "name": "Dr. A. Example", "department": "ECE", "designation": "Professor",
        "theory_hours": 4, "lab_hours": 2, "total_hours": 6,
        "theory_subjects": ["26BEELY105", "25BELY105"], "lab_subjects": ["26BEELY105", "25BELY105"],
        "source": {"file": "f.xlsx", "sheet": "BEC", "row": 3}}
    assert second["faculty_id"] == "T002" and "theory_hours" not in second and "theory_subjects" not in second
    assert second["lab_subjects"] == ["26BEELY105"] and notes == []


def test_hours_written_as_text_or_a_dash_are_cleaned(make_book):
    rows = [["Department: DS"], ["Sl.No", "Name of the Faculty", "Designation", "Theory (hours)", "SUBJECT HANDLED",
                                 "Lab (Hours)", "SUBJECT HANDLED", "Total (Units)"],
            [1, "Dr. A", "Professor", "9hours", "26BEELY104", "-", "26BEELY104 LAB", "9hours"]]
    row = read_known_layout(make_book("f.xlsx", {"DS": rows}))[0]["faculty"][0]
    assert (row["theory_hours"], row["total_hours"]) == (9, 9) and "lab_hours" not in row


def test_several_subject_columns_before_the_lab_column_are_all_theory(make_book):
    rows = [["Department : Civil Engineering", None, None, None, None, None, None, None, "Sem:I"],
            ["Sl.No", "Name of the Faculty", "Designation", "Theory (hours)", "SUBJECT HANDLED(HOURS)", None, None,
             "Lab (hours)", "Total (hours)"],
            [1, "Dr. C", "Assistant Professor", 13, "26BEPHY103(5)", "26BEELY103(4)", "26BEELY106(4)", 0, 13]]
    row = read_known_layout(make_book("f.xlsx", {"civil": rows}))[0]["faculty"][0]
    assert row["department"] == "Civil Engineering"
    assert row["theory_subjects"] == ["26BEPHY103", "26BEELY103", "26BEELY106"]
    assert row["lab_hours"] == 0 and "lab_subjects" not in row


def test_a_subject_column_after_the_lab_column_is_lab(make_book):
    rows = [["DEPARTMENT: Mechanical"],
            ["Sl.No", "Name of the Faculty", "Designation", "Theory (hours)", "SUBJECTS HANDLED(HOURS)", None, None,
             "Lab (hours)", "Physics", "Total (Units)"],
            [1, "Dr. M", "Associate professor", 5, "26BEPHY106(2)", "25BEELY102(3)", None, 10, "26BEPHY106 LAB", 15]]
    row = read_known_layout(make_book("f.xlsx", {"mech": rows}))[0]["faculty"][0]
    assert row["theory_subjects"] == ["26BEPHY106", "25BEELY102"] and row["lab_subjects"] == ["26BEPHY106"]


def test_group_rows_set_the_group_of_the_teachers_below(make_book):
    rows = [["Department : Humanities", None, None, "Sem:I"],
            ["SL NO", "Name of the Faculty", "Designation", "Theory (Units)", "SUBJECTS HANDLED", None, "Lab (Units)", "Total (Units)"],
            ["KANNADA"],
            [1, "Dr. A", "Assistant Professor", 9, "25BEELY109", None, 0, 9],
            ["HINDI"],
            [2, "Mr. B", "Assistant Professor", 7, "25BEELY110", None, 0, 7]]
    faculty = read_known_layout(make_book("f.xlsx", {"humanities": rows}))[0]["faculty"]
    assert [(f["name"], f["group"]) for f in faculty] == [("Dr. A", "KANNADA"), ("Mr. B", "HINDI")]


def test_a_row_without_a_name_is_skipped_and_noted(make_book):
    rows = faculty_sheet() + [["Total", None, None, 20, None, None, None, 40]]
    data, notes = read_known_layout(make_book("f.xlsx", {"BEC": rows}))
    assert len(data["faculty"]) == 2
    assert notes == [{"kind": "skipped_row", "sheet": "BEC", "row": 5, "reason": "no faculty name"}]


def test_faculty_ids_continue_across_sheets_in_file_order(make_book):
    second = [["Department: AIML"], FACULTY_HEAD, [1, "Ms. C. Other", "Lecturer", 9, "25BEELY104", 6, "25BEELY104-LAB", 15]]
    data, _ = read_known_layout(make_book("f.xlsx", {"BEC": faculty_sheet(), "AIML": second}))
    assert [(f["faculty_id"], f["department"]) for f in data["faculty"]] == [("T001", "ECE"), ("T002", "ECE"), ("T003", "AIML")]


def subject_sheet():
    head = ["SUBJECT CODE", "SUBJECT NAME", "TYPE", "CREDITS", "HOURS PER WEEK"]
    return [["FIRST YEAR SUBJECTS"], ["CSE (P-cycle)"], head,
            ["26BEPHY101", "Mathematics -I", "THEORY", 4, 3],
            ["26BEPHY101", "Mathematics lab", "LAB", None, 2],
            [], ["AML(E CYCLE)"], head,
            ["25BEEELY109A/25BEELY109B", "Kannada Samskruthi/Kali kannada", "THEORY", 1, 1]]


def test_subjects_take_programme_and_cycle_from_their_block_title(make_book):
    subjects = read_known_layout(make_book("s.xlsx", {"SUBJECTS": subject_sheet()}))[0]["subjects"]
    assert subjects[0] == {"programme": "CSE", "cycle": "Physics", "subject_code": "26BEPHY101",
                           "name": "Mathematics -I", "type": "theory", "periods_per_week": 3,
                           "source": {"file": "s.xlsx", "sheet": "SUBJECTS", "row": 4}}
    assert (subjects[2]["programme"], subjects[2]["cycle"]) == ("AIML", "Electronics")  # the timetables write AIML


def test_a_lab_keeps_the_theory_code_and_credits_are_never_kept(make_book):
    lab = read_known_layout(make_book("s.xlsx", {"SUBJECTS": subject_sheet()}))[0]["subjects"][1]
    assert (lab["type"], lab["subject_code"], lab["periods_per_week"]) == ("lab", "26BEPHY101", 2)
    assert "credits" not in lab


def test_a_joined_subject_code_is_kept_as_given_for_the_verifier_to_flag(make_book):
    last = read_known_layout(make_book("s.xlsx", {"SUBJECTS": subject_sheet()}))[0]["subjects"][2]
    assert last["subject_code"] == "25BEEELY109A/25BEELY109B"


def test_defaults_fill_blanks_only(make_book):
    path = make_book("s.xlsx", {"SUBJECTS": subject_sheet()})
    subjects = read_known_layout(path, defaults={"subjects": {"semester": 1, "type": "activity"}})[0]["subjects"]
    assert {s["semester"] for s in subjects} == {1} and subjects[0]["type"] == "theory"


def classroom_sheet():
    return [["FIRST YEAR CSE -CLASSROOMS AND LABS"],
            ["DEPARTMENT", "YEAR", "CLASS ROOMS", "STRENGTH"],
            ["CSE", "1ST", "A901,A903", 60],
            [None, None, "A1001, A1003"],
            ["DAS", None, "B803", 50],
            [],
            ["LAB ROOMS ALLOTMENT"],
            ["PSCL LAB"]]


def test_each_room_in_a_list_becomes_a_row_and_department_and_strength_carry_down(make_book):
    rooms = read_known_layout(make_book("r.xlsx", {"ROOMS": classroom_sheet()}))[0]["rooms"]
    assert [(r["room"], r["department"], r["seats"], r["type"]) for r in rooms] == [
        ("A901", "CSE", 60, "class"), ("A903", "CSE", 60, "class"),
        ("A1001", "CSE", 60, "class"), ("A1003", "CSE", 60, "class"), ("B803", "DAS", 50, "class")]
    assert rooms[2]["source"] == {"file": "r.xlsx", "sheet": "ROOMS", "row": 4}


def test_a_lab_section_with_no_labs_below_it_is_noted_not_read(make_book):
    notes = read_known_layout(make_book("r.xlsx", {"ROOMS": classroom_sheet()}))[1]
    # the section is noted as not read, and its one title with no grid is noted too
    assert [(n["kind"], n["row"]) for n in notes] == [("not_read", 7), ("skipped_row", 8)]


SLOTS = ["DAY/TIME", "8:30-9:30", "10:45-12:45", "1:45-3:35"]


def lab_sheet():
    return classroom_sheet()[:6] + [
        ["LAB ROOMS ALLOTMENT"],
        ["P-CYCLE LABS"],
        ["PSCL LAB"], SLOTS,
        ["MON", "A922/A905,A1208/A1220", "A1121,A922/A905", "A1121"],
        ["TUE", "A922/A905", "A510/A508", "A1121"],
        ["CAEGL -LAB"], SLOTS,
        ["MON", "A1207,A1221", "A1207", "A1107"],
        ["E-CYCLE LABS-CSE(4 SECTIONS)"],
        ["BECL-LAB"], SLOTS,
        ["MON", "B508/A1205", "B508/A1205", "B508/A1205"],
        [None, "B1001", "B1001", "B1002"],  # a row with no day label still belongs to the lab
    ]


def test_each_lab_title_becomes_a_lab_with_every_room_in_its_grid(make_book):
    data, notes = read_known_layout(make_book("r.xlsx", {"ROOMS": lab_sheet()}))
    labs = data["labs"]
    assert [(l["lab_name"], l["short_name"]) for l in labs] == [("PSCL LAB", "PSCL"), ("CAEGL LAB", "CAEGL"), ("BECL LAB", "BECL")]
    assert labs[0]["rooms"] == ["A922", "A905", "A1208", "A1220", "A1121", "A510", "A508"]
    assert labs[1]["rooms"] == ["A1207", "A1221", "A1107"]
    assert labs[2]["rooms"] == ["B508", "A1205", "B1001", "B1002"]
    assert labs[0]["source"] == {"file": "r.xlsx", "sheet": "ROOMS", "row": 9}
    assert notes == []


def test_the_heading_gives_the_cycle_and_programme_to_the_labs_below_it(make_book):
    pscl, caegl, becl = read_known_layout(make_book("r.xlsx", {"ROOMS": lab_sheet()}))[0]["labs"]
    assert (pscl["cycle"], "programme" in pscl) == ("Physics", False) and caegl["cycle"] == "Physics"
    assert (becl["cycle"], becl["programme"]) == ("Electronics", "CSE")


def test_the_classroom_rows_are_still_read_and_the_lab_note_goes_away(make_book):
    data, notes = read_known_layout(make_book("r.xlsx", {"ROOMS": lab_sheet()}))
    assert [r["room"] for r in data["rooms"] if r["type"] == "class"] == ["A901", "A903", "A1001", "A1003", "B803"]
    assert not [n for n in notes if n["kind"] == "not_read"]


def test_a_room_only_the_lab_grid_names_becomes_a_lab_room_without_department_or_seats(make_book):
    rooms = read_known_layout(make_book("r.xlsx", {"ROOMS": lab_sheet()}))[0]["rooms"]
    lab_rooms = [r for r in rooms if r["type"] == "lab"]
    assert [r["room"] for r in lab_rooms][:3] == ["A922", "A905", "A1208"] and len(lab_rooms) == 14
    assert lab_rooms[0] == {"room": "A922", "type": "lab", "source": {"file": "r.xlsx", "sheet": "ROOMS", "row": 9}}
    assert len({r["room"] for r in rooms}) == len(rooms)  # each room once, even when several labs use it


def test_a_lab_room_that_is_also_a_class_room_is_not_added_twice(make_book):
    rows = classroom_sheet()[:6] + [["LAB ROOMS ALLOTMENT"], ["PSCL LAB"], SLOTS, ["MON", "A901,A7000"]]
    rooms = read_known_layout(make_book("r.xlsx", {"ROOMS": rows}))[0]["rooms"]
    assert [(r["room"], r["type"]) for r in rooms if r["room"] in ("A901", "A7000")] == [("A901", "class"), ("A7000", "lab")]


CIVIL_HEAD = ["Sl.No", "Name of the Faculty", "Designation", "Theory (hours)", "SUBJECT HANDLED(HOURS)", None, None,
              "Lab (hours)", "Total (hours)"]


def test_the_hours_in_brackets_after_each_subject_are_kept_as_a_list(make_book):
    rows = [["Department : Civil Engineering"], CIVIL_HEAD,
            [1, "Dr. C", "Assistant Professor", 13, "26BEPHY103/26BEELY102(3)", "26BEELY103(6)", "26BEELY106(4)", 0, 13],
            [2, "Dr. D", "Assistant Professor", 11, "26BEPHY103(6)", None, "26BEELY106(5)", 0, 11]]
    first, second = read_known_layout(make_book("c.xlsx", {"civil": rows}))[0]["faculty"]
    assert first["theory_subject_hours"] == [3, 6, 4] and second["theory_subject_hours"] == [6, 5]
    assert first["theory_subjects"] == ["26BEPHY103", "26BEELY102", "26BEELY103", "26BEELY106"]


def test_no_hours_are_kept_unless_every_subject_cell_has_one(make_book):
    rows = [["Department : Civil Engineering"], CIVIL_HEAD,
            [1, "Dr. C", "Assistant Professor", 13, "26BEPHY103(3)", "26BEELY103", "26BEELY106(4)", 0, 13],
            [2, "Dr. D", "Assistant Professor", 4, "26BEPHY103(Theory)", None, None, 0, 4]]
    first, second = read_known_layout(make_book("c.xlsx", {"civil": rows}))[0]["faculty"]
    assert "theory_subject_hours" not in first and "theory_subject_hours" not in second


def test_a_lab_with_no_rooms_and_a_token_that_is_not_a_room_are_noted(make_book):
    rows = classroom_sheet()[:6] + [["LAB ROOMS ALLOTMENT"], ["P-CYCLE LABS"], ["EMPTY LAB"], SLOTS, ["MON"],
                                    ["PHYL LAB"], SLOTS, ["MON", "A1008, TBD"]]
    data, notes = read_known_layout(make_book("r.xlsx", {"ROOMS": rows}))
    assert [l["lab_name"] for l in data["labs"]] == ["PHYL LAB"] and data["labs"][0]["rooms"] == ["A1008"]
    assert sorted((n["kind"], n["row"]) for n in notes) == [("skipped_row", 9), ("skipped_row", 14)]


def test_defaults_can_fill_the_batch_limit_of_labs(make_book):
    labs = read_known_layout(make_book("r.xlsx", {"ROOMS": lab_sheet()}), defaults={"labs": {"batch_limit": 30}})[0]["labs"]
    assert {l["batch_limit"] for l in labs} == {30}


def test_a_sheet_in_no_known_layout_is_noted(make_book):
    path = make_book("x.xlsx", {"Notes": [["Meeting at 3"]], "BEC": faculty_sheet()})
    data, notes = read_known_layout(path)
    assert list(data) == ["faculty"]
    assert notes == [{"kind": "not_read", "sheet": "Notes", "row": None, "reason": "not a layout we know"}]
