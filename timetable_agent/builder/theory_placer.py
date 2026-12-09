"""Place theory and activity classes around the labs (TB-07b, 07c).

For each subject of a section the placer picks one teacher for the whole week and a block for every session. A teacher
is never over their weekly theory hours or daily limit, and a subject is on different days when it can be. A subject is
placed whole or not at all, and what is left comes back in `unplaced` with a reason. Rooms are left empty (TB-08). A
program does this, not the AI, and the same input always gives the same timetable.

  place_theory(data, sections=None, fixed=None) -> {"sections", "unplaced", "problems", "ok"}

`fixed` is the timetable so far (the labs from TB-06): its classes are kept, count as busy and count towards teacher
hours. `sections` names the sections to place (default all). The result holds each placed section's whole timetable,
the fixed classes plus the new ones, and is checked by the clash checker before `ok`.

ponytail: one greedy pass, subjects with the fewest teachers first, and a teacher who cannot take every session is
skipped for the next teacher. No repair pass that moves placed classes; add one if real data leaves subjects unplaced
that a move would fit. Activities (library, sports) are not pushed late in the day (TB-09).
"""
import copy
from collections import Counter

from builder.checker import check
from builder.lab_model import _DAYS, period_blocks
from builder.theory_model import build_theory_groups

_REASONS = {
    "no_block": "no block of {block} periods fits the time grid",
    "no_teacher": "nobody is listed as able to teach this subject",
    "teacher_limit": "every teacher who can take this subject would go over their weekly theory hours",
    "no_space": "the section has fewer free periods ({free}) than this subject needs ({need})",
    "no_time": "the section already has a class in every block this subject could use",
    "teacher_busy": "the teachers who can take this subject are busy in every block the section has free",
    "teacher_day": "the teachers who can take this subject would go over their daily limit in every block the section has free",
}


def _overlap(a, b):
    return a[0] == b[0] and a[1] < b[2] and b[1] < a[2]


class _State:
    def __init__(self, data, fixed):
        self.busy, self.hours, self.day_hours, self.log = {}, Counter(), Counter(), []
        kinds = {s.get("short_name"): str(s.get("type", "")).lower() for s in data.get("subjects", [])}
        for code, section in (fixed or {}).items():
            for item in section.get("classes", []):
                when = (item["day"], item["start"], item["end"])
                self._book(("s", code), when)
                seen = set()
                for t in section.get("teaching", []):
                    if t["subjectId"] == item["subjectId"] and (t["batch"] in ("", item.get("batch") or "") or not item.get("batch")):
                        if t["facultyId"] in seen:
                            continue
                        seen.add(t["facultyId"])
                        self._book(("t", t["facultyId"]), when)
                        self.day_hours[t["facultyId"], item["day"]] += len(item["periods"])
                        if "theory" in kinds.get(item["subjectId"], ""):
                            self.hours[t["facultyId"]] += len(item["periods"])

    def _book(self, key, when):
        self.busy.setdefault(key, []).append(when)

    def free(self, key, block):
        when = (block["day"], block["start"], block["end"])
        return not any(_overlap(when, other) for other in self.busy.get(key, ()))

    def section_load(self, section, day):
        return sum(1 for w in self.busy.get(("s", section), ()) if w[0] == day)

    def put(self, section, teacher, block):
        when = (block["day"], block["start"], block["end"])
        self._book(("s", section), when)
        self.log.append(("s", section))
        if teacher:
            self._book(("t", teacher), when)
            self.day_hours[teacher, block["day"]] += len(block["periods"])
            self.log.append(("t", teacher, block["day"], len(block["periods"])))

    def undo(self, mark):
        while len(self.log) > mark:
            entry = self.log.pop()
            if entry[0] == "s":
                self.busy[("s", entry[1])].pop()
            else:
                self.busy[("t", entry[1])].pop()
                self.day_hours[entry[1], entry[2]] -= entry[3]


def _place_with(state, group, teacher, blocks, counts):
    """Try every session with this teacher (None for an activity); True if all fit, else undo and False."""
    mark, limit = len(state.log), (group["limits"].get(teacher) or {}).get("per_day")
    days = Counter()
    placed = []
    for _ in range(group["sessions"]):
        options = sorted(range(len(blocks)), key=lambda i: (days[blocks[i]["day"]], state.section_load(group["section"], blocks[i]["day"]), i))
        for i in options:
            block = blocks[i]
            if not state.free(("s", group["section"]), block):
                counts["no_time"] += 1
            elif teacher and not state.free(("t", teacher), block):
                counts["teacher_busy"] += 1
            elif teacher and limit is not None and state.day_hours[teacher, block["day"]] + group["block"] > limit:
                counts["teacher_day"] += 1
            else:
                state.put(group["section"], teacher, block)
                days[block["day"]] += 1
                placed.append(block)
                break
        else:
            state.undo(mark)
            return None
    return placed


def _unplaced(group, code, **extra):
    return {"section": group["section"], "subject": group["subject"], "periods": group["sessions"] * group["block"], "reason_code": code,
            "reason": _REASONS[code].format(block=group["block"], **extra) if code in _REASONS else code,
            "blocked_by": {"section": 0, "teacher": 0}}


def types_and_limits(data):
    """({subjectId: theory|lab|activity}, {facultyId: {theory, lab}}) for the clash checker."""
    types = {s["short_name"]: str(s.get("type", "")).lower().strip() for s in data.get("subjects", []) if s.get("short_name")}
    types = {k: "lab" if "lab" in v else "activity" if "activity" in v else "theory" for k, v in types.items()}
    limits = {f["faculty_id"]: {k: f[col] for k, col in (("theory", "theory_hours"), ("lab", "lab_hours")) if isinstance(f.get(col), (int, float))}
              for f in data.get("faculty", [])}
    return types, limits


def place_theory(data, sections=None, fixed=None, only=None, avoid=None):
    """Place the theory and activity classes; see the module text.

    `only` ({(section, subject)}) places just those subjects; `avoid` ({(section, subject): {teacher}}) takes teachers
    out of a subject's choices. Both are for the fix suggestions (TB-09).
    """
    fixed = copy.deepcopy(fixed or {})
    groups, model_problems = build_theory_groups(data, sections)
    if only is not None:
        groups = [g for g in groups if (g["section"], g["subject"]) in only]
        model_problems = [p for p in model_problems if (p["section"], p["subject"]) in only]
    for g in groups:
        out_of = (avoid or {}).get((g["section"], g["subject"]), ())
        g["teachers"] = [t for t in g["teachers"] if t not in out_of]
    state = _State(data, fixed)
    years = {}
    for row in data.get("time_grid", []):
        years.setdefault(row.get("year"), []).append(row)
    cache = {}

    def blocks_of(year, size):
        if (year, size) not in cache:
            cache[year, size] = period_blocks(years.get(year, []), size)
        return cache[year, size]

    named = [s["section"] for s in data.get("sections", []) if sections is None or s["section"] in sections]
    out = {code: {"classes": [], "teaching": []} for code in named}
    unplaced = [{"section": p["section"], "subject": p["subject"], "periods": None, "reason_code": p["code"], "reason": p["reason"],
                 "blocked_by": {"section": 0, "teacher": 0}} for p in model_problems]
    assigned = Counter()
    for group in sorted(groups, key=lambda g: (g["kind"] == "activity", len(g["teachers"]), g["section"], g["subject"])):
        need, blocks = group["sessions"] * group["block"], blocks_of(group["year"], group["block"])
        if not blocks:
            unplaced.append(_unplaced(group, "no_block"))
            continue
        free = sum(1 for b in blocks_of(group["year"], 1) if state.free(("s", group["section"]), b))
        if need > free:
            unplaced.append(_unplaced(group, "no_space", free=free, need=need))
            continue
        if group["kind"] == "activity":
            candidates = [None]
        elif not group["teachers"]:
            unplaced.append(_unplaced(group, "no_teacher"))
            continue
        else:
            def spare(t):
                limit = group["limits"][t]["hours"]
                return 10 ** 6 if limit is None else limit - state.hours[t]
            candidates = [t for t in sorted(group["teachers"], key=lambda t: (-spare(t), t)) if spare(t) >= need]
            if not candidates:
                unplaced.append(_unplaced(group, "teacher_limit"))
                continue
        counts, done = Counter(), None
        for teacher in candidates:
            done = _place_with(state, group, teacher, blocks, counts)
            if done is not None:
                break
        if done is None:
            # blocks the section itself has taken say nothing about this subject; blame the teachers when free blocks failed on them
            blamed = Counter({k: v for k, v in counts.items() if k != "no_time"}) or counts
            code = max(blamed, key=lambda c: (blamed[c], c == "teacher_busy")) if blamed else "no_time"
            item = _unplaced(group, code)
            item["blocked_by"] = {"section": counts["no_time"], "teacher": counts["teacher_busy"] + counts["teacher_day"]}
            unplaced.append(item)
            continue
        if teacher:
            state.hours[teacher] += need
            out[group["section"]]["teaching"].append({"subjectId": group["subject"], "batch": "", "facultyId": teacher})
        for block in done:
            out[group["section"]]["classes"].append({"day": block["day"], "periods": block["periods"], "start": block["start"],
                                                     "end": block["end"], "subjectId": group["subject"], "rooms": []})
    merged = {}
    for code in named:
        old = fixed.get(code, {"classes": [], "teaching": []})
        classes = sorted(old.get("classes", []) + out[code]["classes"], key=lambda c: (_DAYS.index(c["day"]), c["start"], c["subjectId"]))
        merged[code] = {**old, "classes": classes, "teaching": old.get("teaching", []) + out[code]["teaching"]}
    types, limits = types_and_limits(data)
    problems = check({**fixed, **merged}, types, limits)
    return {"sections": merged, "unplaced": unplaced, "problems": problems, "ok": not unplaced and not problems}
