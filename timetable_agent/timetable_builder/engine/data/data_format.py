"""Our data format (TB-01) as code: the columns of each input sheet and which are needed.

Keys follow docs/timetable-data-format.md. A column is needed when the agent cannot build without it.
"""
import re

SHEETS = {
    "faculty": [
        ("faculty_id", True), ("name", True), ("department", True),
        ("group", False),  # ponytail: a subject group inside a department, such as KANNADA; helps tell same names apart
        ("designation", True),
        ("theory_subjects", True),
        ("lab_subjects", False),  # ponytail: TB-01 says "yes, if any"; a teacher with no labs is normal
        ("theory_hours", True), ("lab_hours", True),
        # ponytail: hours written in brackets after each subject cell, kept so they can be added up and compared with the weekly hours
        ("theory_subject_hours", False), ("lab_subject_hours", False),
        ("total_hours", False),  # ponytail: the file's own total, kept so theory + lab can still be checked after a round trip
        ("max_hours_per_day", False), ("unavailable", False),
    ],
    "sections": [
        ("section", True), ("programme", True), ("year", True), ("semester", True),
        ("cycle", False),  # ponytail: only 1st year has a cycle
        ("students", True), ("lab_batches", True),
    ],
    "subjects": [
        ("programme", True), ("cycle", False), ("semester", True), ("subject_code", True),
        ("short_name", True), ("name", True), ("type", True),  # no credits: no rule uses them (removed 10 Dec 2026)
        ("periods_per_week", True), ("block_periods", True),
    ],
    "rooms": [("room", True), ("type", True), ("department", True), ("seats", True),
              ("used_for", False)],  # what is taught there: "theory", or the lab subjects (codes or short names); replaces the Labs sheet
    "labs": [
        ("lab_name", True), ("short_name", True), ("programme", True), ("cycle", False),
        ("rooms", True), ("batch_limit", True),
    ],
    "time_grid": [
        ("year", True), ("working_days", True), ("period", True), ("start", True), ("end", True),
    ],
}


_NOT_A_SUBJECT = {"theory", "class", "classes", "lecture", "lectures"}


def used_for(room):
    """The lab subjects a room is used for, from its Used for cell ("theory" and the like are not subjects)."""
    value = room.get("used_for")
    parts = value if isinstance(value, (list, tuple)) else re.split(r"[,;/\r\n]", str(value or ""))
    return [p.strip() for p in map(str, parts) if p.strip() and p.strip().casefold() not in _NOT_A_SUBJECT]


def rooms_used_for(data, subject):
    """Rooms whose Used for names this subject, by code or short name."""
    names = {str(subject.get(k)).casefold() for k in ("subject_code", "short_name") if subject.get(k)}
    return [str(r.get("room")) for r in data.get("rooms") or [] if names & {u.casefold() for u in used_for(r)}]


def lab_rooms(data):
    """Rooms that name lab subjects in Used for."""
    return [r for r in data.get("rooms") or [] if used_for(r)]


def needed(sheet):
    """Keys the agent cannot build without. Raises KeyError for an unknown sheet."""
    return [key for key, is_needed in SHEETS[sheet] if is_needed]


def _blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def _not_needed(sheet, key, row):
    """A teacher with 0 theory hours teaches no theory, so needs no theory subjects."""
    return sheet == "faculty" and key == "theory_subjects" and row.get("theory_hours") == 0


def missing(sheet, row):
    """Needed keys that are blank or absent in `row`. Zero is a value, not a blank."""
    return [key for key in needed(sheet) if _blank(row.get(key)) and not _not_needed(sheet, key, row)]
