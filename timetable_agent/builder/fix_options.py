"""Ranked, checked fix options for what could not be placed (TB-09c).

  suggest(data, timetable, unplaced, approved=(), max_options=3) -> {"fixes": [{"item", "options", "needs"}], "after": {...}}
  apply_option(suggestion, option_id)                            -> {"timetable", "data", "problems", "ok"}
  auto_fix(data, timetable, unplaced, approved=())               -> applies the options that ask nothing

An option is returned only if, applied to a copy, the clash checker finds nothing and no teacher is newly over a limit.
It asks first when it changes a teacher, raises a limit, or touches an approved section. Ranked: no question first, then
fewest classes changed, then the smaller limit raise. The input is never changed.
"""
import copy

from builder.checker import check
from builder.fix_limits import needs, raise_candidates
from builder.fix_moves import move_candidates, room_candidates
from builder.teacher_report import teacher_report
from builder.theory_placer import types_and_limits

_ORDER = {"move": 0, "move_class": 0, "swap_teacher": 1, "raise_limit": 2}


def _flags(data, timetable):
    return {(t["faculty_id"], f["kind"]) for t in teacher_report(data, timetable)["teachers"] for f in t["flags"]}


def _valid(data, timetable, baseline):
    types, limits = types_and_limits(data)
    return not check(timetable, types, limits) and _flags(data, timetable) <= baseline


def _classes(timetable):
    out = {}
    for code, s in timetable.items():
        for c in s["classes"]:
            out.setdefault((code, c["subjectId"]), set()).add((c["day"], c["start"]))
    return out


def _teachers(timetable):
    return {(code, t["subjectId"], t["batch"]): t["facultyId"] for code, s in timetable.items() for t in s["teaching"]}


def _times(times):
    return ", ".join(f"{d} {s}" for d, s in sorted(times)) or "none"


def _describe(old, new, item, raise_, approved):
    """(summary, kind, classes_changed, asks_first, why_ask) for the change from `old` to `new`."""
    before, after = _classes(old), _classes(new)
    parts, changed, touched = [], 0, set()
    key = (item["section"], item["subject"])
    for k in sorted(set(before) | set(after)):
        if before.get(k, set()) == after.get(k, set()):
            continue
        touched.add(k[0])
        if k == key and "day" not in item:
            parts.append(f"place {k[1]} of {k[0]} at {_times(after[k])}")
            continue
        changed += len(before.get(k, set()) ^ after.get(k, set()))
        parts.append(f"move {k[1]} of {k[0]} from {_times(before.get(k, set()))} to {_times(after.get(k, set()))}")
    old_t, new_t = _teachers(old), _teachers(new)
    swaps = [(k, old_t[k], new_t[k]) for k in sorted(old_t) if k in new_t and old_t[k] != new_t[k]]
    for (code, name, _), a, b in swaps:
        parts.append(f"{name} of {code}: teacher {a} → {b}")
    why = []
    if swaps:
        why.append("changes a teacher")
    if raise_:
        parts.append(f"allow {raise_['teacher']} {raise_['limit']} {raise_['to']} (now {raise_['from']})")
        why.append(f"raises a limit for {raise_['teacher']}")
    hit = sorted(touched & set(approved))
    if hit:
        why.append(f"changes classes of approved section {', '.join(hit)}")
    kind = "raise_limit" if raise_ else "swap_teacher" if swaps else "move_class" if "day" in item else "move"
    return "; ".join(parts), kind, changed, bool(why), "; ".join(why)


def suggest(data, timetable, unplaced, approved=(), max_options=3):
    """Options for each unplaced item; see the module text."""
    fixes, after = [], {}
    for number, item in enumerate(unplaced, start=1):
        baseline = _flags(data, timetable)
        found = []
        if "batch" not in item:
            if "day" in item:
                found += [(None, data, tt) for tt in room_candidates(data, timetable, item)]
            elif item.get("reason_code") not in ("no_teacher", "no_space", "no_block", "bad_block", "no_short_name", "no_time_grid"):
                found += [(None, data, tt) for tt in move_candidates(data, timetable, item)]
                found += raise_candidates(data, timetable, item)
        options, seen = [], set()
        for raise_, d2, tt in found:
            if not _valid(d2, tt, baseline):
                continue
            summary, kind, changed, asks, why = _describe(timetable, tt, item, raise_, approved)
            if summary in seen:
                continue
            seen.add(summary)
            options.append({"kind": kind, "summary": summary, "classes_changed": changed, "asks_first": asks, "why_ask": why,
                            "raise": raise_, "_after": (d2, tt)})
        options.sort(key=lambda o: (o["asks_first"], o["classes_changed"], (o["raise"] or {"to": 0, "from": 0})["to"] - (o["raise"] or {"from": 0})["from"],
                                    _ORDER[o["kind"]], o["summary"]))
        shown = options[:max_options]
        for n, option in enumerate(shown, start=1):
            option["id"] = f"{number}.{n}"
            after[option["id"]] = option.pop("_after")
        fixes.append({"item": item, "options": shown, "needs": None if shown else needs(data, timetable, item)})
    return {"fixes": fixes, "after": after}


def apply_option(suggestion, option_id):
    """The data and timetable with the option made, on copies, checked again."""
    data, timetable = copy.deepcopy(suggestion["after"][option_id])
    types, limits = types_and_limits(data)
    problems = check(timetable, types, limits)
    return {"timetable": timetable, "data": data, "problems": problems, "ok": not problems and not _flags(data, timetable)}


def auto_fix(data, timetable, unplaced, approved=()):
    """Apply, one item at a time, the best option that asks nothing. Items with no such option are left."""
    fixed, left = [], []
    for item in unplaced:
        result = suggest(data, timetable, [item], approved, max_options=10)
        pick = next((o for o in result["fixes"][0]["options"] if not o["asks_first"]), None)
        if pick is None:
            left.append(item)
            continue
        done = apply_option({"after": {pick["id"]: result["after"][pick["id"]]}}, pick["id"])
        data, timetable = done["data"], done["timetable"]
        fixed.append({"item": item, "option": {k: v for k, v in pick.items()}})
    return {"timetable": timetable, "data": data, "fixed": fixed, "left": left}
