"""Home classrooms (TB-08a): which classrooms exist, and which one is each section's home.

A section's home is a classroom with seats for it. A room of the section's own department comes first, then a room
with no department, then another department's room; among those the smallest room that is known to fit, then a room
with unknown seats. No two sections share a home. No AI, no I/O.
"""


def _is_classroom(row):
    return "lab" not in str(row.get("type", "")).lower()


def classrooms(data):
    """[{room, department, seats}] for every room that is not a lab, in the order given."""
    return [{"room": r.get("room"), "department": r.get("department"), "seats": r.get("seats")}
            for r in data.get("rooms", []) if _is_classroom(r)]


def fits(room, students):
    """A room with unknown seats is taken to fit; the placer notes it."""
    seats = room["seats"]
    return not isinstance(seats, (int, float)) or seats >= (students or 0)


def rank(room, section):
    """Sort key: own department, then open rooms, then other departments; then known seats ascending, unknown last; then name."""
    department = room["department"]
    own = department and str(department).casefold() == str(section.get("programme")).casefold()
    seats = room["seats"]
    known = isinstance(seats, (int, float))
    return (0 if own else 1 if not department else 2, not known, seats if known else 0, str(room["room"]))


def home_rooms(data, sections=None, taken=(), busy=(), timetable=None):
    """({section: room}, [problem]). `taken` rooms are not offered. Bigger sections choose first. `busy` {(room, day, period)} is when
    other saved branches use a room: one that is free at every theory class of the section (`timetable`) comes first."""
    def used(room, code):
        return sum((room, c["day"], p) in busy for c in ((timetable or {}).get(code) or {}).get("classes", []) if c.get("type") not in ("lab", "activity")
                   for p in c["periods"]) if busy else 0
    free = [r for r in classrooms(data) if r["room"] not in set(taken)]
    homes, problems = {}, []
    wanted = [s for s in data.get("sections", []) if sections is None or s["section"] in sections]
    for section in sorted(wanted, key=lambda s: (-(s.get("students") or 0), s["section"])):
        options = sorted((r for r in free if fits(r, section.get("students"))), key=lambda r: (used(r["room"], section["section"]), rank(r, section)))
        if not options:
            problems.append({"code": "no_home", "section": section["section"],
                             "reason": f"no free classroom has seats for {section.get('students')} students"})
            continue
        homes[section["section"]] = options[0]["room"]
        free = [r for r in free if r is not options[0]]
    return dict(sorted(homes.items())), problems
