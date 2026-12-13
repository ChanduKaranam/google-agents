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
    subjects = [c.value for row in ws.iter_rows(min_row=mon.row, max_row=mon.row + 1) for c in row if isinstance(c.value, str) and c.value.split(" ")[0] in {"MAT", "PHY", "ENG", "LIB", "PHYL"}]
    assert sorted(x.split(" ")[0] for x in subjects) == sorted(c["subjectId"].split(" ")[0] for c in tt["1CSE01"]["classes"] if c["day"] == "Mon")
    total = sum(1 for row in ws.iter_rows(max_row=find(ws, "Course Allocation").row) for c in row if isinstance(c.value, str) and c.value.split(" ")[0] in {"MAT", "PHY", "ENG", "LIB", "PHYL"})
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
    assert "MAT" in flat and ("Dr. C. Three" in flat or "Dr. D. Four" in flat)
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
    shown = [c.value.split(" ")[0] for c in ws[row] if isinstance(c.value, str) and c.value.split(" ")[0] in {"MAT", "PHY", "ENG", "LIB", "PHYL"}]
    assert sorted(shown) == sorted(c["subjectId"].split(" ")[0] for c in classes)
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
