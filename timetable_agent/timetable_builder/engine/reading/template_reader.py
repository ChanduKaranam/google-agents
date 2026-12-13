"""Read an Excel file in our own layout, such as a converted file the coordinator corrected (TB-04e)."""
from pathlib import Path

from timetable_builder.engine.data.data_format import SHEETS, needed
from timetable_builder.engine.reading.cell_dump import by_rows, read_cells
from timetable_builder.engine.reading.file_profiler import profile
from timetable_builder.engine.reading.reading_helpers import clean_value, note

_HEADER_ROWS = 3


def _rows(file, sheet, kind, rows):
    keys = {key for key, _ in SHEETS[kind]}
    wanted = set(needed(kind))
    header_no = next(n for n, row in rows.items()
                     if n <= _HEADER_ROWS and wanted <= {str(v).strip().lower() for v in row.values()})
    columns = {col: str(v).strip().lower() for col, v in rows[header_no].items() if str(v).strip().lower() in keys}
    found = []
    for n, row in rows.items():
        if n <= header_no:
            continue
        item = {}
        for col, key in columns.items():
            value = clean_value(kind, key, row.get(col))
            if value is not None:
                item[key] = value
        if item:
            item["source"] = {"file": file, "sheet": sheet, "row": n}
            found.append(item)
    return found


def read_template(path):
    """Return ({kind: [rows]}, notes). The source and note columns and the Problems sheet are ignored."""
    cells = read_cells(path)
    data, notes = {}, []
    for sheet in profile(path)["sheets"]:
        name = sheet["name"]
        if sheet["match"] == "template":
            data[sheet["kind"]] = _rows(Path(path).name, name, sheet["kind"], by_rows(cells[name]))
        elif name not in ("Problems", "Read me"):
            notes.append(note("not_read", name, None, "not in our layout"))
    return data, notes
