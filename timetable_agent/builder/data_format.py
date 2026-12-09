"""Our data format (TB-01) as code: the columns of each input sheet and which are needed.

Keys follow docs/timetable-data-format.md. A column is needed when the agent cannot build without it.
"""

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
        ("short_name", True), ("name", True), ("type", True), ("credits", False),
        ("periods_per_week", True), ("block_periods", True),
    ],
    "rooms": [("room", True), ("type", True), ("department", True), ("seats", True)],
    "labs": [
        ("lab_name", True), ("short_name", True), ("programme", True), ("cycle", False),
        ("rooms", True), ("batch_limit", True),
    ],
    "time_grid": [
        ("year", True), ("working_days", True), ("period", True), ("start", True), ("end", True),
    ],
}


def needed(sheet):
    """Keys the agent cannot build without. Raises KeyError for an unknown sheet."""
    return [key for key, is_needed in SHEETS[sheet] if is_needed]


def _blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def missing(sheet, row):
    """Needed keys that are blank or absent in `row`. Zero is a value, not a blank."""
    return [key for key in needed(sheet) if _blank(row.get(key))]
