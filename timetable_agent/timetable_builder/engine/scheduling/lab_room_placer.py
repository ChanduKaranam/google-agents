"""Lab rooms: each lab class split into batches (B1, B2 ...), each batch in its own room from that lab's rooms.

How many batches: the section's students over the seats of that lab's rooms (the smallest known), at least 1; when no
seats are known, the section's "Lab batches" (2 if not set). Like the college's own timetable, the batches do the same
lab at the same time, each in its own room; when a lab has no free room for a batch, the batches of a section can swap
two labs instead (B1 lab X while B2 does lab Y, and the other way round in Y's slot), so each batch still gets each lab
its periods a week. A room is never given to two classes at the same time (the sections' own classrooms count as taken
while their theory classes are on). A section keeps the rooms it had for that lab before when they are free.

  LabRooms: the rooms of every lab and when each is taken, used by subject_placer while it places the labs (step 4).
  swap_batches(sections, timetable, rooms): the swaps above, for the batches left without a room.
  place_lab_rooms(...): rooms for labs that have none yet (after a move) and the problems left; theory in its classroom.

A program, not the AI: the same input always gives the same rooms. No I/O.
"""
import math


def _seats(rooms, names):
    known = [rooms[n]["seats"] for n in names if isinstance((rooms.get(n) or {}).get("seats"), (int, float)) and rooms[n]["seats"] > 0]
    return min(known) if known else None


def batch_count(section, seats):
    """The batches of one section for a lab whose rooms seat `seats` (None: not known)."""
    if seats:
        return max(1, math.ceil((section.get("students") or 0) / seats))
    return int(section.get("lab_batches") or 2)


def batch_names(count):
    return [f"B{i}" for i in range(1, count + 1)] if count > 1 else [""]


ELSEWHERE = "another saved timetable"


class LabRooms:
    """The rooms of each lab ({(programme, lab subject name), casefold: [room names]}) and who has each room when.
    `busy`: {(room, day, period)} that other saved branches and years already use."""

    def __init__(self, data, lab_rooms, busy=()):
        self.rooms = {str(r.get("room")): r for r in data.get("rooms") or []}
        self.lab_rooms, self.busy, self.kept = lab_rooms, {slot: ELSEWHERE for slot in busy}, {}
        labs = {}
        for (_, lab), names in lab_rooms.items():
            for n in names:
                labs.setdefault(n, set()).add(lab)
        self.shared = {n: len(found) for n, found in labs.items()}  # how many labs a room is listed for

    def names(self, section, subject):
        return self.lab_rooms.get((str(section.get("programme") or "").casefold(), str(subject).casefold())) or []

    def need(self, section, subject):
        """A section can say its batches for one lab (`lab_batches_of`, {lab name casefold: count}: a timetable read back
        from the database keeps the batches each lab had); else the lab's seats decide."""
        own = (section.get("lab_batches_of") or {}).get(str(subject).casefold())
        return int(own) if own else batch_count(section, _seats(self.rooms, self.names(section, subject)))

    def free(self, section, subject, day, periods):
        """The lab's rooms free then: the ones this section had for it before first, then rooms only this lab uses before
        rooms other labs share (so a lab with few rooms of its own still finds one)."""
        names = self.names(section, subject)
        before = [n for n in self.kept.get((section["section"], str(subject)), []) if n in names]
        rest = sorted((n for n in names if n not in before), key=lambda n: self.shared.get(n, 1))  # stable: file order kept
        return [n for n in before + rest if all((n, day, p) not in self.busy for p in periods)]

    def shortfall(self, section, subject, day, periods):
        """Batches that would get no room then (0 for a lab with no rooms named: no time is better than another)."""
        if not self.names(section, subject):
            return 0
        return max(0, self.need(section, subject) - len(self.free(section, subject, day, periods)))

    def book(self, section, subject, day, periods, name):
        self.busy.update({(name, day, p): section["section"] for p in periods})
        mine = self.kept.setdefault((section["section"], str(subject)), [])
        if name not in mine:
            mine.append(name)

    def release(self, day, periods, name):
        for p in periods:
            self.busy.pop((name, day, p), None)

    def take(self, section, subject, day, periods):
        """Rooms for the batches of one lab class: [{"roomId", "batch"}], as many as are free (B1 first)."""
        need = self.need(section, subject)
        got = self.free(section, subject, day, periods)[:need]
        for n in got:
            self.book(section, subject, day, periods, n)
        return [{"roomId": n, "batch": b} for n, b in zip(got, batch_names(need))]


def missing_batches(c):
    """The batches of a lab class with no room: [] when every batch has one (or its lab has no rooms named)."""
    if c.get("type") != "lab" or not c.get("batches"):
        return []
    if c.get("batch"):
        return [] if c["rooms"] else [c["batch"]]
    have = {r.get("batch") or "" for r in c["rooms"]}
    return [b for b in batch_names(c["batches"]) if b not in have]


def _split(c, batches):
    """One class per batch, each with its own room (if it had one)."""
    return [{**c, "batch": b, "rooms": [r for r in c["rooms"] if (r.get("batch") or "") == b]} for b in batches]


def swap_batches(sections, timetable, rooms):
    """For each lab class with a batch left out, find another lab of that section to swap with: at X's time the batch does
    lab Y (in a free Y room), at Y's time it does lab X (in a free X room). Both labs then go by batch. Changes `timetable`;
    returns how many batches were given a room this way."""
    done = 0
    for section in sections:
        classes = (timetable.get(section["section"]) or {}).get("classes", [])
        for x in [c for c in classes if missing_batches(c) and not c.get("batch")]:
            swapped = False
            for b in missing_batches(x):
                for y in [c for c in classes if c.get("type") == "lab" and not c.get("batch") and c is not x
                          and c["subjectId"] != x["subjectId"] and c.get("batches") == x.get("batches")]:
                    y_room = next((r["roomId"] for r in y["rooms"] if (r.get("batch") or "") == b), None)
                    if y_room is None:
                        continue
                    for_y = rooms.free(section, y["subjectId"], x["day"], x["periods"])
                    rooms.release(y["day"], y["periods"], y_room)
                    for_x = rooms.free(section, x["subjectId"], y["day"], y["periods"])
                    if not for_y or not for_x:
                        rooms.book(section, y["subjectId"], y["day"], y["periods"], y_room)
                        continue
                    rooms.book(section, y["subjectId"], x["day"], x["periods"], for_y[0])
                    rooms.book(section, x["subjectId"], y["day"], y["periods"], for_x[0])
                    names = batch_names(x["batches"])
                    xs, ys = _split(x, names), _split(y, names)
                    for one in ys:  # at Y's time, batch b does X; at X's time, batch b does Y
                        if one["batch"] == b:
                            one.update({k: x.get(k) for k in ("subjectId", "name", "code")})
                            one["rooms"] = [{"roomId": for_x[0], "batch": b}]
                    for one in xs:
                        if one["batch"] == b:
                            one.update({k: y.get(k) for k in ("subjectId", "name", "code")})
                            one["rooms"] = [{"roomId": for_y[0], "batch": b}]
                    classes[:] = [c for c in classes if c is not x and c is not y] + xs + ys
                    done += 1
                    swapped = True
                    break
                if swapped:
                    break  # x was split: its other missing batches stay as they are
    return done


def _free_times(data, timetable, rooms, section, problem, most=3):
    """Up to `most` times ("Wed P3–P4") when the section has no class and every batch of the lab would have a free room."""
    from timetable_builder.engine.scheduling.week import period_blocks
    grid = [r for r in data.get("time_grid") or [] if str(r.get("year") or "") == str(section.get("year"))]
    taken = {(c["day"], n) for c in (timetable.get(problem["section"]) or {}).get("classes", []) for n in c["periods"]}
    out = []
    for b in period_blocks(grid, len(problem["periods"])):
        if any((b["day"], n) in taken for n in b["periods"]):
            continue
        if len(rooms.free(section, problem["subject"], b["day"], b["periods"])) >= problem["need"]:
            out.append(f"{b['day']} P{b['periods'][0]}" + (f"–P{b['periods'][-1]}" if len(b["periods"]) > 1 else ""))
            if len(out) == most:
                break
    return out


def _theory_rooms(c, code, homes):
    """A theory class's rooms: its own when it keeps them (`own_rooms`: a timetable read back from the database, where a
    section may move between classrooms in the week), else its section's classroom."""
    if c.get("own_rooms") and c.get("rooms"):
        return [{"roomId": r["roomId"]} for r in c["rooms"]]
    return [{"roomId": homes[code]}] if code in homes else []


def _other_classrooms(data, timetable, homes, busy, sections):
    """{id(class): its room}: for each theory class whose section's classroom another saved timetable has at that time, the smallest
    classroom that is free then and has seats for them. None is free: it is left out, and the clash is shown."""
    from timetable_builder.engine.scheduling.room_model import classrooms, fits, rank
    every, out = classrooms(data), {}
    for code, mine in timetable.items():
        section = sections.get(code) or {"section": code}
        options = None
        for c in mine["classes"]:
            if c.get("type") in ("lab", "activity") or c.get("own_rooms") or code not in homes or not any(
                    busy.get((homes[code], c["day"], p)) == ELSEWHERE for p in c["periods"]):
                continue
            options = options or sorted((r for r in every if fits(r, section.get("students"))), key=lambda r: rank(r, section))
            room = next((r["room"] for r in options if not any((r["room"], c["day"], p) in busy for p in c["periods"])), None)
            if room:
                busy.update({(room, c["day"], p): code for p in c["periods"]})
                out[id(c)] = [{"roomId": room}]
    return out


def place_lab_rooms(data, timetable, lab_rooms, homes=None, busy=(), keep=False):
    """(timetable with lab rooms, [problem]). `lab_rooms` is {(programme, lab subject name), casefold: [room names]} as the
    rooms step approved them; `homes` is {section: own classroom}. A lab that already has free rooms (step 4 gave them)
    keeps them; one that has none, or whose rooms are now taken (it was moved), gets free ones. Theory classes are given
    their section's classroom; when another saved branch has that room then (`busy`, {(room, day, period)}), another classroom free at
    that time. `keep`: an opened timetable, whose given rooms stay as they were saved even then (the clash is shown). Each problem: {"code": "lab_rooms_short" | "lab_without_rooms", section, subject, day,
    periods, need, got}."""
    homes = homes or {}
    rooms = LabRooms(data, lab_rooms, busy)
    sections = {s["section"]: s for s in data.get("sections") or []}
    for code, mine in timetable.items():  # the classrooms first: a theory class is in its section's own room
        for c in mine["classes"]:
            if c.get("type") != "lab":
                for room in _theory_rooms(c, code, homes):
                    rooms.busy.update({(room["roomId"], c["day"], p): code for p in c["periods"] if (room["roomId"], c["day"], p) not in busy})
    elsewhere = _other_classrooms(data, timetable, homes, rooms.busy, sections) if busy else {}
    labs = sorted(((code, c) for code, mine in timetable.items() for c in mine["classes"] if c.get("type") == "lab"),
                  key=lambda x: (x[0], x[1]["day"], x[1]["start"]))
    placed, problems = {}, []
    for code, c in labs:  # rooms step 4 gave, still free, are kept
        section = sections.get(code) or {"section": code}
        # batches of one section at the same time may each list all the rooms they share, without saying who sits where
        ours = {None, code} if c.get("batch") and len(c.get("rooms") or []) > 1 and not any(r.get("batch") for r in c["rooms"]) else {None}
        ours |= {ELSEWHERE} if keep else set()
        if c.get("rooms") and all(rooms.busy.get((r["roomId"], c["day"], p)) in ours for r in c["rooms"] for p in c["periods"]):
            for r in c["rooms"]:
                rooms.book(section, c["subjectId"], c["day"], c["periods"], r["roomId"])
            placed[id(c)] = list(c["rooms"])
    for code, c in labs:
        section = sections.get(code) or {"section": code}
        names = [c["batch"]] if c.get("batch") else batch_names(rooms.need(section, c["subjectId"]))
        problem = {"section": code, "subject": c["subjectId"], "day": c["day"], "periods": c["periods"], "need": len(names)}
        if not rooms.names(section, c["subjectId"]):
            if not placed.get(id(c)):  # rooms given before (and still free) are kept
                problems.append({**problem, "code": "lab_without_rooms", "got": 0})
                placed[id(c)] = []
            continue
        mine = placed.setdefault(id(c), [])
        have = {r.get("batch") or "" for r in mine}
        missing = [b for b in names if b not in have]
        if names != [""]:  # rooms listed without saying whose they are (the college's own list) each serve one batch
            missing = missing[sum(1 for r in mine if not r.get("batch")):]
        for n, b in zip(rooms.free(section, c["subjectId"], c["day"], c["periods"]), missing):
            rooms.book(section, c["subjectId"], c["day"], c["periods"], n)
            mine.append({"roomId": n, "batch": b})
        if len(mine) < len(names):
            problems.append({**problem, "code": "lab_rooms_short", "got": len(mine)})
    for p in problems:  # where the class could go instead: a free time of the section with a room for every batch
        p["free_times"] = _free_times(data, timetable, rooms, sections.get(p["section"]) or {"section": p["section"]}, p) \
            if p["code"] == "lab_rooms_short" else []
    out = {}
    for code, mine in timetable.items():
        out[code] = {**mine, "classes": [
            {**c, "rooms": sorted(({k: v for k, v in r.items() if k != "batch" or v} for r in placed.get(id(c), [])),
                                  key=lambda r: r.get("batch") or "")}
            if c.get("type") == "lab" else {**c, "rooms": elsewhere.get(id(c)) or _theory_rooms(c, code, homes)}
            for c in mine["classes"]]}
    return out, problems
