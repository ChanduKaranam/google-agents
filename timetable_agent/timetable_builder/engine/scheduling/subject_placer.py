"""Put each section's subjects into its week, before teachers and rooms are known (the flow's step 4).

For every section of the chosen branches, each subject of that branch (and semester; never the cycle) gets its
periods a week. A program does this, not the AI, and the same input always gives the same weeks. It keeps the university's
rules (rules.py, RULES.md):

  - must: every subject gets its periods a week; a section never has two classes at once.
  - must: a lab is 2 periods in a row with no break between (a theory class is 1 period, unless the subject's
    "Block periods" says otherwise). Labs go first, as they need the longest runs.
  - preferred: no theory on Friday afternoon; library, sports and CAM in the late afternoon; labs after lunch and theory in the
    morning (a lab goes in the morning when no room is free after lunch: its room always comes first).

How it lays out a week (choices, not rules): a subject goes on a different day each time when it can, labs on different
days, the days kept even, each section starting on a different day, and free periods left at the end of the day.

  branch_subjects(data, scope) -> [subject rows]
  place_subjects(data, scope, sections) -> {"timetable", "unplaced", "load", "subjects", "rules"}

`timetable` has the shape grid_view.section_grid reads: {section: {"classes": [...], "teaching": []}}. A class is
{"subjectId", "name", "type", "day", "start", "end", "periods", "rooms": []}. `unplaced` lists what did not fit, with a
reason. `load` is {section: (periods needed, periods in the week)}. `rules` is [(rule, kept)] for the panel.

With the approved lab rooms (step 5 places the weeks again with them), a lab goes where every batch has a free room of
that lab, so the sections' labs spread over the day; batches still without a room swap two labs, and the placing is done
again with the short sections first (lab_room_placer). ponytail: no teachers yet, so sections never block each other
otherwise; step 6 moves a class when its teacher is busy.
"""
import re

from timetable_builder.engine.scheduling.rules import LAB_PERIODS, SECTION_RULES, friday_afternoon, is_late_subject, late_starts, section_problems, wrong_half
from timetable_builder.engine.scheduling.week import _DAYS, afternoon, norm_time, parse_days, period_blocks


def _blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def branch_subjects(data, scope):
    """The subjects of the scope's branches and semester. A subject with no semester counts for every semester (files made
    for one year often leave it out). The first-year cycle is never used: a branch has one timetable a semester."""
    branches = {str(b).casefold() for b in scope.get("branches") or []}
    found = []
    for row in data.get("subjects") or []:
        if str(row.get("programme") or "").casefold() not in branches:
            continue
        if not _blank(row.get("semester")) and str(row.get("semester")).strip() != str(scope.get("semester")):
            continue
        found.append(row)
    return found


def is_lab(row):
    return "lab" in str(row.get("type") or "").lower()


def block_of(row):
    """Periods in a row for one class: the subject's own "Block periods", else 2 for a lab and 1 for theory."""
    value = row.get("block_periods")
    if isinstance(value, (int, float)) and value >= 1:
        return int(value)
    return LAB_PERIODS if is_lab(row) else 1


def label(row):
    """The name shown in a cell, in full: the short name, else the name. A lab always ends in "lab" so it never looks like
    its theory subject (and the two stay apart in the timetable)."""
    text = str(row.get("short_name") or row.get("name") or row.get("subject_code") or "?").strip()
    if not is_lab(row) or re.search(r"\blab\s*$", text, flags=re.IGNORECASE):
        return text
    return text + " lab"


def _key(row):
    return (str(row.get("subject_code") or ""), str(row.get("name") or ""), is_lab(row))


def place_subjects(data, scope, sections, lab_rooms=None, busy=()):
    """Place the branch subjects into each section's week; see the module text. Every section's labs go first, then its
    theory. With `lab_rooms` ({(programme, lab subject), casefold: [rooms]}, from the approved rooms step) a lab goes only
    where every batch has a free room of that lab when it can, a lab still short of a room is moved or traded with another lab of its section (_repair), batches
    still without one swap labs (lab_room_placer.swap_batches), and when some are still left out the whole placing is done
    again, with the labs that have the fewest rooms first, then with the short sections first, up to ATTEMPTS times,
    keeping the try with the fewest batches left out (then the fewest lab classes short). `busy`: {(room, day, period)} that other
    saved branches already use."""
    from timetable_builder.engine.scheduling.lab_room_placer import LabRooms, missing_batches, swap_batches
    subjects = branch_subjects(data, scope)
    order, best = list(range(len(sections))), None
    for attempt in range(ATTEMPTS if lab_rooms else 1):
        rooms = LabRooms(data, lab_rooms, busy) if lab_rooms else None
        unplaced = []
        weeks = {i: _Week(data, subjects, sections[i], i) for i in order}  # a section keeps its own index for its days
        jobs = _in_turns(order, weeks) if rooms else [(i, subject) for i in order for subject in weeks[i].labs]
        if rooms and attempt % 2:  # every other try puts the labs with the fewest rooms first; the best try is kept
            scarce = _scarcity(data, sections, subjects, rooms)
            jobs.sort(key=lambda job: -scarce.get(_lab_key(sections[job[0]], job[1]), 0))  # stable: section order kept
        for i, subject in jobs:
            weeks[i].place(subject, rooms, unplaced)
        if rooms:
            _repair(weeks, rooms)
        for i in order:
            for subject in weeks[i].theory:
                weeks[i].place(subject, None, unplaced)
        timetable = {sections[i]["section"]: {"classes": weeks[i].classes, "teaching": []} for i in order}
        if rooms:
            swap_batches(sections, timetable, rooms)
        missing = (sum(len(missing_batches(c)) for m in timetable.values() for c in m["classes"]),
                   sum(1 for m in timetable.values() for c in m["classes"] if missing_batches(c)))
        if best is None or missing < best[0]:
            best = (missing, timetable, unplaced, {sections[i]["section"]: weeks[i].load for i in order})
        if not missing[0]:
            break
        if attempt % 2 == 0:
            continue  # the same order again, with the fewest-rooms labs first
        short = {code for code, m in timetable.items() if any(missing_batches(c) for c in m["classes"])}
        order = [i for i in order if sections[i]["section"] in short] + [i for i in order if sections[i]["section"] not in short]
    _, timetable, unplaced, load = best
    timetable = {s["section"]: timetable[s["section"]] for s in sections}
    unplaced.sort(key=lambda u: [x["section"] for x in sections].index(u["section"]))
    for mine in timetable.values():
        mine["classes"].sort(key=lambda c: (_DAYS.index(c["day"]) if c["day"] in _DAYS else 9, norm_time(c["start"]), c.get("batch") or ""))
    short = [code for code, m in timetable.items() if any(missing_batches(c) for c in m["classes"])]
    rules = check_rules(data, sections, timetable, subjects, unplaced)
    return {"timetable": timetable, "unplaced": unplaced, "load": {s["section"]: load[s["section"]] for s in sections},
            "subjects": subjects, "rules": rules, "lab_rooms_short": short}


def _in_turns(order, weeks):
    """[(section, lab)] one lab a section at a time, each round starting further down the sections, so the rooms after lunch
    are shared out instead of the first sections taking them all."""
    rounds = max((len(weeks[i].labs) for i in order), default=0)
    jobs = []
    for k in range(rounds):
        start = k * len(order) // rounds
        jobs += [(i, weeks[i].labs[k]) for i in order[start:] + order[:start] if k < len(weeks[i].labs)]
    return jobs


ATTEMPTS = 6


def _lab_key(section, subject):
    return (str(section.get("programme") or "").casefold(), label(subject).casefold())


def _scarcity(data, sections, subjects, rooms):
    """{(programme, lab): batch-periods it needs a week over the room-periods its rooms give}; a lab with no rooms is 0."""
    out = {}
    for section in sections:
        grid = [r for r in data.get("time_grid") or [] if str(r.get("year") or "") == str(section.get("year"))]
        days = len(parse_days(grid[0].get("working_days", "Mon-Fri"))) if grid else 0
        for subject in subjects:
            if not is_lab(subject) or str(subject.get("programme") or "").casefold() != str(section.get("programme") or "").casefold() \
                    or label(subject).casefold() in {str(n).casefold() for n in section.get("skips") or []}:
                continue
            key = _lab_key(section, subject)
            names = rooms.names(section, label(subject))
            if names:
                need, give = out.get(key, (0, len(names) * len(grid) * days))
                out[key] = (need + rooms.need(section, label(subject)) * int(subject.get("periods_per_week") or 0), give)
    return {k: need / give if give else 0 for k, (need, give) in out.items()}


class _Week:
    """One section's week as it is being filled: which periods are taken and the layout counts the choices use."""

    def __init__(self, data, subjects, section, index):
        self.section = section
        self.grid = [r for r in data.get("time_grid") or [] if str(r.get("year") or "") == str(section.get("year"))]
        days = parse_days(self.grid[0].get("working_days", "Mon-Fri")) if self.grid else []
        self.lunch, self.late = afternoon(self.grid), late_starts(self.grid)
        skips = {str(n).casefold() for n in section.get("skips") or []}  # subjects of the branch this section does not take
        mine = [s for s in subjects if str(s.get("programme") or "").casefold() == str(section.get("programme") or "").casefold()
                and label(s).casefold() not in skips]
        self.load = (sum(int(s.get("periods_per_week") or 0) for s in mine), len(self.grid) * len(days))
        order = days[index % len(days):] + days[:index % len(days)] if days else []
        self.rank = {d: i for i, d in enumerate(order)}
        self.busy, self.per_day, self.lab_days, self.classes = set(), {d: 0 for d in days}, set(), []
        ordered = sorted(mine, key=lambda s: (not is_lab(s), -block_of(s), -int(s.get("periods_per_week") or 0), _key(s)))
        self.labs = [s for s in ordered if is_lab(s)]
        self.theory = [s for s in ordered if not is_lab(s)]

    def place(self, subject, rooms, unplaced):
        """All the periods a week of one subject; `rooms` (LabRooms or None) gives a lab its rooms as it goes."""
        section = self.section
        weekly = subject.get("periods_per_week")
        weekly = int(weekly) if isinstance(weekly, (int, float)) else 0
        if weekly <= 0:
            unplaced.append({"section": section["section"], "subject": label(subject), "reason": "periods a week is not given"})
            return
        size = block_of(subject)
        sessions = [size] * (weekly // size) + ([weekly % size] if weekly % size else [])
        used_days = set()
        lab, wants_late = is_lab(subject), is_late_subject(subject.get("name") or label(subject))
        with_rooms = lab and rooms is not None
        for length in sessions:
            options = [b for b in period_blocks(self.grid, length) if not any((b["day"], n) in self.busy for n in b["periods"])]
            if not options:
                unplaced.append({"section": section["section"], "subject": label(subject),
                                 "reason": f"no free run of {length} period{'s' if length != 1 else ''} left in the week"})
                continue
            best = min(options, key=lambda b: (  # a room for every batch (a must) first, then preferred rules, then layout
                rooms.shortfall(section, label(subject), b["day"], b["periods"]) if with_rooms else 0,
                not lab and friday_afternoon(b["day"], b["start"], self.lunch), wants_late and b["start"] not in self.late,
                lab and wrong_half(lab, b["start"], self.lunch), lab and b["day"] in self.lab_days, b["day"] in used_days,
                not lab and not wants_late and wrong_half(lab, b["start"], self.lunch), self.per_day[b["day"]], self.rank.get(b["day"], 99), b["start"]))
            if lab:
                self.lab_days.add(best["day"])
            used_days.add(best["day"])
            placed = {"subjectId": label(subject), "name": subject.get("name"), "code": subject.get("subject_code"),
                      "type": "lab" if lab else "theory", "day": best["day"], "start": best["start"],
                      "end": best["end"], "periods": best["periods"], "rooms": []}
            if with_rooms and rooms.names(section, label(subject)):
                placed["batches"] = rooms.need(section, label(subject))
                placed["rooms"] = rooms.take(section, label(subject), best["day"], best["periods"])
            self.put(placed)

    def put(self, c):
        self.busy |= {(c["day"], n) for n in c["periods"]}
        self.per_day[c["day"]] += len(c["periods"])
        self.classes.append(c)

    def take_out(self, c):
        self.busy -= {(c["day"], n) for n in c["periods"]}
        self.per_day[c["day"]] -= len(c["periods"])
        self.classes.remove(c)


def _repair(weeks, rooms):
    """Each lab still short of a room (before any theory is placed): move it to a free time of its section where more
    batches get rooms, or trade times with another lab of the section when both then have fewer batches without a room.
    Repeats while it helps (at most a few rounds)."""
    from timetable_builder.engine.scheduling.lab_room_placer import missing_batches

    def free_up(c):
        for r in c["rooms"]:
            rooms.release(c["day"], c["periods"], r["roomId"])

    def fill(week, c, block):
        c.update({"day": block["day"], "start": block["start"], "end": block["end"], "periods": block["periods"]})
        c["rooms"] = rooms.take(week.section, c["subjectId"], c["day"], c["periods"])

    for _ in range(3):
        better = False
        for week in weeks.values():
            for x in [c for c in week.classes if missing_batches(c)]:
                before = len(missing_batches(x))
                old = {k: x[k] for k in ("day", "start", "end", "periods", "rooms")}
                week.take_out(x)
                free_up(x)
                blocks = [b for b in period_blocks(week.grid, len(old["periods"]))
                          if not any((b["day"], n) in week.busy for n in b["periods"])]
                move = min(blocks, key=lambda b: (rooms.shortfall(week.section, x["subjectId"], b["day"], b["periods"]),
                                                  wrong_half(True, b["start"], week.lunch), b["day"] in week.lab_days, week.rank.get(b["day"], 99), b["start"]), default=None)
                if move and rooms.shortfall(week.section, x["subjectId"], move["day"], move["periods"]) < before:
                    fill(week, x, move)
                    week.put(x)
                    better = True
                    continue
                traded = False
                for y in [c for c in week.classes if c.get("type") == "lab" and c.get("batches") and len(c["periods"]) == len(old["periods"])]:
                    y_old = {k: y[k] for k in ("day", "start", "end", "periods", "rooms")}
                    y_before = len(missing_batches(y))
                    week.take_out(y)
                    free_up(y)
                    x_at_y = rooms.shortfall(week.section, x["subjectId"], y_old["day"], y_old["periods"])
                    fill(week, x, y_old)  # x books its rooms at y's time first, then y is tried at x's old time
                    y_at_x = rooms.shortfall(week.section, y["subjectId"], old["day"], old["periods"])
                    if x_at_y + y_at_x < before + y_before:
                        fill(week, y, old)
                        week.put(x)
                        week.put(y)
                        traded = better = True
                        break
                    free_up(x)
                    y.update(y_old)
                    for r in y["rooms"]:
                        rooms.book(week.section, y["subjectId"], y["day"], y["periods"], r["roomId"])
                    week.put(y)
                if not traded:  # back where it was
                    x.update(old)
                    for r in x["rooms"]:
                        rooms.book(week.section, x["subjectId"], x["day"], x["periods"], r["roomId"])
                    week.put(x)
        if not better:
            return


def check_rules(data, sections, timetable, subjects, unplaced=()):
    """[(rule, kept)] for the weeks as they stand: read from the placed classes, so any step (4, 5 ...) that moves classes is
    judged the same way. The preferred rule about library, sports and CAM is listed only when there is such a subject."""
    broken = set()
    for section in sections:
        grid = [r for r in data.get("time_grid") or [] if str(r.get("year") or "") == str(section.get("year"))]
        broken |= {key for key, _ in section_problems(grid, (timetable.get(section["section"]) or {}).get("classes", []))}
    if any(u.get("reason") != "periods a week is not given" for u in unplaced):
        broken.add("hours")
    keys = ["hours", "double"] + (["lab"] if any(is_lab(s) for s in subjects) else []) + ["friday"]
    if any(is_late_subject(s.get("name") or label(s)) for s in subjects):
        keys.append("late")
    return [(SECTION_RULES[k], k not in broken) for k in keys]


def sessions_text(row):
    """'3 a week, 1 at a time' / '2 a week, 2 in a row' for the subjects table."""
    weekly, size = row.get("periods_per_week"), block_of(row)
    if not isinstance(weekly, (int, float)):
        return "?"
    return f"{int(weekly)} a week, " + ("1 at a time" if size == 1 else f"{size} in a row")


def needs_count(rows):
    """Subjects whose periods a week is missing (they cannot be placed)."""
    return [r for r in rows if not isinstance(r.get("periods_per_week"), (int, float)) or r["periods_per_week"] <= 0]
