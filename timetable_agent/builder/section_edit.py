"""Change one class, or redo whole sections, without touching the rest (TB-11c).

  move_class(data, timetable, section, subject, from_day, from_start, to_day, to_start, approved=())
  redo_sections(data, timetable, sections, approved=())
  affected_sections(timetable, sections)

Both change a copy and return it, checked by the clash checker; the input is never changed. A change to an approved
section sets `asks_first`: the caller must get the coordinator's yes before it keeps the result.
"""
import copy

from builder.checker import check
from builder.fix_moves import add_rooms, rooms_on
from builder.fix_options import _flags
from builder.lab_model import norm_time, period_blocks
from builder.lab_placer import place_labs
from builder.room_placer import place_rooms
from builder.theory_placer import place_theory, types_and_limits


def _error(message):
    return {"ok": False, "error": message}


def _asks(sections, approved):
    hit = sorted(set(sections) & set(approved))
    return bool(hit), (f"changes classes of approved section {', '.join(hit)}" if hit else "")


def _new_problems(data, before, after):
    types, limits = types_and_limits(data)
    old = [repr(p) for p in check(before, types, limits)]
    new = [p for p in check(after, types, limits) if repr(p) not in old]
    flags = _flags(data, after) - _flags(data, before)
    return new, flags


def move_class(data, timetable, section, subject, from_day, from_start, to_day, to_start, approved=()):
    """Move one class to another block of the time grid. Theory gets a room again; a lab keeps its rooms and teachers."""
    if section not in timetable:
        return _error(f"there is no section {section}")
    start = norm_time(from_start)
    item = next((c for c in timetable[section]["classes"] if (c["subjectId"], c["day"], c["start"]) == (subject, from_day, start)), None)
    if item is None:
        return _error(f"{section} has no {subject} class on {from_day} at {start}")
    year = next((s["year"] for s in data["sections"] if s["section"] == section), None)
    blocks = period_blocks([r for r in data["time_grid"] if r.get("year") == year], len(item["periods"]))
    block = next((b for b in blocks if (b["day"], b["start"]) == (to_day, norm_time(to_start))), None)
    if block is None:
        return _error(f"{to_day} {norm_time(to_start)} is not a block of {len(item['periods'])} periods in the time grid")
    after = copy.deepcopy(timetable)
    moved = next(c for c in after[section]["classes"] if (c["subjectId"], c["day"], c["start"]) == (subject, from_day, start))
    moved.update(day=block["day"], periods=block["periods"], start=block["start"], end=block["end"])
    types, _ = types_and_limits(data)
    if types.get(subject) == "theory" and rooms_on(data, timetable):
        moved["rooms"] = []
        after = add_rooms(data, after, [section])
        if after is None:
            return _error(f"no classroom is free on {to_day} at {block['start']}")
    new, flags = _new_problems(data, timetable, after)
    if new:
        return _error(f"it would clash: {new[0]['kind']} for {new[0].get('who')} on {new[0].get('day')} at {new[0].get('start')}")
    if flags:
        return _error(f"it would put a teacher over a limit: {sorted(flags)[0][0]}")
    asks, why = _asks([section], approved)
    return {"ok": True, "timetable": after, "asks_first": asks, "why_ask": why,
            "summary": f"move {subject} of {section} from {from_day} {start} to {to_day} {block['start']}"}


def redo_sections(data, timetable, sections, approved=()):
    """Take the named sections out and place them again (labs, theory, then rooms if rooms were given). Others stay as they are."""
    named = list(sections)
    unknown = [s for s in named if s not in timetable]
    if unknown:
        return _error(f"there is no section {', '.join(unknown)}")
    others = {code: s for code, s in timetable.items() if code not in named}
    labs = place_labs(data, sections=named, fixed=others)
    lab_part = {code: labs["sections"].get(code, {"classes": [], "teaching": []}) for code in named}
    theory = place_theory(data, sections=named, fixed={**others, **lab_part})
    result, unplaced = {**others, **theory["sections"]}, labs["unplaced"] + theory["unplaced"]
    if rooms_on(data, timetable):
        rooms = place_rooms(data, result, sections=named)
        result, unplaced = {**result, **rooms["sections"]}, unplaced + rooms["unplaced"]
    types, limits = types_and_limits(data)
    asks, why = _asks(named, approved)
    return {"ok": True, "timetable": dict(sorted(result.items())), "unplaced": unplaced, "problems": check(result, types, limits),
            "asks_first": asks, "why_ask": why}


def affected_sections(timetable, sections):
    """{other section: [shared teachers]} for every section that shares a teacher with the named ones: the ones a redo may disturb."""
    named = set(sections)
    mine = {t["facultyId"] for code in named for t in timetable[code]["teaching"]}
    found = {code: sorted(mine & {t["facultyId"] for t in s["teaching"]}) for code, s in timetable.items() if code not in named}
    return {code: shared for code, shared in sorted(found.items()) if shared}
