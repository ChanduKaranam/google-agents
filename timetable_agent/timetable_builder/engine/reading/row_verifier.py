"""Checks rows in our format, whichever route produced them (TB-04b).

The program checks; the AI never grades its own work. Each problem says which sheet and row
and why, so the agent can ask the coordinator.
"""
import re

from timetable_builder.engine.data.data_format import SHEETS, missing

# Columns that must hold a number.
NUMBERS = {
    "faculty": ("theory_hours", "lab_hours", "max_hours_per_day"),
    "sections": ("year", "semester", "students"),
    "subjects": ("semester", "periods_per_week", "block_periods"),
    "rooms": ("seats",),
    "labs": ("batch_limit",),
    "time_grid": ("year",),
}
# Columns that hold subject codes (one code, or a list of codes).
CODES = {"faculty": ("theory_subjects", "lab_subjects"), "subjects": ("subject_code",)}
# What identifies a row, to find repeats.
IDS = {
    "faculty": ("faculty_id",),
    "sections": ("section",),
    "subjects": ("programme", "semester", "subject_code", "type"),  # a theory and a lab often share a code
    "rooms": ("room",),
    "labs": ("short_name", "programme", "cycle"),
}
# ponytail: university code formats vary, so "tidy" means letters and digits only, with both.
_CODE = re.compile(r"(?=.*[A-Za-z])(?=.*\d)[A-Za-z0-9]+")


def _blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0


def _codes(value):
    return [value] if isinstance(value, str) else list(value or [])


def verify(sheet, rows):
    """Problems found in `rows` of `sheet`, in row order. Raises KeyError for an unknown sheet."""
    SHEETS[sheet]
    problems = []
    seen = {}

    def add(index, row, kind, key, reason):
        problems.append({"sheet": sheet, "row": index, "kind": kind, "key": key,
                         "reason": reason, "source": row.get("source")})

    for index, row in enumerate(rows, start=1):
        for key in missing(sheet, row):
            add(index, row, "missing", key, f"{key} is blank")
        for key in NUMBERS.get(sheet, ()):
            value = row.get(key)
            if not _blank(value) and not _is_number(value):
                add(index, row, "bad_number", key, f"{key} is {value!r}, not a number")
        for key in CODES.get(sheet, ()):
            for code in _codes(row.get(key)):
                if not _CODE.fullmatch(code.strip()):
                    add(index, row, "bad_code", key, f"{code!r} is not a tidy subject code")
        total, theory, lab = row.get("total_hours"), row.get("theory_hours"), row.get("lab_hours")
        if sheet == "faculty" and all(_is_number(v) for v in (total, theory, lab)) and theory + lab != total:
            add(index, row, "total_mismatch", "total_hours",
                f"theory {theory:g} + lab {lab:g} is not the total {total:g}")
        for hours_key, subjects_key in (("theory_hours", "theory_subject_hours"), ("lab_hours", "lab_subject_hours")):
            parts, weekly = row.get(subjects_key), row.get(hours_key)
            if sheet == "faculty" and parts and _is_number(weekly) and all(_is_number(p) for p in parts) and sum(parts) != weekly:
                add(index, row, "subject_hours_mismatch", hours_key,
                    f"the subject hours add to {sum(parts):g} but {hours_key} says {weekly:g}")
        ident = tuple(row.get(key) for key in IDS.get(sheet, ()))
        if ident and not any(_blank(v) for v in ident):
            if ident in seen:
                add(index, row, "duplicate_id", IDS[sheet][0], f"same as row {seen[ident]}")
            else:
                seen[ident] = index
    return problems
