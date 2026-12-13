"""Timetable reports as Excel sheets in the university's layouts (TB-12).

  class_sheet(ws, data, timetable, section, settings=None)     one section: days down, periods across, a room row over a subject row
  master_sheet(ws, data, timetable, programme, year, settings)  a block per day, a row per section
  faculty_sheet(ws, data, timetable, faculty_id, settings)      one teacher's week and workload
  write_reports(path, data, timetable, kind, names, settings)   one sheet per name; names=None means all

`settings` holds the header details we do not have (school, department, academic_year, advisor, starts, ends); a missing one is left blank.
Period times come from the time grid, so a 9:00 start (2nd year) and an 8:30 start (1st year) both work. Nothing in the input is changed.
"""
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from timetable_builder.engine.reports.grid_view import COLOURS, section_grid
from timetable_builder.engine.scheduling.checker import types_and_limits
from timetable_builder.engine.scheduling.subject_placer import label

DAY_NAMES = {"Mon": "MON", "Tue": "TUE", "Wed": "WED", "Thu": "THUR", "Fri": "FRI", "Sat": "SAT", "Sun": "SUN"}
LONG_DAYS = {"Mon": "MONDAY", "Tue": "TUESDAY", "Wed": "WEDNESDAY", "Thu": "THURSDAY", "Fri": "FRIDAY", "Sat": "SATURDAY", "Sun": "SUNDAY"}
ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII"}
THIN = Side(style="thin")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
CENTRE = Alignment(horizontal="center", vertical="center", wrap_text=True)
BOLD = Font(bold=True)


def _clock(text):
    """'13:45' -> '1.45'; hours after noon are 12-hour as in the university's sheets."""
    h, m = (int(x) for x in text.split(":"))
    return f"{h - 12 if h > 12 else h}.{m:02d}"


def _label(start, end):
    return f"{_clock(start)} - {_clock(end)}"


def _minutes(text):
    h, m = text.split(":")
    return int(h) * 60 + int(m)


def _columns(periods):
    """The sheet's time columns in order: [{'kind': 'period', 'number', 'label'} or {'kind': 'break', 'label', 'name'}]."""
    out, last = [], None
    for p in periods:
        if last and p["start"] != last["end"]:
            long = _minutes(p["start"]) - _minutes(last["end"]) > 20
            out.append({"kind": "break", "label": _label(last["end"], p["start"]), "name": "LUNCH BREAK" if long else "SHORT BREAK"})
        out.append({"kind": "period", "number": p["number"], "label": _label(p["start"], p["end"])})
        last = p
    return out


def _row(data, section):
    row = next((s for s in data["sections"] if s["section"] == section), None)
    if row is None:
        raise KeyError(section)
    return row


def _name(data, faculty_id):
    return next((f.get("name", faculty_id) for f in data.get("faculty", []) if f["faculty_id"] == faculty_id), faculty_id)


def _put(ws, row, col, value, bold=False, merge_to=None, border=True, fill=None):
    cell = ws.cell(row, col, value)
    cell.alignment = CENTRE
    if bold:
        cell.font = BOLD
    if fill:
        cell.fill = PatternFill("solid", fgColor=fill.lstrip("#"))
    if merge_to and merge_to > col:
        ws.merge_cells(start_row=row, start_column=col, end_row=row, end_column=merge_to)
    if border:
        for c in range(col, (merge_to or col) + 1):
            ws.cell(row, c).border = BOX
    return cell


def _room_text(item):
    rooms = item.get("rooms", [])
    return " / ".join(f"{r['roomId']} {r['batch']}".strip() if r.get("batch") else r["roomId"] for r in rooms)


def _subject_text(item):
    batches = sorted({r["batch"] for r in item.get("rooms", []) if r.get("batch")})
    return item["subjectId"] + (f" ({'/'.join(batches)})" if batches else "")


def _signatures(ws, row, last_col):
    for col, text in ((2, "Time Table Coordinator"), (max(5, last_col // 2 + 1), "Director"), (last_col - 1, "Dean, SoET")):
        _put(ws, row, col, text, bold=True, border=False)


def class_sheet(ws, data, timetable, section, settings=None):
    s = settings or {}
    info = _row(data, section)
    grid = section_grid(data, timetable, section)
    cols = _columns(grid["periods"])
    last = len(cols) + 1
    for r, text in enumerate([s.get("school", ""), s.get("department", ""), "Time Table"], start=1):
        _put(ws, r, 1, text, bold=True, merge_to=last, border=False)
    _put(ws, 4, 1, f"Academic Year : {s.get('academic_year', '')}", merge_to=3, border=False)
    _put(ws, 4, 4, f"Semester : {ROMAN.get(info.get('semester'), info.get('semester', ''))}", merge_to=last, border=False)
    _put(ws, 5, 1, f"Class Advisor : {s.get('advisor', '')}", merge_to=3, border=False)
    _put(ws, 5, 4, f"Section : {section}", merge_to=last, border=False)
    _put(ws, 6, 1, f"Semester Commences : {s.get('starts', '')}", merge_to=3, border=False)
    _put(ws, 6, 4, f"Semester Ends : {s.get('ends', '')}", merge_to=last, border=False)
    _put(ws, 7, 1, "PERIOD", bold=True)
    _put(ws, 8, 1, "Day/Time", bold=True)
    for i, col in enumerate(cols, start=2):
        _put(ws, 7, i, col.get("number", ""), bold=True)
        _put(ws, 8, i, col["label"], bold=True)
    days = grid["days"]
    top = 9
    for d, day in enumerate(days):
        room_row, subject_row = top + 2 * d, top + 2 * d + 1
        _put(ws, room_row, 1, DAY_NAMES[day], bold=True)
        ws.merge_cells(start_row=room_row, start_column=1, end_row=subject_row, end_column=1)
        ws.cell(subject_row, 1).border = BOX
        at = {c.get("number"): i for i, c in enumerate(cols, start=2) if c["kind"] == "period"}
        for i, c in enumerate(cols, start=2):
            for r in (room_row, subject_row):
                ws.cell(r, i).border = BOX
        mine = [c for c in timetable.get(section, {"classes": []})["classes"] if c["day"] == day]
        for item in mine:
            first, lastp = at[item["periods"][0]], at[item["periods"][-1]]
            kind = grid["cells"][day][item["periods"][0]]["kind"]
            _put(ws, room_row, first, _room_text(item), merge_to=lastp)
            _put(ws, subject_row, first, _subject_text(item), bold=True, merge_to=lastp, fill=COLOURS.get(kind))
    for i, c in enumerate(cols, start=2):
        if c["kind"] == "break":
            ws.merge_cells(start_row=top, start_column=i, end_row=top + 2 * len(days) - 1, end_column=i)
            _put(ws, top, i, c["name"], bold=True)
    row = top + 2 * len(days)
    _put(ws, row, 1, "Course Allocation", bold=True, merge_to=last)
    for col, text in ((1, "Sl. No."), (2, "Course Code"), (3, "Course Name"), (6, "Short Code"), (7, "Course Faculty")):
        _put(ws, row + 1, col, text, bold=True)
    mine = timetable.get(section, {"classes": [], "teaching": []})
    # a class is named by its subject's label ("Maths", "C lab"); a subject with no semester counts for every semester
    subjects = {label(x): x for x in data.get("subjects", []) if x.get("programme") == info.get("programme")
                and x.get("semester") in (None, "", info.get("semester"))}
    row += 2
    for n, code in enumerate(sorted({c["subjectId"] for c in mine["classes"]}), start=1):
        sub = subjects.get(code, {})
        teachers = sorted({_name(data, t["facultyId"]) for t in mine["teaching"] if t["subjectId"] == code})
        for col, text in ((1, n), (2, sub.get("subject_code", "")), (3, sub.get("name", code)), (6, code), (7, ", ".join(teachers))):
            _put(ws, row, col, text)
        row += 1
    types, _ = types_and_limits(data)
    for code in sorted({c["subjectId"] for c in mine["classes"] if types.get(c["subjectId"]) == "activity"}):
        _put(ws, row, 2, f"{code} - {subjects.get(code, {}).get('name', code)}", border=False, merge_to=last)
        row += 1
    _signatures(ws, row + 2, last)


def master_sheet(ws, data, timetable, programme, year, settings=None):
    s = settings or {}
    sections = sorted(x["section"] for x in data["sections"] if x.get("programme") == programme and x.get("year") == year and x["section"] in timetable)
    if not sections:
        raise KeyError(programme)
    grid = section_grid(data, timetable, sections[0])
    cols = _columns(grid["periods"])
    semester = next(x["semester"] for x in data["sections"] if x["section"] == sections[0])
    # a Room column opens the sheet and follows every break
    layout, part = [], 0
    for c in cols:
        if c["kind"] == "break":
            layout.append(c)
            layout.append({"kind": "room"})
            part += 1
        else:
            layout.append(c)
    layout.insert(0, {"kind": "room"})
    last = 3 + len(layout) - 1
    _put(ws, 2, 1, "Master Time Table", bold=True, merge_to=last, border=False)
    _put(ws, 3, 1, f"Academic year {s.get('academic_year', '')}", bold=True, merge_to=last, border=False)
    _put(ws, 4, 1, f"Program : {programme}", merge_to=4, border=False)
    _put(ws, 4, 5, f"Semester : {ROMAN.get(semester, semester)}", merge_to=last, border=False)
    for i, text in enumerate(["Day", "Section"], start=1):
        _put(ws, 5, i, text, bold=True)
    for i, c in enumerate(layout, start=3):
        _put(ws, 5, i, "Room No." if c["kind"] == "room" else c["label"], bold=True)
        _put(ws, 6, i, "SUBJECT" if c["kind"] == "period" else "", bold=True)
    col_of = {c["number"]: i for i, c in enumerate(layout, start=3) if c["kind"] == "period"}
    room_cols = [i for i, c in enumerate(layout, start=3) if c["kind"] == "room"]
    breaks = [i for i, c in enumerate(layout, start=3) if c["kind"] == "break"]
    row = 7
    for day in grid["days"]:
        _put(ws, row, 1, LONG_DAYS[day], bold=True)
        ws.merge_cells(start_row=row, start_column=1, end_row=row + len(sections) - 1, end_column=1)
        for k, code in enumerate(sections):
            r = row + k
            _put(ws, r, 2, code)
            for i in range(3, last + 1):
                ws.cell(r, i).border = BOX
            mine = [c for c in timetable[code]["classes"] if c["day"] == day]
            for item in mine:
                _put(ws, r, col_of[item["periods"][0]], _subject_text(item), merge_to=col_of[item["periods"][-1]])
            for n, rc in enumerate(room_cols):
                lo, hi = (breaks[n - 1] if n else 0), (breaks[n] if n < len(breaks) else last + 1)
                part_items = sorted((c for c in mine if lo < col_of[c["periods"][0]] < hi and c["rooms"]),
                                    key=lambda c: (any(r.get("batch") for r in c["rooms"]), c["start"]))  # a class room before a lab
                room = next((_room_text(c) for c in part_items), "")
                ws.cell(r, rc, room).alignment = CENTRE
        for b in breaks:
            ws.merge_cells(start_row=row, start_column=b, end_row=row + len(sections) - 1, end_column=b)
            _put(ws, row, b, "LUNCH" if "LUNCH" in next(c for i, c in enumerate(layout, start=3) if i == b)["name"] else "TEA BREAK", bold=True)
        row += len(sections)
    _put(ws, row + 1, 1, "Time Table Coordinator", bold=True, border=False, merge_to=4)


def faculty_sheet(ws, data, timetable, faculty_id, settings=None):
    s = settings or {}
    person = next((f for f in data["faculty"] if f["faculty_id"] == faculty_id), None)
    if person is None:
        raise KeyError(faculty_id)
    types, _ = types_and_limits(data)
    first = next(iter(sorted(timetable)), None)
    grid = section_grid(data, timetable, first)
    cols = _columns(grid["periods"])
    last = len(cols) + 1
    _put(ws, 1, 1, s.get("school", ""), bold=True, merge_to=last, border=False)
    _put(ws, 2, 1, f"Time Table for the academic year {s.get('academic_year', '')}", merge_to=last, border=False)
    _put(ws, 3, 1, "INDIVIDUAL FACULTY TIME TABLE", bold=True, merge_to=last, border=False)
    _put(ws, 4, 1, f"FACULTY : {person.get('name', faculty_id)}", merge_to=3, border=False)
    _put(ws, 4, 4, f"Designation : {person.get('designation', '')}", merge_to=6, border=False)
    _put(ws, 4, 7, f"Program : {person.get('department', '')}", merge_to=last, border=False)
    _put(ws, 5, 1, "Day/Time", bold=True)
    at = {c.get("number"): i for i, c in enumerate(cols, start=2) if c["kind"] == "period"}
    for i, c in enumerate(cols, start=2):
        _put(ws, 5, i, c["label"], bold=True)
    theory = practical = 0
    for d, day in enumerate(grid["days"]):
        r = 6 + d
        _put(ws, r, 1, DAY_NAMES[day], bold=True)
        for i in range(2, last + 1):
            ws.cell(r, i).border = BOX
        for section in sorted(timetable):
            mine = timetable[section]
            for item in mine["classes"]:
                if item["day"] != day:
                    continue
                batches = sorted({t["batch"] for t in mine["teaching"] if t["facultyId"] == faculty_id and t["subjectId"] == item["subjectId"]})
                if not batches:
                    continue
                tag = "/".join(b for b in batches if b)
                text = f"{item['subjectId']} ({section}{' ' + tag if tag else ''})"
                _put(ws, r, at[item["periods"][0]], text, merge_to=at[item["periods"][-1]])
                if types.get(item["subjectId"]) == "lab":
                    practical += len(item["periods"])
                else:
                    theory += len(item["periods"])
    for i, c in enumerate(cols, start=2):
        if c["kind"] == "break":
            ws.merge_cells(start_row=6, start_column=i, end_row=5 + len(grid["days"]), end_column=i)
            _put(ws, 6, i, c["name"], bold=True)
    r = 7 + len(grid["days"])
    _put(ws, r, 2, "Workload :", bold=True, border=False)
    _put(ws, r, 3, f"Theory : {theory}", border=False)
    _put(ws, r, 5, f"Practical : {practical}", border=False)
    _put(ws, r, 7, f"Total Workload = {theory + practical}", bold=True, border=False)


def write_reports(path, data, timetable, kind, names=None, settings=None):
    """Write one sheet per name to `path`; `names` of None means every section, programme (with year) or teacher in the data."""
    book = openpyxl.Workbook()
    book.remove(book.active)
    if kind == "class":
        chosen = list(names) if names else sorted(timetable)
        for n in chosen:
            if n not in timetable:
                raise KeyError(n)
            class_sheet(book.create_sheet(n[:31]), data, timetable, n, settings)
    elif kind == "master":
        pairs = sorted({(x["programme"], x["year"]) for x in data["sections"] if x["section"] in timetable})
        chosen = [(n, next((y for p, y in pairs if p == n), None)) for n in names] if names else pairs
        for programme, year in chosen:
            if year is None:
                raise KeyError(programme)
            many = sum(1 for p, _ in pairs if p == programme) > 1
            master_sheet(book.create_sheet(f"{programme}-{year}" if many else programme), data, timetable, programme, year, settings)
    elif kind == "faculty":
        chosen = list(names) if names else [f["faculty_id"] for f in data["faculty"]]
        for n in chosen:
            faculty_sheet(book.create_sheet(n[:31]), data, timetable, n, settings)
    else:
        raise ValueError(f"unknown report kind {kind}")
    book.save(path)
    return path
