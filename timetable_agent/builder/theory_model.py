"""Turn our data into the theory placement problem (TB-07a): one group for each theory or activity subject of a section.

A group says how many sessions are needed, how long each block is, and which teachers are eligible with their
limits. Anything that cannot become a group comes back as a problem. No AI, no I/O.
"""
from builder.lab_model import _same_cycle


def _kind(subject):
    kind = str(subject.get("type", "")).lower()
    return "activity" if "activity" in kind else "theory" if "theory" in kind else None


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _problem(code, section, subject, reason):
    return {"code": code, "section": section.get("section"), "subject": subject.get("short_name") or subject.get("subject_code"), "reason": reason}


def build_theory_groups(data, sections=None):
    """([group], [problem]) for the sections named (default all).

    group: {section, year, subject, code, kind, sessions, block, teachers, limits}; `limits` is {teacher: {hours, per_day}}
    with None for a limit the data does not give.
    """
    groups, problems = [], []
    years = {row.get("year") for row in data.get("time_grid", [])}
    for section in data.get("sections", []):
        if sections is not None and section.get("section") not in sections:
            continue
        for subject in data.get("subjects", []):
            kind = _kind(subject)
            if (kind is None or str(subject.get("programme")).casefold() != str(section.get("programme")).casefold()
                    or subject.get("semester") != section.get("semester") or not _same_cycle(subject.get("cycle"), section.get("cycle"))):
                continue
            if not subject.get("short_name"):
                problems.append(_problem("no_short_name", section, subject, "the subject has no short name"))
                continue
            block, weekly = _number(subject.get("block_periods")), _number(subject.get("periods_per_week"))
            if not block or block < 1 or weekly is None or weekly % block:
                problems.append(_problem("bad_block", section, subject, f"{weekly} periods a week do not make whole blocks of {block}"))
                continue
            if section.get("year") not in years:
                problems.append(_problem("no_time_grid", section, subject, f"there is no time grid for year {section.get('year')}"))
                continue
            code = str(subject.get("subject_code")).casefold()
            able = sorted((f for f in data.get("faculty", []) if kind == "theory"
                           and code in {str(c).casefold() for c in (f.get("theory_subjects") or [])}), key=lambda f: f["faculty_id"])
            groups.append({
                "section": section["section"], "year": section.get("year"), "subject": subject["short_name"], "code": subject.get("subject_code"),
                "kind": kind, "sessions": int(weekly // block), "block": int(block), "teachers": [f["faculty_id"] for f in able],
                "limits": {f["faculty_id"]: {"hours": _number(f.get("theory_hours")), "per_day": _number(f.get("max_hours_per_day"))} for f in able}})
    return groups, problems
