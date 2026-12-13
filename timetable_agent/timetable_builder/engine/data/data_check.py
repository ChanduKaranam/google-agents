"""Check the combined data and list what is wrong or doubtful, as questions for the coordinator (TB-05).

`check(data)` takes {kind: [row dicts]} (the output of TB-04) and returns a list of doubts, most serious first.
It is program-only: no AI and no cloud. The agent never guesses; it asks. Many rows with the same trouble
become one doubt (for example "72 subjects have no semester"), so the coordinator answers a question per topic,
not per row.

A doubt is a plain dict:
  id         stays the same while the doubt stays the same, so "ignore this" can be remembered
  check      the kind of doubt (one of the names below)
  severity   "blocks" (cannot build without an answer), "ask" (answer before the timetable), "info"
  topic      which part of the data it is about, so the agent can ask related doubts together
  sheet      the kind of data (faculty, subjects, ...); rows are 1-based row numbers in that sheet
  key        the column, when the doubt is about one column
  question   the text for the coordinator
  accepts    the answer types that fit (see doubts.py)
"""
import re

from timetable_builder.engine.data.data_format import rooms_used_for, used_for
from timetable_builder.engine.reading.reading_helpers import codes_from
from timetable_builder.engine.reading.row_verifier import IDS, verify

_ORDER = {"blocks": 0, "ask": 1, "info": 2}
_TITLES = {"dr", "mr", "mrs", "ms", "miss", "prof", "professor", "er", "sri", "smt", "shri"}
_SHOWN = 4  # how many examples a question lists before saying "and N more"


def _doubt(check, severity, topic, sheet, rows, question, accepts, ident, key=None, **more):
    return {"id": f"{check}|{sheet}|{key or ''}|{ident}", "check": check, "severity": severity, "topic": topic,
            "sheet": sheet, "key": key, "rows": sorted(rows), "question": question, "accepts": accepts, **more}


def _label(data, sheet, number):
    row = data[sheet][number - 1]
    parts = {"faculty": ("name", "department"), "sections": ("section",), "rooms": ("room",), "labs": ("lab_name", "programme"),
             "subjects": ("subject_code", "type"), "time_grid": ("year", "period")}[sheet]
    return " (".join(str(row.get(p)) for p in parts if row.get(p) is not None) + (")" if len(parts) > 1 and row.get(parts[1]) is not None else "")


def _examples(data, sheet, rows):
    names = [_label(data, sheet, n) for n in rows[:_SHOWN]]
    return ", ".join(names) + (f" and {len(rows) - _SHOWN} more" if len(rows) > _SHOWN else "")


def _identity(data, sheet, number):
    """A stable name for a row, so a doubt keeps its id when rows move."""
    row = data[sheet][number - 1]
    keys = IDS.get(sheet) or tuple(k for k in row if k != "source")[:2]
    return "/".join(str(row.get(k)) for k in keys)


def _words(name):
    return [w for w in re.findall(r"[a-z]+", str(name).casefold()) if w not in _TITLES]


def _is_lab(subject):
    return "lab" in str(subject.get("type", "")).lower()


def _codes(value):
    return {c.casefold() for c in codes_from(value)}


def _from_the_verifier(data):
    doubts, grouped = [], {}
    for sheet in data:
        for problem in verify(sheet, data[sheet]):
            kind, key, row = problem["kind"], problem["key"], problem["row"]
            if kind in ("missing", "bad_number", "bad_code"):
                grouped.setdefault((kind, sheet, key), []).append(problem)
            elif kind in ("total_mismatch", "subject_hours_mismatch"):
                line = data[sheet][row - 1]
                if kind == "total_mismatch":
                    t, lab = line["theory_hours"], line["lab_hours"]
                    reason = f"theory {t:g} + lab {lab:g} is {t + lab:g}, but the total says {line['total_hours']:g}"
                else:
                    reason = problem["reason"]
                doubts.append(_doubt("hours_mismatch", "ask", "hours", sheet, [row],
                                     f"{_label(data, sheet, row)}: {reason}. Which is right?",
                                     ["set_cells", "ignore"], _identity(data, sheet, row), key=key))
            elif kind == "duplicate_id":
                doubts.append(_doubt("duplicate_id", "ask", "people" if sheet == "faculty" else sheet, sheet, [row],
                                     f"{_label(data, sheet, row)} has the same ID as an earlier row ({problem['reason']}). Which row should keep it?",
                                     ["set_cells", "remove", "ignore"], _identity(data, sheet, row), key=problem["key"]))
    for (kind, sheet, key), problems in grouped.items():
        rows = sorted({p["row"] for p in problems})
        what = _examples(data, sheet, rows)
        if kind == "missing":
            doubts.append(_doubt("blank_column", "blocks", sheet, sheet, rows,
                                 f"{len(rows)} {sheet} rows have no {key} ({what}). What should it be?",
                                 ["fill_column", "set_cells", "ignore"], "", key=key))
        elif kind == "bad_number":
            values = sorted({repr(data[sheet][r - 1].get(key)) for r in rows})
            doubts.append(_doubt("bad_number", "ask", sheet, sheet, rows,
                                 f"{len(rows)} {sheet} rows have a {key} that is not a number ({', '.join(values)}; {what}). What should it be?",
                                 ["set_cells", "ignore"], "", key=key))
        else:
            counts = {}
            for r in rows:
                value = data[sheet][r - 1].get(key)
                for code in ([value] if isinstance(value, str) else value or []):
                    if code in {p["reason"].split("'")[1] for p in problems if p["row"] == r and "'" in p["reason"]}:
                        counts[code] = counts.get(code, 0) + 1
            who = "teachers" if sheet == "faculty" else sheet
            listing = ", ".join(f"{c} ({n} {who})" for c, n in sorted(counts.items()))
            doubts.append(_doubt("odd_code", "ask", sheet, sheet, rows,
                                 f"These {key} are not tidy subject codes: {listing}. Should they be corrected, or are they not subjects?",
                                 ["set_cells", "ignore"], "", key=key))
    return doubts


def _people(data):
    doubts, faculty = [], data.get("faculty", [])
    for i, row in enumerate(faculty, start=1):
        if row.get("theory_hours") == 0 and row.get("lab_hours") == 0:
            doubts.append(_doubt("zero_hours", "info", "people", "faculty", [i],
                                 f"{_label(data, 'faculty', i)} has no theory and no lab hours. Remove the row, or fill the hours in?",
                                 ["set_cells", "remove", "ignore"], _identity(data, "faculty", i)))
    for i, a in enumerate(faculty, start=1):
        for j in range(i + 1, len(faculty) + 1):
            b = faculty[j - 1]
            wa, wb = _words(a.get("name")), _words(b.get("name"))
            if not wa or not wb:
                continue
            same_department = str(a.get("department")).casefold() == str(b.get("department")).casefold()
            if same_department and (wa == wb or (min(len(wa), len(wb)) >= 2 and (set(wa) < set(wb) or set(wb) < set(wa)))):
                doubts.append(_doubt("same_teacher", "ask", "people", "faculty", [i, j],
                                     f"{_label(data, 'faculty', i)} and {_label(data, 'faculty', j)} look like one person. Merge them, or are they two people?",
                                     ["merge", "remove", "ignore"], f"{_identity(data, 'faculty', i)}+{_identity(data, 'faculty', j)}"))
            elif not same_department and wa == wb:
                doubts.append(_doubt("same_name_two_departments", "ask", "people", "faculty", [i, j],
                                     f"{a.get('name')} is listed in {a.get('department')} and in {b.get('department')}. One person who teaches in both, or two people?",
                                     ["merge", "remove", "ignore"], f"{_identity(data, 'faculty', i)}+{_identity(data, 'faculty', j)}"))
    return doubts


def _between_sheets(data):
    doubts, faculty, subjects = [], data.get("faculty", []), data.get("subjects", [])
    if subjects and faculty:
        known = set().union(*(_codes(s.get("subject_code")) for s in subjects))
        unknown = {}
        for i, row in enumerate(faculty, start=1):
            for code in codes_from(row.get("theory_subjects")) + codes_from(row.get("lab_subjects")):
                if code.casefold() not in known:
                    unknown.setdefault(code.upper(), set()).add(i)
        for code, rows in sorted(unknown.items()):
            doubts.append(_doubt("unknown_subject", "ask", "subjects", "faculty", rows,
                                 f"{code} is given for {_examples(data, 'faculty', sorted(rows))} but is not in the subject list. A typo, or a missing subject?",
                                 ["set_cells", "add_rows", "ignore"], code, key="theory_subjects"))
        taught = {False: set(), True: set()}
        for row in faculty:
            taught[False] |= _codes(row.get("theory_subjects"))
            taught[True] |= _codes(row.get("lab_subjects"))
        orphans = [i for i, s in enumerate(subjects, start=1)
                   if "activity" not in str(s.get("type", "")).lower() and not (_codes(s.get("subject_code")) & taught[_is_lab(s)])]
        if orphans:
            names = ", ".join(f"{subjects[i - 1].get('subject_code')}{' lab' if _is_lab(subjects[i - 1]) else ''}" for i in orphans[:_SHOWN])
            doubts.append(_doubt("subject_without_teacher", "blocks", "subjects", "subjects", orphans,
                                 f"{len(orphans)} subjects have no teacher ({names}{' and more' if len(orphans) > _SHOWN else ''}). Who teaches them?",
                                 ["set_cells", "ignore"], "all"))
    if subjects and (data.get("rooms") or data.get("labs")):
        no_room = [i for i, s in enumerate(subjects, start=1) if _is_lab(s) and not rooms_used_for(data, s)
                   and not any(str(lab.get("short_name")).casefold() == str(s.get("short_name")).casefold() for lab in data.get("labs") or [])]
        if no_room:
            names = ", ".join(str(subjects[i - 1].get("subject_code")) for i in no_room[:_SHOWN])
            doubts.append(_doubt("lab_without_room", "blocks", "rooms", "subjects", no_room,
                                 f"{len(no_room)} lab{'s have' if len(no_room) != 1 else ' has'} no lab room ({names}{' and more' if len(no_room) > _SHOWN else ''}). "
                                 f"Which rooms {'are they' if len(no_room) != 1 else 'is it'} taught in (write the subject code in the Used for "
                                 "column of those rooms)?",
                                 ["set_cells", "ignore"], "all"))
        known = {str(s.get(k)).casefold() for s in subjects for k in ("subject_code", "short_name") if s.get(k)}
        strange = {}
        for i, room in enumerate(data.get("rooms") or [], start=1):
            for name in used_for(room):
                if name.casefold() not in known:
                    strange.setdefault(name, set()).add(i)
        if strange:
            doubts.append(_doubt("room_subject_unknown", "ask", "rooms", "rooms", set().union(*strange.values()),
                                 f"The Used for column names {', '.join(sorted(strange)[:_SHOWN])}, which is not a subject code or short name. "
                                 "Is it a typing mistake?", ["set_cells", "ignore"], ",".join(sorted(strange)), key="used_for"))
    rooms = {str(r.get("room")).casefold() for r in data.get("rooms", [])}
    if data.get("labs") and data.get("rooms"):
        missing = {}
        for i, lab in enumerate(data["labs"], start=1):
            for room in lab.get("rooms") or []:
                if str(room).casefold() not in rooms:
                    missing.setdefault(room, set()).add(i)
        if missing:
            doubts.append(_doubt("lab_room_missing", "ask", "rooms", "labs", set().union(*missing.values()),
                                 f"{len(missing)} lab rooms are not in the room list ({', '.join(sorted(missing)[:_SHOWN * 2])}). Add them as lab rooms?",
                                 ["add_rows", "set_cells", "ignore"], ",".join(sorted(missing)), key="rooms", rooms=sorted(missing)))
    if data.get("labs") and subjects:
        programmes = {str(s.get("programme")).casefold() for s in subjects}
        for i, lab in enumerate(data["labs"], start=1):
            if lab.get("programme") and str(lab["programme"]).casefold() not in programmes:
                doubts.append(_doubt("lab_programme_unknown", "ask", "labs", "labs", [i],
                                     f"{_label(data, 'labs', i)} is for {lab['programme']}, but no subject belongs to {lab['programme']}. Is that right?",
                                     ["set_cells", "ignore"], _identity(data, "labs", i), key="programme"))
    return doubts


def _sections(data):
    doubts, sections, subjects = [], data.get("sections", []), data.get("subjects", [])
    if not sections or not subjects:
        return doubts
    need = {"theory": 0, "lab": 0}
    for i, section in enumerate(sections, start=1):
        mine = [s for s in subjects if str(s.get("programme")).casefold() == str(section.get("programme")).casefold()
                and s.get("semester") == section.get("semester")]
        if not mine:
            doubts.append(_doubt("section_without_subjects", "blocks", "sections", "sections", [i],
                                 f"Section {section.get('section')} has no subjects: none is listed for {section.get('programme')}, semester {section.get('semester')}. Which subjects does it take?",
                                 ["set_cells", "add_rows", "ignore"], _identity(data, "sections", i)))
        for s in mine:
            periods = s.get("periods_per_week") if isinstance(s.get("periods_per_week"), (int, float)) else 0
            # ponytail: a lab period needs one teacher for each batch; teachers' hours are totals, so this compares totals only
            need["lab" if _is_lab(s) else "theory"] += periods * (section.get("lab_batches") or 1 if _is_lab(s) else 1)
    for part, key in (("theory", "theory_hours"), ("lab", "lab_hours")):
        have = sum(r[key] for r in data.get("faculty", []) if isinstance(r.get(key), (int, float)))
        if data.get("faculty") and need[part] > have:
            doubts.append(_doubt("hour_shortage", "blocks", "hours", "faculty", range(1, len(data["faculty"]) + 1),
                                 f"The sections need {need[part]:g} {part} hours a week, but the teachers' {part} hours add to {have:g}. What should change: more teachers, more hours, or fewer periods?",
                                 ["set_cells", "add_rows", "ignore"], part, key=key))
    return doubts


def check(data):
    """The doubts in `data`, most serious first (blocks, then ask, then info; then by check and id)."""
    doubts = _from_the_verifier(data) + _people(data) + _between_sheets(data) + _sections(data)
    return sorted(doubts, key=lambda d: (_ORDER[d["severity"]], d["check"], d["id"]))
