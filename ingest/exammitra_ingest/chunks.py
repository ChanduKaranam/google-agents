"""Plain-language knowledge chunks for RAG, one per entity, aliases baked in.
Embedding (Vertex, 768-dim, RETRIEVAL_DOCUMENT) happens in the loader and only
when the content hash changes."""

from __future__ import annotations

import hashlib

from . import config
from .model import slug


def _h(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _room_list(rooms):
    return ", ".join(f"{r['room']} ({r['students']} students)" for r in rooms)


def build_chunks(sections, groups, rooms, papers, faculty, gaps):
    chunks = {}

    def add(kind, key, title, content, meta=None):
        cid = f"{kind}-{slug(key)}"
        chunks[cid] = {"title": title, "content": content,
                       "metadata": {"kind": kind, "key": key, **(meta or {})},
                       "content_hash": _h(content)}

    for code, s in sections.items():
        aliases = " / ".join(sorted({code, code.lower(), f"{code[0]} {code[1:]}"}))
        add("section", code, f"Section {code} exam seating",
            f"Section {code} (semester {s['semester']}, {s['dept_code']}) writes IA2 in the "
            f"{s['session']} session, {s['start_time']}–{s['end_time']}. Rooms: {_room_list(s['rooms'])}. "
            f"Total {s['total_students']} students. Also written as: {aliases}.",
            {"semester": s["semester"], "dept": s["dept_code"]})

    for key, g in groups.items():
        add("seating_group", key, f"{g['display']} exam seating",
            f"{g['display']} writes IA2 in the {g['session']} session, {g['start_time']}–{g['end_time']}. "
            f"{g['block_floor_summary']}. {len(g['rooms'])} rooms: {_room_list(g['rooms'])}. "
            f"Total {g['total_students']} students.",
            {"semester": g["semester"], "group": g["branch_group"]})

    for room, r in rooms.items():
        occ = "; ".join(f"{o['session']}: {o['section_or_group']} ({o['students']})"
                        for o in r["occupants"]) or "no allocations"
        buf = " This room is a buffer room." if r.get("is_buffer") else ""
        add("room", room, f"Room {room}",
            f"Room {room} is in {r['block']}, floor {r['floor']}. Occupants during IA2: {occ}.{buf}")

    for pid, p in papers.items():
        add("exam_paper", pid, f"{p['course_name']} ({p['date']})",
            f"Semester {p['semester']} {p['branch_group']} ({'/'.join(p['branches'])}): "
            f"{p['course_name']} [{'/'.join(p['course_codes'])}] on {p['date']} ({p['day']}), "
            f"{p['start_time']}–{p['end_time']}, mode {p['mode']}."
            + (f" Slots: {p['slot_info']}." if p["slot_info"] else "")
            + (f" Note: {p['note']}." if p["note"] else ""),
            {"semester": p["semester"], "date": p["date"], "mode": p["mode"]})

    # one chunk per semester summarising its timetable
    for sem in (1, 3, 5):
        rows = sorted((p for p in papers.values() if p["semester"] == sem),
                      key=lambda p: (p["date"], p["start_time"]))
        lines = [f"{p['date']} {p['start_time']}–{p['end_time']} {p['branch_group']}: "
                 f"{p['course_name']} ({p['mode']})" for p in rows]
        add("timetable", f"sem{sem}", f"Semester {sem} IA2 timetable",
            f"Semester {sem} IA2 exams 7–15 Dec 2026: " + "; ".join(lines))

    # one chunk per department's faculty list (names + designations only)
    by_dept = {}
    for f in faculty.values():
        by_dept.setdefault(f["department"], []).append(f)
    for dept, people in by_dept.items():
        names = "; ".join(f"{p['name']} ({p['designation']})" for p in
                          sorted(people, key=lambda x: x["name"]))
        add("faculty_dept", dept, f"{dept} faculty",
            f"Faculty of {dept} ({len(people)} members): {names}. "
            f"No contact details are stored.")

    for topic, g in gaps.items():
        add("data_gap", topic, f"Data gap: {topic}", g["description"])

    return chunks
