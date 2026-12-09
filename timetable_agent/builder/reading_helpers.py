"""Small helpers shared by the readers (TB-04e): numbers, subject codes, and notes."""
import re

from builder.row_verifier import NUMBERS

_NUMBER = re.compile(r"(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|units?)?", re.IGNORECASE)
_CODE = re.compile(r"\s*([A-Za-z0-9]+)")


def to_number(value):
    """4.0 and "4" and "9hours" become numbers; "-" and blank become None; anything else is kept as given."""
    if isinstance(value, str):
        text = value.strip()
        if text in ("", "-", "–", "—"):
            return None
        match = _NUMBER.fullmatch(text)
        if not match:
            return value
        value = float(match[1])
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def codes_from(text):
    """Subject codes in a cell: split on / , ; keep each leading code, drop suffixes such as (Lab) or -lab."""
    codes = []
    if isinstance(text, (list, tuple)):  # already a list of codes, such as an AI reply or a correction
        text = ", ".join(str(t) for t in text)
    for part in re.split(r"[/,;]", "" if text is None else str(text)):
        match = _CODE.match(part)
        if match and match[1] not in codes:
            codes.append(match[1])
    return codes


LIST_KEYS = {"faculty": ("theory_subjects", "lab_subjects")}  # written as "A, B"; held as lists


def clean_value(kind, key, value):
    """A value as the coordinator typed or the file held it, cleaned for its column (None if blank)."""
    if key in NUMBERS.get(kind, ()):
        return to_number(value)
    if key in LIST_KEYS.get(kind, ()) and value is not None:
        return codes_from(value) or None
    return value


def note(kind, sheet, row, reason):
    """Something a reader did not read or skipped, so nothing is dropped silently."""
    return {"kind": kind, "sheet": sheet, "row": row, "reason": reason}
