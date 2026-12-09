"""Place the labs of a programme into the week (TB-06b, 06c).

For each lab session of each section the placer picks a block of consecutive periods, a free room for each batch, and
a teacher for each batch. Batches run at the same time when there are enough free rooms and teachers, otherwise one
after another. A program does this, not the AI, and the same input always gives the same timetable.

The result uses the shape the clash checker and Firestore already use, and is checked by the clash checker before the
placer says `ok`. What could not be placed comes back in `unplaced`, each with a reason code, a reason in words, and how
many blocks each kind of trouble ruled out, so the agent can explain it and TB-09 can offer options.

  place_labs(data, sections=None, fixed=None, windows=None) -> {"sections", "unplaced", "problems", "ok"}

`sections` names the sections to place (default all). `fixed` is an earlier timetable in the same shape: its classes are
kept, count as busy, and are never changed (a section named in `sections` is replaced). `windows` ([(start, end)]) limits
the times a lab block may use.
"""
from collections import Counter

from builder.checker import check
from builder.lab_model import _DAYS, build_groups, period_blocks

_REASONS = {
    "no_block": "no block of {block} periods fits the time grid{window}",
    "no_teacher": "nobody is listed as able to teach this lab",
    "teacher_limit": "every teacher who can take this lab is at their weekly lab-hours limit",
    "no_room": "no suitable lab room is free in any block",
    "teacher_busy": "the teachers who can take this lab are busy in every block",
    "teacher_day": "the teachers who can take this lab would go over their daily limit in every block",
    "no_time": "the batch is already in another class in every block",
}


def _overlap(a, b):
    return a[0] == b[0] and a[1] < b[2] and b[1] < a[2]


class _State:
    def __init__(self, data, fixed, replace):
        self.busy, self.hours, self.assigned, self.days, self.day_hours = {}, Counter(), {}, {}, Counter()
        self.out = {}
        self.limits = {f["faculty_id"]: f.get("lab_hours") for f in data.get("faculty", [])}
        self.per_day = {f["faculty_id"]: f["max_hours_per_day"] for f in data.get("faculty", []) if isinstance(f.get("max_hours_per_day"), (int, float))}
        lab_ids = {s.get("short_name") for s in data.get("subjects", []) if "lab" in str(s.get("type", "")).lower()}
        for code, section in (fixed or {}).items():
            if code in replace:
                continue
            for item in section.get("classes", []):
                when = (item["day"], item["start"], item["end"])
                batch = item.get("batch") or ""
                self._book(("b", code, batch), when)
                for room in item.get("rooms", []):
                    self._book(("r", room["roomId"]), when)
                for teaching in section.get("teaching", []):
                    mine = teaching["batch"] in ("", batch) or not batch
                    if teaching["subjectId"] == item["subjectId"] and mine:
                        self._book(("t", teaching["facultyId"]), when)
                        self.day_hours[teaching["facultyId"], item["day"]] += len(item["periods"])
                        if item["subjectId"] in lab_ids:
                            self.hours[teaching["facultyId"]] += len(item["periods"])
                self.days.setdefault(code, Counter())[item["day"]] += 1
            for teaching in section.get("teaching", []):
                self.assigned[code, teaching["subjectId"], teaching["batch"]] = teaching["facultyId"]

    def _book(self, key, when):
        self.busy.setdefault(key, []).append(when)

    def free(self, key, block):
        when = (block["day"], block["start"], block["end"])
        return not any(_overlap(when, other) for other in self.busy.get(key, ()))

    def batch_free(self, section, batch, block):
        return self.free(("b", section, batch), block) and self.free(("b", section, ""), block)

    def room_for(self, group, block, taken):
        pool = [r for r in group["rooms"] if r not in taken and self.free(("r", r), block)
                and group["seats"].get(r, group["batch_size"]) >= group["batch_size"]]
        return min(pool, key=lambda r: (len(self.busy.get(("r", r), ())), group["rooms"].index(r)), default=None)

    def day_ok(self, teacher, block):
        """Would this block keep the teacher within their hours for the day?"""
        limit = self.per_day.get(teacher)
        return limit is None or self.day_hours[teacher, block["day"]] + len(block["periods"]) <= limit

    def teacher_for(self, group, batch, block, taken):
        """(teacher, None) or (None, why not). A batch keeps one teacher for the whole week."""
        key = (group["section"], group["subject"], batch)
        need = group["sessions"] * group["block"]
        if key in self.assigned:
            teacher = self.assigned[key]
            if teacher in taken or not self.free(("t", teacher), block):
                return None, "teacher_busy"
            return (teacher, None) if self.day_ok(teacher, block) else (None, "teacher_day")
        if not group["teachers"]:
            return None, "no_teacher"
        able = [t for t in group["teachers"] if self.limits.get(t) is None or self.hours[t] + need <= self.limits[t]]
        if not able:
            return None, "teacher_limit"
        free = [t for t in able if t not in taken and self.free(("t", t), block)]
        if not free:
            return None, "teacher_busy"
        free = [t for t in free if self.day_ok(t, block)]
        if not free:
            return None, "teacher_day"
        return min(free, key=lambda t: (-(((self.limits.get(t) or 10 ** 6)) - self.hours[t]), t)), None

    def assign(self, group, batches, block):
        """({batch: (room, teacher)}, None) for these batches at this block, or (None, why not)."""
        rooms, teachers, chosen = set(), set(), {}
        for batch in batches:
            if not self.batch_free(group["section"], batch, block):
                return None, "no_time"
            room = self.room_for(group, block, rooms)
            if room is None:
                return None, "no_room"
            teacher, why = self.teacher_for(group, batch, block, teachers)
            if teacher is None:
                return None, why
            rooms.add(room)
            teachers.add(teacher)
            chosen[batch] = (room, teacher)
        return chosen, None

    def commit(self, group, batches, block, chosen, together):
        when = (block["day"], block["start"], block["end"])
        section = self.out.setdefault(group["section"], {"classes": [], "teaching": []})
        for batch, (room, teacher) in chosen.items():
            key = (group["section"], group["subject"], batch)
            if key not in self.assigned:
                self.assigned[key] = teacher
                self.hours[teacher] += group["sessions"] * group["block"]
                section["teaching"].append({"subjectId": group["subject"], "batch": batch, "facultyId": teacher})
            self._book(("b", group["section"], batch), when)
            self._book(("r", room), when)
            self._book(("t", teacher), when)
            self.day_hours[teacher, block["day"]] += len(block["periods"])
        item = {"day": block["day"], "periods": block["periods"], "start": block["start"], "end": block["end"],
                "subjectId": group["subject"], "rooms": [{"batch": b, "roomId": chosen[b][0]} for b in batches]}
        if not together and batches[0]:
            item["batch"] = batches[0]
        section["classes"].append(item)
        self.days.setdefault(group["section"], Counter())[block["day"]] += 1


def _try(state, group, batches, blocks, together):
    """Place `batches` of `group` in the first block that works. Returns None when placed, else the failure counts."""
    counts, whys = Counter(), []
    ordered = sorted(enumerate(blocks), key=lambda ib: (state.days.get(group["section"], Counter())[ib[1]["day"]], ib[0]))
    for _, block in ordered:
        chosen, why = state.assign(group, batches, block)
        if chosen is not None:
            state.commit(group, batches, block, chosen, together)
            return None
        counts[why] += 1
        whys.append(why)
    return counts


def _unplaced(group, batch, counts, blocks, windows):
    if not blocks:
        code = "no_block"
    elif {"no_teacher", "teacher_limit"} & set(counts) and len(counts) == 1:
        code = next(iter(counts))
    else:
        code = max(counts, key=lambda c: (counts[c], c in ("no_room", "no_teacher", "teacher_limit")))
    window = f" inside {windows}" if windows else ""
    return {"section": group["section"], "subject": group["subject"], "batch": batch or None, "session": group["session"],
            "reason_code": code, "reason": _REASONS[code].format(block=group["block"], window=window),
            "blocked_by": {"section": counts["no_time"], "room": counts["no_room"],
                           "teacher": counts["no_teacher"] + counts["teacher_limit"] + counts["teacher_busy"] + counts["teacher_day"]}}


def _run(data, groups, fixed, replace, grids, windows):
    state, unplaced = _State(data, fixed, replace), []
    for group in groups:
        blocks = grids(group["year"], group["block"])
        batches = group["batches"]
        left = None
        if len(batches) > 1:
            left = _try(state, group, batches, blocks, together=True)
            if left is None:
                continue
        for batch in batches:
            counts = _try(state, group, [batch], blocks, together=False)
            if counts is not None:
                unplaced.append(_unplaced(group, batch, counts, blocks, windows))
    return state, unplaced


def place_labs(data, sections=None, fixed=None, windows=None):
    """Place the labs; see the module text.

    ponytail: one greedy pass in section order, with no backtracking and no hardest-first ordering. On 540 made-up
    cases (up to 9 sections, 1 to 3 rooms a lab, tight and loose teacher hours) neither retrying with failed groups
    first nor any ordering changed the result; revisit if real data leaves labs unplaced that a smarter search could place.
    """
    groups, model_problems = build_groups(data, sections, windows)
    replace = set(sections) if sections is not None else {s["section"] for s in data.get("sections", [])}
    cache, years = {}, {}
    for row in data.get("time_grid", []):
        years.setdefault(row.get("year"), []).append(row)

    def grids(year, size):
        if (year, size) not in cache:
            cache[year, size] = period_blocks(years.get(year, []), size, windows)
        return cache[year, size]

    state, unplaced = _run(data, groups, fixed, replace, grids, windows)
    unplaced = [{"section": p["section"], "subject": p["subject"], "batch": None, "session": None, "reason_code": p["code"],
                 "reason": p["reason"], "blocked_by": {"section": 0, "room": 0, "teacher": 0}} for p in model_problems] + unplaced
    for section in state.out.values():
        section["classes"].sort(key=lambda c: (_DAYS.index(c["day"]), c["start"], c["subjectId"]))
    for group in groups:  # a section we tried to place appears even if nothing fitted
        state.out.setdefault(group["section"], {"classes": [], "teaching": []})
    sections_out = {code: state.out[code] for code in sorted(state.out)}
    kept = {code: s for code, s in (fixed or {}).items() if code not in replace}
    types = {s.get("short_name"): "lab" if "lab" in str(s.get("type", "")).lower() else "theory" for s in data.get("subjects", []) if s.get("short_name")}
    limits = {f["faculty_id"]: {"lab": f["lab_hours"]} for f in data.get("faculty", []) if isinstance(f.get("lab_hours"), (int, float))}
    problems = check({**kept, **sections_out}, types, limits)
    return {"sections": sections_out, "unplaced": unplaced, "problems": problems, "ok": not unplaced and not problems}
