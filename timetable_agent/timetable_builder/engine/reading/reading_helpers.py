"""Small helpers shared by the readers (TB-04e): numbers, subject codes, and notes."""
import re

from timetable_builder.engine.reading.row_verifier import NUMBERS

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
    """Subject codes in a cell: split on / , ; or a new line; keep each leading code, drop suffixes such as (Lab) or -lab."""
    codes = []
    if isinstance(text, (list, tuple)):  # already a list of codes, such as an AI reply or a correction
        text = ", ".join(str(t) for t in text)
    for part in re.split(r"[/,;\r\n]", "" if text is None else str(text)):
        match = _CODE.match(part)
        if match and match[1] not in codes:
            codes.append(match[1])
    return codes


def numbers_from(value):
    """A list of numbers from "3, 6, 4" or [3, 6, 4] (None if there are none)."""
    parts = value if isinstance(value, (list, tuple)) else re.split(r"[,;/\s]+", str(value))
    numbers = [to_number(p) for p in parts if str(p).strip()]
    return [n for n in numbers if isinstance(n, (int, float))] or None


def bracket_hours(cells):
    """The hour written in brackets in each subject cell, such as "26BEPHY103(3)" -> 3.
    None unless every cell has exactly one (a partial list would make a false total)."""
    found = [re.findall(r"\((\d+(?:\.\d+)?)\)", str(cell)) for cell in cells]
    if not found or any(len(f) != 1 for f in found):
        return None
    return [to_number(f[0]) for f in found]


LIST_KEYS = {"faculty": ("theory_subjects", "lab_subjects"), "labs": ("rooms",)}  # written as "A, B"; held as lists
NUMBER_LIST_KEYS = {"faculty": ("theory_subject_hours", "lab_subject_hours")}  # written as "3, 6, 4"


_CYCLE_NAMES = {"p": "Physics", "e": "Electronics", "c": "Chemistry"}


def cycle_name(value):
    """One spelling for a first-year cycle: "P-cycle", "P CYCLE", "physics cycle" and "Physics" are all "Physics" (and E for
    Electronics); anything else is kept as given, without the word "cycle". Blank stays "". Files and pictures write it in
    many ways (seen 11 Dec 2026: "P-cycle" and "E CYCLE" in subjects against "Physics" in the rooms file). Only tidies what
    is shown: no step filters by the cycle (a branch has one timetable a semester)."""
    text = re.sub(r"\bcycle\b", " ", str(value or ""), flags=re.IGNORECASE)
    text = " ".join(re.sub(r"[-_/]", " ", text).split())
    if not text:
        return ""
    key = text.casefold()
    for letter, name in _CYCLE_NAMES.items():
        if key == letter or name.casefold().startswith(key) or key.startswith(name.casefold()):
            return name
    return text


def branch_name(value):
    """One name for a branch the university writes in two ways: its subjects file says "AML", its timetables "AIML"."""
    return "AIML" if str(value or "").strip().upper() == "AML" else value


def clean_value(kind, key, value):
    """A value as the coordinator typed or the file held it, cleaned for its column (None if blank)."""
    if key in ("programme", "department"):
        return branch_name(value)
    if key == "cycle" and value is not None:
        return cycle_name(value) or None
    if key in NUMBERS.get(kind, ()):
        return to_number(value)
    if key in NUMBER_LIST_KEYS.get(kind, ()):
        return None if value is None else numbers_from(value)
    if key in LIST_KEYS.get(kind, ()) and value is not None:
        return codes_from(value) or None
    return value


def note(kind, sheet, row, reason):
    """Something a reader did not read or skipped, so nothing is dropped silently."""
    return {"kind": kind, "sheet": sheet, "row": row, "reason": reason}
