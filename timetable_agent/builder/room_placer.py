"""Give every theory class a classroom (TB-08b).

Each section has a home classroom (room_model.home_rooms) and its theory classes use it. When the home room is not free,
or the section has none because there are fewer classrooms than sections, the class takes another free classroom with
enough seats. Activities (library, sports) and lab classes are left as they are. Times and teachers never change.

  place_rooms(data, timetable, sections=None) -> {"sections", "homes", "unplaced", "notes", "problems", "ok"}

`timetable` is {section: {"classes", "teaching"}} (from place_theory). `sections` names the sections to give rooms
(default all); the others stay as they are and their rooms count as busy. The clash checker runs over the whole result.

ponytail: classes are handled in time order and a class that finds no room is simply reported; no moving of other
classes to make space, and floors are ignored (the data has no floor column).
"""
import copy

from builder.checker import check
from builder.lab_model import _DAYS
from builder.room_model import classrooms, fits, home_rooms, rank
from builder.theory_placer import types_and_limits


def _overlap(a, b):
    return a[0] == b[0] and a[1] < b[2] and b[1] < a[2]


def place_rooms(data, timetable, sections=None):
    """Give the theory classes of the named sections a classroom; see the module text."""
    timetable = copy.deepcopy(timetable)
    named = [code for code in sorted(timetable) if sections is None or code in sections]
    types, limits = types_and_limits(data)
    students = {s["section"]: s for s in data.get("sections", [])}
    busy = {}
    for code, section in timetable.items():
        for item in section["classes"]:
            for r in item.get("rooms", []):
                busy.setdefault(r["roomId"], []).append((item["day"], item["start"], item["end"]))
    taken = {r["roomId"] for code, s in timetable.items() if code not in named for c in s["classes"] for r in c.get("rooms", [])}
    homes, problems = home_rooms(data, sections=named, taken=taken)
    notes = [{"code": p["code"], "section": p["section"], "reason": p["reason"]} for p in problems]
    pool = classrooms(data)
    todo = sorted(((code, c) for code in named for c in timetable[code]["classes"]
                   if types.get(c["subjectId"]) == "theory" and not c.get("rooms")),
                  key=lambda x: (_DAYS.index(x[1]["day"]), x[1]["start"], x[0], x[1]["subjectId"]))
    unplaced, used_unknown = [], set()
    for code, item in todo:
        section, when = students.get(code, {"section": code}), (item["day"], item["start"], item["end"])
        free = lambda r: not any(_overlap(when, other) for other in busy.get(r["room"], ()))
        home = next((r for r in pool if r["room"] == homes.get(code)), None)
        choice = home if home and free(home) else next(iter(sorted(
            (r for r in pool if free(r) and fits(r, section.get("students"))), key=lambda r: rank(r, section))), None)
        if choice is None:
            unplaced.append({"section": code, "subject": item["subjectId"], "day": item["day"], "start": item["start"], "reason_code": "no_room",
                             "reason": f"no classroom with seats for {section.get('students')} students is free then"})
            continue
        busy.setdefault(choice["room"], []).append(when)
        item["rooms"] = [{"batch": "", "roomId": choice["room"]}]
        if not isinstance(choice["seats"], (int, float)) and choice["room"] not in used_unknown:
            used_unknown.add(choice["room"])
            notes.append({"code": "unknown_seats", "room": choice["room"], "reason": "the room's seats are not in the data, so it is taken to fit"})
    result = {code: timetable[code] for code in named}
    return {"sections": result, "homes": homes, "unplaced": unplaced, "notes": notes,
            "problems": check(timetable, types, limits), "ok": not unplaced and not check(timetable, types, limits)}
