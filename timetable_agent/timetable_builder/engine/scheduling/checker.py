"""Finds mistakes in a timetable: clashes, teacher limits and subject hours. No AI, no I/O.

`sections` has the shape stored in Firestore:
    {code: {"classes": [{day, periods, start, end, subjectId, rooms: [{roomId, batch}], batch?}],
            "teaching": [{subjectId, facultyId, batch}]}}
Times are "HH:MM" text, so they compare correctly across different period grids.
"""
from collections import defaultdict
from itertools import combinations


def check(sections, subjects, limits=None, required=None, groups=()):
    """Return a list of problems.

    subjects: {subjectId: "theory" | "lab" | "activity"}
    limits:   {facultyId: {"theory": hours, "lab": hours}} per week
    required: {section code: {subjectId: periods per week}}
    groups:   faculty IDs that are not one person, so they may be in several places
    """
    teachers = defaultdict(dict)  # facultyId -> {booking: (day, start, end, section)}
    rooms = defaultdict(dict)
    hours = defaultdict(dict)  # (facultyId, type) -> {(day, start, end): periods}
    section_clashes = defaultdict(set)

    for code, section in sections.items():
        classes = section.get("classes", [])
        for number, item in enumerate(classes):
            slot = (item["day"], item["start"], item["end"], code)
            listed = frozenset(r["roomId"] for r in item.get("rooms", []))
            for room in listed if subjects.get(item["subjectId"]) != "activity" else ():  # library, sports: the room is empty
                rooms[room][(code, number)] = (*slot, item.get("batch") or "", listed)
            for teaching in section.get("teaching", []):
                if teaching["subjectId"] != item["subjectId"]:
                    continue
                batch = teaching.get("batch") or ""
                if batch and item.get("batch") and batch != item["batch"]:
                    continue
                faculty = teaching["facultyId"]
                kind = subjects.get(item["subjectId"])
                if kind in ("theory", "lab"):
                    hours[faculty, kind][slot[:3]] = len(item["periods"])
                if faculty in groups:
                    continue
                # Two batches of one class in different rooms are two different places.
                place = frozenset(r["roomId"] for r in item.get("rooms", [])
                                  if not batch or r.get("batch") in ("", batch))
                teachers[faculty][(code, number, place)] = slot

        for a, b in combinations(classes, 2):
            different_batches = a.get("batch") and b.get("batch") and a["batch"] != b["batch"]
            if not different_batches and _overlap(_when(a), _when(b)):
                section_clashes[code, a["day"], max(a["start"], b["start"])].add(code)

    problems = _double_booked("teacher_clash", teachers)
    problems += _double_booked("room_clash", rooms, allowed=_batches_share_rooms)
    problems += [_clash("section_clash", *key, found) for key, found in sorted(section_clashes.items())]

    for (faculty, kind), slots in sorted(hours.items()):
        limit = (limits or {}).get(faculty, {}).get(kind)
        total = sum(slots.values())
        if limit is not None and total > limit:
            problems.append({"kind": "over_limit", "who": faculty, "type": kind,
                             "hours": total, "limit": limit})

    for code, needed_by_subject in (required or {}).items():
        problems += _hours(code, sections.get(code, {}), needed_by_subject)
    return problems


def _when(item):
    return item["day"], item["start"], item["end"]


def _overlap(a, b):
    return a[0] == b[0] and a[1] < b[2] and b[1] < a[2]


def _clash(kind, who, day, start, found):
    return {"kind": kind, "who": who, "day": day, "start": start, "sections": sorted(found)}


def _batches_share_rooms(a, b):
    """Batches of one section listing the same 2+ rooms: the data does not say who sits where."""
    # ponytail: assumes each batch takes its own room; store the room per batch to check that.
    (*_, section_a, batch_a, rooms_a), (*_, section_b, batch_b, rooms_b) = a, b
    return (section_a == section_b and batch_a and batch_b and batch_a != batch_b
            and rooms_a == rooms_b and len(rooms_a) > 1)


def _double_booked(kind, bookings, allowed=lambda a, b: False):
    """One problem for each person or room, day and time, listing every section involved."""
    found = defaultdict(set)
    for who, slots in bookings.items():
        for a, b in combinations(slots.values(), 2):
            if _overlap(a, b) and not allowed(a, b):
                found[who, a[0], max(a[1], b[1])].update((a[3], b[3]))
    return [_clash(kind, *key, sections) for key, sections in sorted(found.items())]


def _hours(code, section, needed_by_subject):
    """A batch attends the whole-section classes plus its own."""
    problems = []
    for subject, needed in needed_by_subject.items():
        classes = [c for c in section.get("classes", []) if c["subjectId"] == subject]
        batches = {c.get("batch") for c in classes}
        batches |= {t.get("batch") for t in section.get("teaching", []) if t["subjectId"] == subject}
        for batch in sorted(b for b in batches if b) or [""]:
            placed = sum(len(c["periods"]) for c in classes if c.get("batch", "") in ("", batch))
            if placed != needed:
                problem = {"kind": "hours", "who": code, "subject": subject,
                           "placed": placed, "needed": needed}
                problems.append({**problem, "batch": batch} if batch else problem)
    return problems


def types_and_limits(data):
    """({subjectId: theory|lab|activity}, {facultyId: {theory, lab}}) for the clash checker."""
    from timetable_builder.engine.scheduling.subject_placer import label  # steps 4-6 name a class by its label ("PHYL lab"), older data by its short name
    types = {}
    for s in data.get("subjects", []):
        for name in {s.get("short_name"), label(s)} - {None, ""}:
            types[name] = str(s.get("type", "")).lower().strip()
    types = {k: "lab" if "lab" in v else "activity" if "activity" in v else "theory" for k, v in types.items()}
    limits = {f["faculty_id"]: {k: f[col] for k, col in (("theory", "theory_hours"), ("lab", "lab_hours")) if isinstance(f.get(col), (int, float))}
              for f in data.get("faculty", [])}
    return types, limits
