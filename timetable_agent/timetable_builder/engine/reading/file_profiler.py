"""Describe an uploaded file before reading it (TB-04c): its type, and what each sheet holds.

The router uses this to pick the route: our template or a known layout is read by the program,
anything else goes to the AI.
"""
from pathlib import Path

from timetable_builder.engine.data.data_format import SHEETS, needed
from timetable_builder.engine.reading.cell_dump import read_cells

_TYPES = {".xlsx": "excel", ".xlsm": "excel", ".pdf": "pdf", ".png": "image", ".jpg": "image",
          ".jpeg": "image", ".webp": "image", ".heic": "image", ".txt": "text", ".csv": "text", ".md": "text"}

# Layouts we already know: every phrase must appear in the first rows of the sheet.
KNOWN_LAYOUTS = [
    ("faculty_department_sheet", "faculty", ("name of the faculty", "designation", "theory")),
    ("subject_list_sheet", "subjects", ("subject code", "credits", "hours per week")),
    ("classroom_list_sheet", "rooms", ("class rooms", "strength")),
]
_HEADER_ROWS = 12
_TEMPLATE_ROWS = 3


def _first_rows(cells, count):
    return {a: v for a, v in cells.items() if int("".join(c for c in a if c.isdigit())) <= count}


def _template_kind(name, cells):
    kind = name.strip().lower().replace(" ", "_")
    if kind not in SHEETS:
        return None
    values = {str(v).strip().lower() for v in _first_rows(cells, _TEMPLATE_ROWS).values()}
    return kind if set(needed(kind)) <= values else None


def _profile_sheet(name, cells):
    rows = {int("".join(c for c in a if c.isdigit())) for a in cells}
    sheet = {"name": name, "rows": len(rows), "kind": None, "match": "unknown", "layout": None}
    kind = _template_kind(name, cells)
    if kind:
        return {**sheet, "kind": kind, "match": "template"}
    text = " ".join(str(v) for v in _first_rows(cells, _HEADER_ROWS).values()).lower()
    for layout, kind, phrases in KNOWN_LAYOUTS:
        if all(p in text for p in phrases):
            return {**sheet, "kind": kind, "match": "known", "layout": layout}
    return sheet


def profile(path):
    """{"type": excel|pdf|image|text|unknown, "sheets": [...]}. Only Excel files list sheets."""
    kind = _TYPES.get(Path(path).suffix.lower(), "unknown")
    sheets = []
    if kind == "excel":
        sheets = [_profile_sheet(name, cells) for name, cells in read_cells(path).items()]
    return {"type": kind, "sheets": sheets}
