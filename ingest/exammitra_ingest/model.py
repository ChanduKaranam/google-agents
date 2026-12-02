"""Build denormalized Firestore documents from parsed rows.

Deterministic document IDs so re-running the same file never duplicates.
Every doc carries source_file/source_sheet/source_row; loaded_at is stamped
by the loader."""

from __future__ import annotations

import re
from collections import defaultdict

from . import config


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")[:60]


def build_afternoon(af_rows, source_file):
    """→ sections/{code} + afternoon occupants per room."""
    sections = defaultdict(lambda: {"rooms": [], "total_students": 0})
    room_occ = defaultdict(list)
    for r in af_rows:
        if r["buffer"]:
            continue
        for sec, n in ((r["sec5"], r["n5"]), (r["sec3"], r["n3"])):
            if not sec:
                continue
            s = sections[sec]
            s["rooms"].append({"room": r["room"], "block": config.block_of(r["room"]),
                               "floor": config.floor_of(r["room"]), "students": n,
                               "floor_inferred": True})
            s["total_students"] += n
            s["source_row"] = r["row"]
            room_occ[r["room"]].append({"session": "Afternoon", "semester": int(sec[0]),
                                        "section_or_group": sec, "students": n})
    docs = {}
    for code, s in sections.items():
        docs[code] = {
            "semester": int(code[0]),
            "dept_code": re.match(r"^[35](CSE|AIML|ADS|DAS)", code).group(1),
            "session": "Afternoon", "start_time": "14:00", "end_time": "15:30",
            "rooms": sorted(s["rooms"], key=lambda x: config.room_sort_key(x["room"])),
            "total_students": s["total_students"],
            "source_file": source_file, "source_sheet": "Afternoon Session",
            "source_row": s.get("source_row", 0),
        }
    return docs, room_occ


def build_morning(mo_rows, source_file):
    """→ seating_groups/{sem_GROUP} + morning occupants per room."""
    groups = defaultdict(lambda: {"rooms": [], "total_students": 0, "display": ""})
    room_occ = defaultdict(list)
    for r in mo_rows:
        for g in r["groups"]:
            key = f"{g['semester']}_{g['group']}"
            gr = groups[key]
            gr["display"] = g["display"]
            gr["semester"] = g["semester"]
            gr["branch_group"] = g["group"]
            gr["rooms"].append({"room": r["room"], "block": config.block_of(r["room"]),
                                "floor": config.floor_of(r["room"]), "students": g["students"],
                                "floor_inferred": True})
            gr["total_students"] += g["students"]
            gr["source_row"] = r["row"]
            room_occ[r["room"]].append({"session": "Morning", "semester": g["semester"],
                                        "section_or_group": g["display"], "students": g["students"]})
    docs = {}
    for key, g in groups.items():
        rooms = sorted(g["rooms"], key=lambda x: config.room_sort_key(x["room"]))
        floors = sorted({x["floor"] for x in rooms})
        blocks = sorted({x["block"] for x in rooms})
        summary = (f"{' & '.join(blocks)}, {rooms[0]['room']}–{rooms[-1]['room']}, "
                   f"floors {floors[0]}–{floors[-1]}" if rooms else "")
        docs[key] = {
            "semester": g["semester"], "branch_group": g["branch_group"],
            "display": g["display"], "session": "Morning",
            "start_time": "10:00", "end_time": "11:30",
            "rooms": rooms, "total_students": g["total_students"],
            "block_floor_summary": summary,
            "source_file": source_file, "source_sheet": "Morning Session",
            "source_row": g.get("source_row", 0),
        }
    return docs, room_occ


def build_rooms(af_rows, occ_afternoon, occ_morning, source_file):
    rooms = {}
    all_rooms = {r["room"] for r in af_rows} | set(occ_morning.keys())
    for room in sorted(all_rooms):
        rooms[room] = {
            "block": config.block_of(room), "floor": config.floor_of(room),
            "floor_inferred": True,
            "is_buffer": room in config.BUFFER_ROOMS,
            "occupants": sorted(occ_morning.get(room, []) + occ_afternoon.get(room, []),
                                key=lambda o: (o["session"], str(o["section_or_group"]))),
            "source_file": source_file, "source_sheet": "both", "source_row": 0,
        }
    return rooms


def build_exam_papers(tt_rows, source_file):
    docs = {}
    for r in tt_rows:
        first_code = r["course_codes"][0] if r["course_codes"] else ""
        doc_id = (f"{r['semester']}_{slug(r['branch_group'])}_{r['date']}_"
                  f"{slug(r['course_name'])}_{slug(first_code)}")
        docs[doc_id] = {
            "semester": r["semester"], "branch_group": r["branch_group"],
            "branches": r["branches"], "date": r["date"], "day": r["day"],
            "start_time": r["start_time"], "end_time": r["end_time"],
            "mode": r["mode"], "slot_info": r["slot_info"],
            "course_codes": r["course_codes"], "course_name": r["course_name"],
            "note": r["note"],
            "source_file": source_file, "source_sheet": "exam_timetable_IA2.csv",
            "source_row": r["row"],
        }
    return docs


def build_faculty(fa_rows, source_file):
    docs = {}
    for r in fa_rows:
        doc_id = f"f-{slug(r['name'])}-{slug(r['department'])}"
        docs[doc_id] = {
            "name": r["name"], "name_normalized": r["name_normalized"],
            "designation": r["designation"], "department": r["department"],
            "is_hod": r["is_hod"], "is_director": r["is_director"],
            "pg_block": r["pg_block"],
            "source_file": source_file, "source_sheet": "SOET Department wise",
            "source_row": r["row"],
        }
    return docs


def build_departments():
    return {code: {"name": name, "aliases": aliases, "source_file": "static",
                   "source_sheet": "", "source_row": 0}
            for code, (name, aliases) in config.DEPARTMENTS.items()}


def build_aliases(section_docs, group_docs):
    """aliases/{normalized} → entity pointer, incl. typo-friendly variants."""
    docs = {}
    for code in section_docs:
        for v in config.section_alias_variants(code):
            docs[v] = {"entity_type": "section", "entity_key": code,
                       "source_file": "derived", "source_sheet": "", "source_row": 0}
    for key, g in group_docs.items():
        for v in {config.norm(g["display"]), config.norm(f"{g['semester']} {g['branch_group']}"),
                  config.norm(key)}:
            docs[v] = {"entity_type": "seating_group", "entity_key": key,
                       "source_file": "derived", "source_sheet": "", "source_row": 0}
    for alias, dept in config.BRANCH_ALIASES.items():
        docs[config.norm(alias)] = {"entity_type": "department", "entity_key": dept,
                                    "source_file": "derived", "source_sheet": "", "source_row": 0}
    return docs


def build_data_gaps():
    return {topic: {"topic": topic, "description": desc, "source_file": "static",
                    "source_sheet": "", "source_row": 0}
            for topic, desc in config.DATA_GAPS}


def build_exam():
    return {config.EXAM_ID: {
        "name": config.EXAM_NAME, "start_date": config.EXAM_START,
        "end_date": config.EXAM_END, "status": "published", "timezone": config.TZ,
        "source_file": "static", "source_sheet": "", "source_row": 0,
    }}
