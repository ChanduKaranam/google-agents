"""Put one class where the coordinator asks, in a section's week (the flow's steps 4-6), keeping the rules where it can.

  put_class(data, section, timetable, subject, day, period, mode="move", from_day="") -> {"ok", "timetable", "message",
      "moved", "broken", "error"}
  section_problems(data, section, classes) -> ["Maths (theory) on Friday afternoon", ...]

"move" takes one of the subject's classes to the asked slot (its periods a week stay the same; its old slot becomes free).
"add" puts an extra class of the subject there. Any class already in the asked periods is taken out and placed again in the
best free slot: one that breaks no rule, the freed slot first, then the emptiest day. The rules are the university's
(rules.py): the section's own week, and, once teachers are given, every faculty member's day. What breaks a rule afterwards
that did not before is returned in `broken`, so the coordinator is told rather than it being hidden. A program does this,
not the AI.

ponytail: a class pushed out is placed again only in free periods; it never pushes another class out in turn.
"""
import re

from timetable_builder.engine.scheduling import rules
from timetable_builder.engine.scheduling.subject_placer import block_of, branch_subjects, is_lab, label
from timetable_builder.engine.scheduling.week import _DAYS, norm_time, parse_days, period_blocks


def _grid(data, section):
    return [r for r in data.get("time_grid") or [] if str(r.get("year") or "") == str(section.get("year"))]


def _day(text):
    name = str(text or "").strip()[:3].capitalize()
    return name if name in _DAYS else None


def _same(a, b):
    return re.sub(r"\s+", " ", str(a or "")).strip().casefold() == re.sub(r"\s+", " ", str(b or "")).strip().casefold()


def _is(c, text):
    return any(_same(c.get(k), text) for k in ("subjectId", "name", "code")) and bool(str(text).strip())


def section_problems(data, section, classes):
    """Each university rule the section's week breaks, in words (see rules.section_problems)."""
    return [words for _, words in rules.section_problems(_grid(data, section), classes)]


def _period_text(block):
    return f"P{block['periods'][0]}" if len(block["periods"]) == 1 else f"P{block['periods'][0]}-P{block['periods'][-1]}"


def _where(c):
    return f"{c['day']} {_period_text(c)}"


def _target(grid, day, period, length):
    """The run of `length` periods on `day` that starts at `period` ("P4", "4" or a time like "11:45"), or None."""
    text = str(period or "").strip()
    time = norm_time(text) if re.search(r"\d[:.]\d{2}", text) else None
    number = int(re.search(r"\d+", text)[0]) if time is None and re.search(r"\d+", text) else None
    for block in period_blocks(grid, length):
        if block["day"] == day and ((time and block["start"] == time) or (number is not None and block["periods"][0] == number)):
            return block
    return None


def _as_class(row, block):
    lab = is_lab(row)
    return {"subjectId": label(row), "name": row.get("name"), "code": row.get("subject_code"), "type": "lab" if lab else "theory",
            "day": block["day"], "start": block["start"], "end": block["end"], "periods": block["periods"], "rooms": []}


def put_class(data, section, timetable, subject, day, period, mode="move", from_day="", scope=None, taken=None):
    """See the module text. `taken(class)`: how many of its periods its teachers are already busy (a pushed-out class goes
    where that is least). `section` is the step 1 section row; `timetable` is not changed (a new one is returned)."""
    name = section["section"]
    grid = _grid(data, section)
    week = {**(timetable or {})}
    classes = [dict(c) for c in (week.get(name) or {}).get("classes", [])]
    want_day = _day(day)
    if not grid or want_day is None or want_day not in parse_days(grid[0].get("working_days", "Mon-Fri")):
        return {"ok": False, "error": f"{day} is not a working day of {name}."}
    theirs = [c for c in classes if _is(c, subject)]
    row = None
    if mode == "add" or not theirs:
        rows = [r for r in branch_subjects(data, scope or {}) if str(r.get("programme") or "").casefold()
                == str(section.get("programme") or "").casefold() and any(_same(v, subject) for v in (label(r), r.get("name"), r.get("short_name"), r.get("subject_code")))]
        row = rows[0] if rows else None
    if mode != "add" and not theirs:
        return {"ok": False, "error": f"{subject} is not in {name}'s week" + (" (it has no periods placed)." if row else ".")
                + (" Say add to give it an extra period." if row else "")}
    if mode == "add" and row is None and not theirs:
        return {"ok": False, "error": f"{subject} is not one of {name}'s subjects."}
    before = section_problems(data, section, classes) + [w for _, w in rules.faculty_problems(week)]
    if mode == "add":
        model = theirs[0] if theirs else None
        length = len(model["periods"]) if model else block_of(row)
        moving = None
    else:
        on_day = [c for c in theirs if c["day"] == want_day]
        given = [c for c in theirs if _day(from_day) and c["day"] == _day(from_day)]
        moving = (given or on_day or theirs)[0]
        length = len(moving["periods"])
    block = _target(grid, want_day, period, length)
    if block is None:
        return {"ok": False, "error": f"{subject} needs {length} periods in a row from {period} on {want_day}, and the week has no "
                                      "such run there (a break or the end of the day comes first)."}
    if moving is not None and moving["day"] == block["day"] and moving["periods"] == block["periods"]:
        return {"ok": False, "error": f"{subject} is already on {_where(moving)} in {name}."}
    freed = None
    if moving is not None:
        classes.remove(moving)
        freed = {"day": moving["day"], "periods": moving["periods"]}
    out = [c for c in classes if c["day"] == block["day"] and set(c["periods"]) & set(block["periods"])]
    classes = [c for c in classes if c not in out]
    new = {**(moving or (_as_class(row, block) if row else {**model})), "day": block["day"], "start": block["start"],
           "end": block["end"], "periods": block["periods"], "rooms": []}
    classes.append(new)
    moved = [(new["subjectId"], _where(moving) if moving else "extra", _where(new))]
    lost = []
    for c in sorted(out, key=lambda c: -len(c["periods"])):  # labs first: they need the longest runs
        busy = {(x["day"], n) for x in classes for n in x["periods"]}
        options = [b for b in period_blocks(grid, len(c["periods"])) if not any((b["day"], n) in busy for n in b["periods"])]
        if not options:
            lost.append(c["subjectId"])
            continue
        per_day = {d: sum(len(x["periods"]) for x in classes if x["day"] == d) for d in _DAYS}

        def cost(b, c=c):
            trial = {**c, "day": b["day"], "start": b["start"], "end": b["end"], "periods": b["periods"]}
            return (taken(trial) if taken else 0, len(section_problems(data, section, classes + [trial])),
                    not (freed and b["day"] == freed["day"] and b["periods"] == freed["periods"]),
                    per_day[b["day"]], _DAYS.index(b["day"]), b["start"])
        best = min(options, key=cost)
        placed = {**c, "day": best["day"], "start": best["start"], "end": best["end"], "periods": best["periods"]}
        classes.append(placed)
        moved.append((c["subjectId"], _where(c), _where(placed)))
    classes.sort(key=lambda c: (_DAYS.index(c["day"]) if c["day"] in _DAYS else 9, norm_time(c["start"])))
    week[name] = {**(week.get(name) or {"teaching": []}), "classes": classes}
    after = section_problems(data, section, classes) + [w for _, w in rules.faculty_problems(week)]
    broken = [p for p in after if p not in before] + [f"{s} could not be fit anywhere in {name}'s week (no free run left)" for s in lost]
    first = moved[0]
    message = (f"{first[0]} moved from {first[1]} to {first[2]} in {name}" if moving else f"Extra {first[0]} put on {first[2]} in {name}")
    if len(moved) > 1:
        message += "; to make room: " + "; ".join(f"{s} {a} → {b}" for s, a, b in moved[1:])
    return {"ok": True, "timetable": week, "message": message + ".", "moved": moved, "broken": broken}


def open_slots(data, section, timetable, subject, day="", mode="move", from_day="", scope=None, same_day=False):
    """Every time a class of `subject` could be tried at, when the coordinator left the time open: ([(day, "P6", from day)], error).
    On `day` only, or the whole week when blank. A class already on that day is left there unless `same_day` (or from_day says
    so). The caller tries each one (put_class) and checks teachers and rooms; nothing is chosen here."""
    name, grid = section["section"], _grid(data, section)
    working = parse_days(grid[0].get("working_days", "Mon-Fri")) if grid else []
    want = _day(day) if str(day or "").strip() else ""
    if want is None or (want and want not in working) or not grid:
        return [], f"{day} is not a working day of {name}."
    theirs = [c for c in ((timetable or {}).get(name) or {}).get("classes", []) if _is(c, subject)]
    if mode == "add" or not theirs:
        row = next((r for r in branch_subjects(data, scope or {}) if str(r.get("programme") or "").casefold() == str(section.get("programme") or "").casefold()
                    and any(_same(v, subject) for v in (label(r), r.get("name"), r.get("short_name"), r.get("subject_code")))), None)
        if mode != "add" or not (theirs or row):
            return [], f"{subject} is not in {name}'s week."
        sources = [("", None, len(theirs[0]["periods"]) if theirs else block_of(row))]
    else:
        source = _day(from_day)
        classes = [c for c in theirs if c["day"] == source] if source else [c for c in theirs if same_day or c["day"] != want]
        if not classes:
            return [], (f"{subject} is not on {source} in {name}." if source else
                        f"{subject} is already on {', '.join(_where(c) for c in theirs)} in {name}.")
        first = {}
        for c in classes:  # put_class takes the first one of a day
            first.setdefault(c["day"], c)
        sources = [(d, c, len(c["periods"])) for d, c in first.items()]
    out = []
    for source, moving, length in sources:
        others = {(c["day"], n) for c in theirs if c is not moving for n in c["periods"]}
        for b in period_blocks(grid, length):
            if (want and b["day"] != want) or b["day"] not in working or any((b["day"], n) in others for n in b["periods"]):
                continue
            if moving is None or (b["day"], b["periods"]) != (moving["day"], moving["periods"]):
                out.append((b["day"], f"P{b['periods'][0]}", source))
    return out, ""


def best_slots(slots, attempt, confirm, most=1):
    """The first `most` of `slots` where nothing new breaks: ([(slot, result)], {slot: why not}). `attempt(slot)` is the quick
    put_class; `confirm(slot)` the same with every teacher and room checked (slower, so asked only where the quick one is
    clean). Fewest classes moved first, then a day the subject is not on yet, then the earliest."""
    good, why = [], {}
    for n, slot in enumerate(slots):
        done = attempt(slot)
        if not done["ok"] or done["broken"]:
            why[slot] = done.get("error") or done["broken"][0]
        else:
            good.append((len(done["moved"]), n, slot))
    found = []
    for _, _, slot in sorted(good):
        done = confirm(slot)
        if done["ok"] and not done["broken"]:
            found.append((slot, done))
            if len(found) == most:
                break
        else:
            why[slot] = done.get("error") or done["broken"][0]
    return found, why
