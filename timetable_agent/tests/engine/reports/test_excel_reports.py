"""The Excel timetables (reports/excel_reports.py): class, master and faculty sheets."""
import openpyxl

from timetable_builder.engine.reports.excel_reports import class_sheet, faculty_sheet, master_sheet, write_reports

from support.data import built

SETTINGS = {"school": "School of Engineering and Technology", "department": "Department of CSE", "academic_year": "2026-27",
            "advisor": "Dr. Advisor", "starts": "07.09.2026", "ends": "05.01.2027"}


def sheet(fn, *args, **kw):
    ws = openpyxl.Workbook().active
    fn(ws, *args, **kw)
    return ws


def values(ws):
    return {c.coordinate: c.value for row in ws.iter_rows() for c in row if c.value is not None}


def find(ws, text):
    return next(c for row in ws.iter_rows() for c in row if c.value == text)


def test_class_sheet_has_the_header_with_the_settings_and_the_section():
    d, tt = built()
    v = list(values(sheet(class_sheet, d, tt, "1CSE01", SETTINGS)).values())
    for text in ["School of Engineering and Technology", "Department of CSE", "Section : 1CSE01", "Semester : I", "2026-27", "Dr. Advisor", "07.09.2026"]:
        assert any(text in str(x) for x in v), text


def test_class_sheet_header_is_blank_without_settings_and_still_builds():
    d, tt = built()
    ws = sheet(class_sheet, d, tt, "1CSE01")
    assert find(ws, "Day/Time") and any("Section : 1CSE01" in str(c.value) for row in ws.iter_rows() for c in row)


def test_time_row_has_every_period_and_the_breaks_in_their_place():
    d, tt = built()
    ws = sheet(class_sheet, d, tt, "1CSE01", SETTINGS)
    time_row = find(ws, "Day/Time").row
    cells = [c.value for c in ws[time_row] if c.value]
    assert cells == ["Day/Time", "8.30 - 9.30", "9.30 - 10.30", "10.30 - 10.45", "10.45 - 11.45", "11.45 - 12.45", "12.45 - 1.45", "1.45 - 2.45", "2.45 - 3.45"]


def test_second_year_starts_at_nine():
    d, tt = built()
    d["time_grid"] = [dict(r, year=1, start=s, end=e) for r, (s, e) in zip(d["time_grid"], [("09:00", "10:00"), ("10:00", "11:00"), ("11:15", "12:15"), ("12:15", "13:15"), ("14:15", "15:10"), ("15:10", "16:05")])]
    ws = sheet(class_sheet, d, tt, "1CSE01", SETTINGS)
    assert [c.value for c in ws[find(ws, "Day/Time").row] if c.value][1] == "9.00 - 10.00"


def test_each_day_has_a_room_row_over_a_subject_row_and_the_classes_are_there():
    d, tt = built()
    ws = sheet(class_sheet, d, tt, "1CSE01", SETTINGS)
    mon = find(ws, "MON")
    assert ws.cell(mon.row, 1).value == "MON" and ws.cell(mon.row + 1, 1).value is None
    subjects = [c.value for row in ws.iter_rows(min_row=mon.row, max_row=mon.row + 1) for c in row if isinstance(c.value, str) and c.value.split("\n")[0].split(" ")[0] in {"MAT", "PHY", "ENG", "LIB", "PHYL"}]
    assert sorted(x.split("\n")[0].split(" ")[0] for x in subjects) == sorted(c["subjectId"].split("\n")[0].split(" ")[0] for c in tt["1CSE01"]["classes"] if c["day"] == "Mon")
    total = sum(1 for row in ws.iter_rows(max_row=find(ws, "Course Allocation").row) for c in row if isinstance(c.value, str) and c.value.split("\n")[0].split(" ")[0] in {"MAT", "PHY", "ENG", "LIB", "PHYL"})
    assert total == len(tt["1CSE01"]["classes"])


def test_a_two_period_class_is_one_merged_cell():
    d, tt = built()
    ws = sheet(class_sheet, d, tt, "1CSE01", SETTINGS)
    lab = next(c for c in tt["1CSE01"]["classes"] if c["subjectId"] == "PHYL lab")
    cell = next(c for row in ws.iter_rows() for c in row if c.value == "PHYL" or (isinstance(c.value, str) and c.value.startswith("PHYL")))
    assert any(cell.coordinate in r and r.max_col - r.min_col == 1 for r in ws.merged_cells.ranges) and lab


def test_the_course_allocation_lists_each_subject_with_its_teacher():
    d, tt = built()
    ws = sheet(class_sheet, d, tt, "1CSE01", SETTINGS)
    head = find(ws, "Course Allocation")
    rows = [[c.value for c in ws[r] if c.value is not None] for r in range(head.row + 2, head.row + 2 + 6)]
    flat = [x for r in rows for x in r]
    assert "MAT" in flat and ("Dr. C. Three (T003)" in flat or "Dr. D. Four (T004)" in flat)  # the faculty code beside the name
    assert find(ws, "Sl. No.")


def test_activities_get_a_footnote_and_the_signatures_are_at_the_bottom():
    d, tt = built()
    ws = sheet(class_sheet, d, tt, "1CSE01", SETTINGS)
    v = [str(c.value) for row in ws.iter_rows() for c in row if c.value]
    assert any(x.startswith("LIB -") for x in v)
    assert v[-3:] == ["Time Table Coordinator", "Director", "Dean, SoET"]


def test_master_sheet_has_a_block_per_day_and_a_row_per_section():
    d, tt = built()
    ws = sheet(master_sheet, d, tt, "CSE", 1, SETTINGS)
    assert find(ws, "Master Time Table") and any("Program : CSE" in str(c.value) for row in ws.iter_rows() for c in row)
    sections = [c.row for row in ws.iter_rows(min_col=2, max_col=2) for c in row if c.value in ("1CSE01", "1CSE02")]
    assert len(sections) == 10
    days = [c.value for row in ws.iter_rows(min_col=1, max_col=1) for c in row if c.value in ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY")]
    assert days == ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY"]


def test_master_cells_match_the_timetable():
    d, tt = built()
    ws = sheet(master_sheet, d, tt, "CSE", 1, SETTINGS)
    row = find(ws, "MONDAY").row  # the first section's row of the Monday block
    classes = [c for c in tt["1CSE01"]["classes"] if c["day"] == "Mon"]
    shown = [c.value.split("\n")[0].split(" ")[0] for c in ws[row] if isinstance(c.value, str) and c.value.split("\n")[0].split(" ")[0] in {"MAT", "PHY", "ENG", "LIB", "PHYL"}]
    assert sorted(shown) == sorted(c["subjectId"].split("\n")[0].split(" ")[0] for c in classes)
    assert ws.cell(row, 2).value == "1CSE01" and ws.cell(row + 1, 2).value == "1CSE02"


def test_faculty_sheet_places_each_class_in_the_teachers_week():
    d, tt = built()
    ws = sheet(faculty_sheet, d, tt, "T005", SETTINGS)
    v = [str(c.value) for row in ws.iter_rows() for c in row if c.value]
    assert any("Dr. E. Five" in x for x in v)
    eng = [c for s in tt.values() for c in s["classes"] if c["subjectId"] == "ENG"]
    shown = [x for x in v if x.startswith("ENG")]
    assert len(shown) == len(eng) and all("1CSE0" in x for x in shown)


def test_faculty_workload_counts_theory_and_practical_hours():
    d, tt = built()
    ws = sheet(faculty_sheet, d, tt, "T006", SETTINGS)
    v = [str(c.value) for row in ws.iter_rows() for c in row if c.value]
    assert any(x.startswith("Theory : 0") for x in v)
    prac = next(x for x in v if x.startswith("Practical :"))
    assert int(prac.split(":")[1]) > 0
    total = next(x for x in v if x.startswith("Total Workload"))
    assert int(total.split("=")[1]) == int(prac.split(":")[1])


def test_a_teacher_that_is_not_there_is_an_error():
    d, tt = built()
    try:
        sheet(faculty_sheet, d, tt, "nope", SETTINGS)
    except KeyError:
        return
    raise AssertionError


def test_write_reports_writes_one_sheet_per_item(tmp_path):
    d, tt = built()
    out = write_reports(str(tmp_path / "r.xlsx"), d, tt, "class", ["1CSE01", "1CSE02"], SETTINGS)
    assert openpyxl.load_workbook(out).sheetnames == ["1CSE01", "1CSE02"]
    out = write_reports(str(tmp_path / "m.xlsx"), d, tt, "master", ["CSE"], SETTINGS)
    assert openpyxl.load_workbook(out).sheetnames == ["CSE"]
    out = write_reports(str(tmp_path / "f.xlsx"), d, tt, "faculty", ["T005", "T001"], SETTINGS)
    assert openpyxl.load_workbook(out).sheetnames == ["T005", "T001"]


def test_all_means_every_section_programme_or_teacher_with_classes(tmp_path):
    d, tt = built()
    assert openpyxl.load_workbook(write_reports(str(tmp_path / "a.xlsx"), d, tt, "class", None, SETTINGS)).sheetnames == ["1CSE01", "1CSE02"]
    names = openpyxl.load_workbook(write_reports(str(tmp_path / "b.xlsx"), d, tt, "faculty", None, SETTINGS)).sheetnames
    assert "T001" in names and len(names) == 7


def test_a_bad_kind_or_name_is_an_error(tmp_path):
    d, tt = built()
    for kind, names in [("nope", None), ("class", ["zzz"])]:
        try:
            write_reports(str(tmp_path / "x.xlsx"), d, tt, kind, names, SETTINGS)
        except (KeyError, ValueError):
            continue
        raise AssertionError(kind)


def test_the_input_is_never_changed():
    import copy
    d, tt = built()
    before = (copy.deepcopy(d), copy.deepcopy(tt))
    sheet(class_sheet, d, tt, "1CSE01", SETTINGS); sheet(master_sheet, d, tt, "CSE", 1, SETTINGS); sheet(faculty_sheet, d, tt, "T001", SETTINGS)
    assert (d, tt) == before


def test_the_master_room_column_shows_the_class_room_before_a_lab_room_in_the_same_part_of_the_day():
    d, tt = built()
    tue = next(c for c in tt["1CSE01"]["classes"] if c["subjectId"] == "ENG")
    tue.update(periods=[2], start="09:30", end="10:30")
    tt["1CSE01"]["classes"].append({"day": tue["day"], "periods": [1], "start": "08:30", "end": "09:30", "subjectId": "PHYL", "rooms": [{"batch": "B1", "roomId": "L9"}]})
    ws = sheet(master_sheet, d, tt, "CSE", 1, SETTINGS)
    assert ws.cell(find(ws, "TUESDAY").row, 3).value == "A101"


def test_the_master_room_column_shows_the_lab_rooms_when_a_lab_is_all_there_is():
    d, tt = built()
    lab = next(c for c in tt["1CSE01"]["classes"] if c["type"] == "lab")
    lab.update(day="Mon", periods=[1, 2], start="08:30", end="10:30", rooms=[{"batch": "B1", "roomId": "L1"}, {"batch": "B2", "roomId": "L2"}])
    tt["1CSE01"]["classes"] = [c for c in tt["1CSE01"]["classes"] if c["day"] != "Mon" or c is lab]
    ws = sheet(master_sheet, d, tt, "CSE", 1, SETTINGS)
    assert ws.cell(find(ws, "MONDAY").row, 3).value == "L1 B1 / L2 B2"


def test_a_break_column_is_named_short_or_lunch_by_its_length():
    d, tt = built()
    ws = sheet(class_sheet, d, tt, "1CSE01", SETTINGS)
    names = [c.value for c in ws[find(ws, "MON").row] if c.value in ("SHORT BREAK", "LUNCH BREAK")]
    assert names == ["SHORT BREAK", "LUNCH BREAK"]


def test_the_master_lists_sections_in_order_whatever_the_order_of_the_data():
    d, tt = built()
    d["sections"].reverse()
    ws = sheet(master_sheet, d, tt, "CSE", 1, SETTINGS)
    row = find(ws, "MONDAY").row
    assert (ws.cell(row, 2).value, ws.cell(row + 1, 2).value) == ("1CSE01", "1CSE02")


def test_a_section_can_start_lower_down_and_says_where_the_next_one_may_start():
    d, tt = built(2)
    one, two = openpyxl.Workbook().active, openpyxl.Workbook().active
    end = class_sheet(one, d, tt, "1CSE01", SETTINGS)
    class_sheet(two, d, tt, "1CSE01", SETTINGS, top=end)
    assert end > one.max_row  # blank rows under the signatures
    lower = {(c.row - end + 1, c.column): c.value for row in two.iter_rows(min_row=end) for c in row if c.value is not None}
    assert lower == {(c.row, c.column): c.value for row in one.iter_rows() for c in row if c.value is not None}
    assert [str(r) for r in sorted(m.min_row - end + 1 for m in two.merged_cells.ranges if m.min_row >= end)] == \
        [str(r) for r in sorted(m.min_row for m in one.merged_cells.ranges)]


def test_each_tab_stacks_its_sections_and_nothing_to_write_is_an_error(tmp_path):
    import pytest
    from timetable_builder.engine.reports.excel_reports import write_branches
    d, tt = built(2)
    path = write_branches(str(tmp_path / "x.xlsx"), {"CSE": [(d, tt, "1CSE01", SETTINGS), (d, tt, "1CSE02", SETTINGS)], "ECE": [(d, tt, "1CSE01", SETTINGS)]})
    book = openpyxl.load_workbook(path)
    assert book.sheetnames == ["CSE", "ECE"]
    cse = values(book["CSE"])
    marks = sorted((int(k[1:]) if k[1:].isdigit() else int(k[2:]), v) for k, v in cse.items() if isinstance(v, str) and v.startswith("Section : "))
    assert [v for _, v in marks] == ["Section : 1CSE01", "Section : 1CSE02"] and marks[1][0] > marks[0][0] + 20
    assert sum(1 for v in values(book["ECE"]).values() if v == "Day/Time") == 1
    with pytest.raises(ValueError):
        write_branches(str(tmp_path / "none.xlsx"), {"CSE": []})


def made(change=lambda d: None, sections=1):
    """built(), after `change` has changed the data (before the weeks are placed)."""
    from support.data import SCOPE, full_data
    from timetable_builder.engine.scheduling.room_model import home_rooms
    from timetable_builder.engine.scheduling.subject_placer import place_subjects
    from timetable_builder.engine.scheduling.teacher_placer import assign_teachers
    d = full_data(sections)
    change(d)
    week = assign_teachers(d, SCOPE, d["sections"], place_subjects(d, SCOPE, d["sections"])["timetable"])["timetable"]
    homes, _ = home_rooms(d, list(week))
    return d, {s: {**w, "classes": [{**c, "rooms": [] if c["type"] == "lab" else [{"roomId": homes[s]}]} for c in w["classes"]]} for s, w in week.items()}


def table(ws):
    """The Course Allocation rows as [(Sl. No., Course Code, Course Name, Short Code, Faculty)], and the notes under them."""
    head = find(ws, "Course Allocation").row
    rows, notes = [], []
    for r in range(head + 2, ws.max_row + 1):
        first = ws.cell(r, 1).value
        if isinstance(first, int):
            rows.append(tuple(ws.cell(r, c).value for c in (1, 2, 3, 6, 7)))
        elif ws.cell(r, 2).value and "Coordinator" not in str(ws.cell(r, 2).value):
            notes.append(ws.cell(r, 2).value)
    return rows, notes


def database_style(d):
    for s in d["subjects"]:
        if s["subject_code"] == "MA1":
            s.update(short_name=None, name="Mathematics I", subject_code="MAT", course_code="25BEPHY101", source={"file": "database"})
    for f in d["faculty"]:
        f["theory_subjects"] = ["MAT" if x == "MA1" else x for x in f["theory_subjects"]]


def test_course_code_is_the_real_course_code_and_short_code_is_the_short_one():
    d, tt = made(database_style)
    rows, _ = table(sheet(class_sheet, d, tt, "1CSE01", SETTINGS))
    maths = next(r for r in rows if r[2] == "Mathematics I")
    assert maths[1] == "25BEPHY101" and maths[3] == "MAT"  # not the short code under Course Code, and not the name under Short Code
    typed = next(r for r in rows if r[3] == "PHY")
    assert typed[1] == "PH1"  # a typed subject: its subject code is the course code


def test_a_subject_read_from_the_database_without_a_course_code_leaves_it_blank():
    def blank(d):
        database_style(d)
        next(s for s in d["subjects"] if s["subject_code"] == "MAT")["course_code"] = ""
    d, tt = made(blank)
    maths = next(r for r in table(sheet(class_sheet, d, tt, "1CSE01", SETTINGS))[0] if r[2] == "Mathematics I")
    assert maths[1] in (None, "") and maths[3] == "MAT"


def test_an_activity_nobody_takes_is_one_note_and_not_also_a_row():
    d, tt = made()
    rows, notes = table(sheet(class_sheet, d, tt, "1CSE01", SETTINGS))
    assert "LIB" not in [r[3] for r in rows] and notes == ["LIB - LIBRARY HOURS"]  # the name the university's sheets give it, none being stored

    def named(d):
        next(s for s in d["subjects"] if s["short_name"] == "LIB")["name"] = "Library period"
    d, tt = made(named)
    assert table(sheet(class_sheet, d, tt, "1CSE01", SETTINGS))[1] == ["LIB - Library period"]


def test_an_activity_with_a_teacher_is_a_row_with_its_teacher_and_no_note():
    def teach(d):
        d["faculty"][4]["theory_subjects"] = ["EN1", "LB1"]
    d, tt = made(teach)
    rows, notes = table(sheet(class_sheet, d, tt, "1CSE01", SETTINGS))
    lib = next(r for r in rows if r[3] == "LIB")
    assert lib[4] == "Dr. E. Five (T005)" and notes == []


def test_the_signature_labels_have_room_and_do_not_overlap():
    d, tt = made()
    ws = sheet(class_sheet, d, tt, "1CSE01", SETTINGS)
    boxes = {ws.cell(m.min_row, m.min_col).value: (m.min_col, m.max_col) for m in ws.merged_cells.ranges
             if ws.cell(m.min_row, m.min_col).value in ("Time Table Coordinator", "Director", "Dean, SoET")}
    assert set(boxes) == {"Time Table Coordinator", "Director", "Dean, SoET"} and all(b - a >= 1 for a, b in boxes.values())
    spans = sorted(boxes.values())
    assert all(spans[i][1] < spans[i + 1][0] for i in range(2))


def test_sections_have_a_gap_between_them_and_each_starts_a_new_printed_page():
    d, tt = made(sections=2)
    ws = openpyxl.Workbook().active
    end = class_sheet(ws, d, tt, "1CSE01", SETTINGS)
    signed = find(ws, "Dean, SoET").row
    assert end - signed >= 5  # at least four empty rows before the next section's heading
    assert any(signed <= b.id < end for b in ws.row_breaks.brk)
    class_sheet(ws, d, tt, "1CSE02", SETTINGS, top=end)
    assert ws.cell(end, 1).value == SETTINGS["school"]


def test_the_signature_boxes_never_overlap_even_on_a_narrow_sheet():
    from timetable_builder.engine.reports.excel_reports import _signatures
    for last in (4, 5, 6, 8, 11):
        ws = openpyxl.Workbook().active
        _signatures(ws, 3, last)
        spans = sorted((m.min_col, m.max_col) for m in ws.merged_cells.ranges)
        assert len(spans) == 3 and all(spans[i][1] < spans[i + 1][0] for i in range(2)), (last, spans)


def test_how_many_lines_a_text_takes_in_a_cell():
    from timetable_builder.engine.reports.excel_reports import _lines
    assert _lines("Maths", 18) == 1 and _lines("", 18) == 1 and _lines(None, 18) == 1
    assert _lines("Basics of Electronics Engineering", 18) == 3  # 14 characters a line
    assert _lines("a" * 20, 18) == 2 and _lines("Basics of " + "a" * 20, 18) == 3  # a word longer than the cell is cut over lines
    assert _lines("one\ntwo", 18) == 2


def test_columns_are_wide_enough_and_the_table_gives_names_and_teachers_the_room_they_need():
    long_name = "Computer Aided Engineering Graphics and Visualisation Laboratory"
    teachers = ["Dr. A. One", "Dr. B. Two", "Dr. C. Three", "Dr. D. Four"]

    def change(d):
        next(s for s in d["subjects"] if s["short_name"] == "MAT")["name"] = long_name
        d["faculty"][2]["name"], d["faculty"][3]["name"] = "Dr. Sample Teacher Longsurname", "Mrs. Another Sample Longsurname"
    d, tt = made(change)
    ws = sheet(class_sheet, d, tt, "1CSE01", SETTINGS)
    assert ws.column_dimensions["B"].width >= 16 and ws.column_dimensions["A"].width >= 9 and ws.column_dimensions["F"].width >= 8  # a period column and a break column
    row = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 3).value == long_name)
    merged = {(m.min_col, m.max_col) for m in ws.merged_cells.ranges if m.min_row == row}
    assert (3, 5) in merged and any(a == 7 and b >= 8 for a, b in merged)  # the name over three columns, the teachers over the rest of the row
    head = {(m.min_col, m.max_col) for m in ws.merged_cells.ranges if m.min_row == find(ws, "Course Faculty").row}
    assert (3, 5) in head and any(a == 7 and b >= 8 for a, b in head)  # the headings match the columns under them
    assert ws.row_dimensions[row].height >= 2 * 15 and ws.row_dimensions[row].height > (ws.row_dimensions[row + 1].height or 0) - 1
    assert ws.cell(row, 7).value and "Dr." in ws.cell(row, 7).value


def test_a_class_with_a_long_name_makes_its_row_tall_enough_to_show_it_whole():
    def change(d):
        next(s for s in d["subjects"] if s["short_name"] == "MAT")["short_name"] = "Computer Aided Engineering Graphics"
    d, tt = made(change)
    ws = sheet(class_sheet, d, tt, "1CSE01", SETTINGS)
    rows = [c.row for row in ws.iter_rows() for c in row if c.value == "Computer Aided Engineering Graphics"]
    assert rows and all(ws.row_dimensions[r].height >= 3 * 15 for r in rows)  # three lines in a one-period cell


def test_each_class_in_the_timetable_shows_its_teachers_code_under_the_subject():
    d, tt = made()
    ws = sheet(class_sheet, d, tt, "1CSE01", SETTINGS)
    codes = {f["faculty_id"] for f in d["faculty"]}
    cells = [str(c.value) for row in ws.iter_rows(max_row=find(ws, "Course Allocation").row) for c in row if isinstance(c.value, str) and "\n" in c.value]
    assert cells and all(c.split("\n")[-1].split(", ")[0] in codes for c in cells)
    maths = next(c for c in cells if c.startswith("MAT"))
    assert maths.split("\n")[1] in ("T003", "T004")  # who teaches it
    assert next(c for c in cells if c.startswith("PHYL")).split("\n")[1] in ("T006", "T007")
    tt["1CSE01"]["teaching"] = [t for t in tt["1CSE01"]["teaching"] if t["subjectId"] != "PHYL lab"] + [
        {"subjectId": "PHYL lab", "batch": "B1", "facultyId": "T006"}, {"subjectId": "PHYL lab", "batch": "B2", "facultyId": "T007"}]
    ws = sheet(class_sheet, d, tt, "1CSE01", SETTINGS)
    lab = next(str(c.value) for row in ws.iter_rows() for c in row if str(c.value).startswith("PHYL"))
    assert lab.split("\n")[1] == "T006, T007"  # a lab of two batches: both teachers
    assert not any("\n" in c for c in (str(x.value) for row in ws.iter_rows(max_row=find(ws, "Course Allocation").row) for x in row if x.value) if c.startswith("LIB"))  # nobody takes it: no code


def test_the_faculty_list_has_each_teachers_code_beside_the_name():
    d, tt = made()
    rows, _ = table(sheet(class_sheet, d, tt, "1CSE01", SETTINGS))
    assert all("(" in r[4] and r[4].endswith(")") for r in rows if r[4])
    tt["1CSE01"]["teaching"] = [t for t in tt["1CSE01"]["teaching"] if t["subjectId"] != "PHYL lab"] + [
        {"subjectId": "PHYL lab", "batch": "B1", "facultyId": "T006"}, {"subjectId": "PHYL lab", "batch": "B2", "facultyId": "T007"}]
    lab = next(r for r in table(sheet(class_sheet, d, tt, "1CSE01", SETTINGS))[0] if r[3] == "PHYL")
    assert lab[4] == "Dr. F. Six (T006), Dr. G. Seven (T007)"
