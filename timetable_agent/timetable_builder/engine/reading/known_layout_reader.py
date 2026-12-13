"""Program-only reading of the layouts we already know (TB-04e).

Faculty department sheets, subject lists and classroom lists. Whatever it does not read is listed in
the notes, so nothing is dropped silently. Values are kept as given; doubtful ones are for the
verifier to flag.
"""
import re
from pathlib import Path

from openpyxl.utils.cell import column_index_from_string as index

from timetable_builder.engine.reading.cell_dump import by_rows, read_cells
from timetable_builder.engine.reading.file_profiler import profile
from timetable_builder.engine.reading.reading_helpers import bracket_hours, branch_name, codes_from, note, to_number

_CYCLES = {"P": "Physics", "E": "Electronics"}
_FAR = 10 ** 6


def _find(row, phrase):
    """Column letter of the first cell in `row` whose text contains `phrase`, or None."""
    return next((col for col, value in row.items() if phrase in str(value).lower()), None)


def _tidy(item, file, sheet, row):
    item = {key: value for key, value in item.items() if value is not None}
    item["source"] = {"file": file, "sheet": sheet, "row": row}
    return item


def _faculty(file, sheet, rows):
    header_no = next((n for n, row in rows.items() if _find(row, "name of the faculty")), None)
    header = rows[header_no]
    name_col, designation_col = _find(header, "name of the faculty"), _find(header, "designation")
    theory_col, lab_col, total_col = _find(header, "theory"), _find(header, "lab"), _find(header, "total")
    if theory_col is None:
        return [], [note("not_read", sheet, header_no, "no theory hours column")]
    theory_end = index(lab_col or total_col) if (lab_col or total_col) else _FAR
    lab_end = index(total_col) if total_col else _FAR
    department = None
    for n, row in rows.items():
        if n >= header_no:
            break
        text = next((str(v) for v in row.values() if ":" in str(v)), None)
        if text:
            department = text.split(":", 1)[1].strip() or None
            break
    found, notes, group = [], [], None
    for n, row in rows.items():
        if n <= header_no:
            continue
        if row.get(name_col) is None:
            if len(row) == 1 and isinstance(next(iter(row.values())), str):
                group = next(iter(row.values()))  # a group row such as KANNADA
            else:
                notes.append(note("skipped_row", sheet, n, "no faculty name"))
            continue
        theory_cells = [str(v) for c, v in row.items() if index(theory_col) < index(c) < theory_end]
        lab_cells = [str(v) for c, v in row.items() if lab_col and index(lab_col) < index(c) < lab_end]
        theory, lab = "/".join(theory_cells), "/".join(lab_cells)
        found.append(_tidy({
            "name": row[name_col], "department": department, "group": group,
            "designation": row.get(designation_col),
            "theory_hours": to_number(row.get(theory_col)),
            "lab_hours": to_number(row.get(lab_col)) if lab_col else None,
            "total_hours": to_number(row.get(total_col)) if total_col else None,
            "theory_subjects": codes_from(theory) or None, "lab_subjects": codes_from(lab) or None,
            "theory_subject_hours": bracket_hours(theory_cells), "lab_subject_hours": bracket_hours(lab_cells),
        }, file, sheet, n))
    return found, notes


def _title(row):
    """Programme and cycle from a block title such as `CSE (P-cycle)` or `AML(E CYCLE)`."""
    if not row or len(row) != 1:
        return None, None
    text = str(next(iter(row.values())))
    cycle = re.search(r"\(\s*([A-Za-z])\s*[- ]?\s*cycle", text, re.IGNORECASE)
    return branch_name(text.split("(")[0].strip() or None), (_CYCLES.get(cycle[1].upper(), cycle[1]) if cycle else None)


def _subjects(file, sheet, rows):
    found, notes = [], []
    columns, programme, cycle, previous = None, None, None, None
    for n, row in rows.items():
        if _find(row, "subject code"):
            columns = {key: _find(row, phrase) for key, phrase in (
                ("subject_code", "subject code"), ("name", "subject name"), ("type", "type"),
                ("periods_per_week", "hours per week"))}
            programme, cycle = _title(previous)
        elif columns:
            if len(row) == 1:  # a new title: the block ends
                columns = None
            elif row.get(columns["subject_code"]) is None:
                notes.append(note("skipped_row", sheet, n, "no subject code"))
            else:
                kind = row.get(columns["type"])
                found.append(_tidy({
                    "programme": programme, "cycle": cycle, "subject_code": str(row[columns["subject_code"]]),
                    "name": row.get(columns["name"]), "type": str(kind).strip().lower() if kind else None,
                    "periods_per_week": to_number(row.get(columns["periods_per_week"])),
                }, file, sheet, n))
        previous = row
    return found, notes


def _classrooms(file, sheet, rows):
    header_no = next((n for n, row in rows.items() if _find(row, "class rooms")), None)
    header = rows[header_no]
    department_col, rooms_col, seats_col = _find(header, "department"), _find(header, "class rooms"), _find(header, "strength")
    found, notes, department, seats = [], [], None, None
    for n, row in rows.items():
        if n <= header_no:
            continue
        if rooms_col not in row:
            notes.append(note("not_read", sheet, n, "rows from here on were not read (for example the lab room allotment)"))
            break
        if row.get(department_col) is not None:  # a new department starts, with its own strength
            department, seats = row[department_col], to_number(row.get(seats_col))
        elif row.get(seats_col) is not None:
            seats = to_number(row[seats_col])
        for room in re.split(r"[,\s]+", str(row[rooms_col])):
            if room:
                found.append(_tidy({"room": room, "type": "class", "department": department, "seats": seats},
                                   file, sheet, n))
    return found, notes


_DAY = re.compile(r"(mon|tue|wed|thu|fri|sat|sun)", re.IGNORECASE)
_GROUP = re.compile(r"([PE])[\s-]*CYCLE\s+LABS?(?:\s*-\s*(.+))?", re.IGNORECASE)
_ROOM = re.compile(r"[A-Za-z]+\d+[A-Za-z]*")


def _lab_title(text):
    """("CAEGL LAB", "CAEGL") from a title such as "CAEGL -LAB"."""
    name = re.sub(r"\s*-\s*", " ", text).strip()
    return name, re.sub(r"[\s-]*LAB$", "", text, flags=re.IGNORECASE).strip(" -")


def _labs(file, sheet, rows):
    """Read the lab room allotment below the classroom list: one lab row per lab title, with every room named in
    its day-and-time grid. A heading such as "E-CYCLE LABS-AIDS" gives the cycle and programme to the labs below it.

    ponytail: the grid's days and times are not kept (the rooms are allowed at any time), and "A922/A905" is read
    as two rooms. Returns (labs, notes, first row of the section), or ([], [], None) if there is no such section.
    """
    start = next((n for n, row in rows.items() if "lab rooms allotment" in str(row[min(row, key=index)]).lower()), None)
    if start is None:
        return [], [], None
    labs, notes, current, cycle, programme = [], [], None, None, None
    for n, row in rows.items():
        if n <= start:
            continue
        first = min(row, key=index)
        label = str(row[first]).strip()
        if len(row) == 1 and not _DAY.match(label):
            group = _GROUP.fullmatch(label)
            if group:
                cycle, programme, current = _CYCLES[group[1].upper()], branch_name(re.sub(r"\(.*?\)", "", group[2] or "").strip() or None), None
                continue
            name, short = _lab_title(label)
            current = {"lab_name": name, "short_name": short, "rooms": [], "source": {"file": file, "sheet": sheet, "row": n}}
            if programme:
                current["programme"] = programme
            if cycle:
                current["cycle"] = cycle
            labs.append(current)
            continue
        if current is None or label.upper().startswith("DAY"):
            continue
        for column, value in row.items():
            if column == first and _DAY.match(label):
                continue
            for token in re.split(r"[,/\s]+", str(value)):
                if not token:
                    continue
                if not _ROOM.fullmatch(token):
                    notes.append(note("skipped_row", sheet, n, f"{token!r} in a lab grid does not look like a room"))
                elif token not in current["rooms"]:
                    current["rooms"].append(token)
    for lab in labs:
        if not lab["rooms"]:
            notes.append(note("skipped_row", sheet, lab["source"]["row"], f"{lab['lab_name']} has no rooms in its grid"))
    return [lab for lab in labs if lab["rooms"]], notes, start


_READERS = {"faculty_department_sheet": _faculty, "subject_list_sheet": _subjects, "classroom_list_sheet": _classrooms}


def read_known_layout(path, defaults=None):
    """Return ({kind: [rows]}, notes) for every sheet in a layout we know.

    Faculty get temporary IDs T001, T002... in file order (04k renumbers across files).
    `defaults` ({kind: {key: value}}) fills blanks, for example the semester the coordinator told us.
    """
    cells = read_cells(path)
    data, notes = {}, []
    for sheet in profile(path)["sheets"]:
        reader = _READERS.get(sheet["layout"])
        if reader is None:
            notes.append(note("not_read", sheet["name"], None, "not a layout we know"))
            continue
        rows, found = reader(Path(path).name, sheet["name"], by_rows(cells[sheet["name"]]))
        data.setdefault(sheet["kind"], []).extend(rows)
        if sheet["layout"] == "classroom_list_sheet":
            labs, lab_notes, start = _labs(Path(path).name, sheet["name"], by_rows(cells[sheet["name"]]))
            if labs:
                data.setdefault("labs", []).extend(labs)
                known = {r["room"] for r in rows}
                for lab in labs:  # a room that only the lab grid names is a lab room; its department and seats are not given
                    for room in lab["rooms"]:
                        if room not in known:
                            known.add(room)
                            data["rooms"].append({"room": room, "type": "lab", "source": lab["source"]})
                found = [n for n in found if not (n["kind"] == "not_read" and n["row"] is not None and n["row"] <= start + 1)]
            found += lab_notes
        notes.extend(found)
    for number, row in enumerate(data.get("faculty", []), start=1):
        row["faculty_id"] = f"T{number:03d}"
    for kind, fill in (defaults or {}).items():
        for row in data.get(kind, []):
            for key, value in fill.items():
                if row.get(key) is None:
                    row[key] = value
    return data, notes
