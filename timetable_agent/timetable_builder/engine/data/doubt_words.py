"""Doubts in the coordinator's words: where each problem is (file, sheet, row, who), why it matters, and what an answer
will change. Written by the program, so the agent shows it as it is and never makes up a place or a reason."""

_WORDS = {"theory_hours": "theory hours", "lab_hours": "lab hours", "theory_subjects": "theory subjects", "lab_subjects": "lab subjects",
          "periods_per_week": "classes a week", "block_periods": "periods in a row", "lab_batches": "lab batches",
          "short_name": "short name", "subject_code": "subject code", "batch_limit": "batch limit", "working_days": "working days"}
_WHY = {
    ("faculty", "theory_hours"): "I need each teacher's weekly theory hours so I never give anyone more classes than allowed.",
    ("faculty", "lab_hours"): "I need each teacher's weekly lab hours so I never give anyone more labs than allowed.",
    ("faculty", "theory_subjects"): "I can only give a theory class to a teacher who is listed for that subject. Without it, "
                                    "these teachers get no theory classes.",
    ("faculty", "department"): "The department tells me which classes a teacher belongs to.",
    ("faculty", "designation"): "The designation sets how many hours a week a teacher may teach.",
    ("sections", "students"): "The number of students decides the room size and how many lab batches a section has.",
    ("sections", "lab_batches"): "Lab batches decide how many lab rooms and teachers each lab class needs.",
    ("subjects", "periods_per_week"): "This tells me how many classes of the subject to place each week.",
    ("subjects", "semester"): "The semester tells me which subjects belong in this timetable.",
    ("subjects", "type"): "I need to know whether a subject is theory or a lab; they are placed differently.",
    ("subjects", "block_periods"): "This tells me how many periods in a row each class takes (labs are usually 2 or 3).",
    ("rooms", "seats"): "Seats decide which sections fit in a room.",
    ("labs", "rooms"): "Each lab needs its rooms so I know where the lab classes happen.",
    ("labs", "batch_limit"): "The batch limit is how many students one lab room takes at a time. It decides how many rooms and "
                             "teachers each lab class needs.",
    ("labs", "programme"): "The branch tells me which sections use this lab.",
    ("rooms", "department"): "The department tells me which sections should get this room first.",
    ("subjects", "short_name"): "The short name is what appears in the timetable cells.",
}
_WHY_CHECK = {"hours_mismatch": "If the hours do not add up, a teacher may get too many or too few classes.",
              "duplicate_id": "Two rows with the same ID would make me treat two people as one.",
              "lab_without_room": "A lab can only be placed in a room that is listed for it.",
              "room_subject_unknown": "I match lab rooms to subjects by code or short name; a name I do not know matches nothing."}


def word(key):
    return _WORDS.get(key, str(key or "").replace("_", " "))


def _who(row, sheet):
    keys = {"faculty": ("name", "department"), "sections": ("section",), "rooms": ("room",), "labs": ("lab_name",),
            "subjects": ("short_name", "subject_code", "programme"), "time_grid": ("year", "period")}.get(sheet, ())
    return " · ".join(str(row[k]) for k in keys if row.get(k) not in (None, ""))


def places(data, doubt, limit=8):
    """Where the doubt is: [{who, file, sheet, row}] for up to `limit` rows, the row numbers as in the coordinator's file."""
    out = []
    for n in doubt.get("rows", [])[:limit]:
        rows = data.get(doubt["sheet"]) or []
        if not 1 <= n <= len(rows):
            continue
        row = rows[n - 1]
        source = row.get("source") or {}
        out.append({"who": _who(row, doubt["sheet"]), "file": source.get("file") or "typed in chat",
                    "sheet": source.get("sheet") or "", "row": source.get("row") or ""})
    return out


def why(doubt):
    return _WHY.get((doubt["sheet"], doubt.get("key"))) or _WHY_CHECK.get(doubt["check"]) or (
        "I cannot build the timetable without it." if doubt["severity"] == "blocks" else "It may make the timetable wrong.")


def _what(doubt):
    n, sheet = len(doubt.get("rows", [])), doubt["sheet"]
    label = {"faculty": "teacher", "sections": "section", "subjects": "subject", "rooms": "room", "labs": "lab"}.get(sheet, "row")
    many = f"{n} {label}{'s' if n != 1 else ''}"
    if doubt["check"] == "blank_column":
        return f"{many} with no {word(doubt.get('key'))}"
    return doubt["question"].split("?")[0].split(". ")[0]


_SUGGEST = {("faculty", "theory_hours"): (0, "they teach labs only"), ("faculty", "lab_hours"): (0, "they teach no labs"),
            ("sections", "lab_batches"): (2, "the usual number"), ("labs", "batch_limit"): (30, "students per lab batch"),
            ("rooms", "seats"): (60, "a usual classroom")}
SKIP = {"type": "ignore", "reason": "skipped by the coordinator for now"}


def suggest(data, doubt, scope=None):
    """The program's suggested answer: (label, reply). A sensible default where there is one (0 hours, 30 per lab batch,
    60 seats, the scope's semester, 1 period for theory and 2 for labs, the code as short name); otherwise skip for now.
    Never a guessed name or value."""
    key, rows, accepts = doubt.get("key"), doubt.get("rows", []), doubt.get("accepts", [])
    if doubt["check"] == "blank_column":
        fixed = _SUGGEST.get((doubt["sheet"], key))
        if key == "semester" and (scope or {}).get("semester") and "fill_column" in accepts:
            fixed = (scope["semester"], "the semester we are building")
        if fixed and "fill_column" in accepts:
            return f"{fixed[0]} ({fixed[1]})", {"type": "fill_column", "value": fixed[0]}
        table = data.get(doubt["sheet"]) or []
        if key == "block_periods" and "set_cells" in accepts:
            cells = [{"row": n, "key": key, "value": 2 if "lab" in str(table[n - 1].get("type", "")).lower() else 1} for n in rows]
            return "1 for theory, 2 for labs", {"type": "set_cells", "cells": cells}
        if key == "short_name" and "set_cells" in accepts and all(table[n - 1].get("subject_code") for n in rows):
            cells = [{"row": n, "key": key, "value": table[n - 1]["subject_code"]} for n in rows]
            return "use the subject code", {"type": "set_cells", "cells": cells}
    if "ignore" in accepts:
        return "skip for now", SKIP
    return "you tell me", None


def card(data, doubt, number=None, scope=None):
    """The doubt as the coordinator sees it: what, a table of where, why it matters, and numbered ways to answer."""
    found = places(data, doubt)
    head = f"**{number}. " if number else "**"
    lines = [f"{head}{_what(doubt)}**" + (" (must be answered)" if doubt["severity"] == "blocks" else "")]
    if found:
        lines += ["", "| Who | File | Sheet | Row |", "|---|---|---|---|"]
        lines += [f"| {p['who']} | {p['file']} | {p['sheet']} | {p['row']} |" for p in found]
        if len(doubt.get("rows", [])) > len(found):
            lines.append(f"| … and {len(doubt['rows']) - len(found)} more | | | |")
    lines += ["", f"**Why it matters:** {why(doubt)}"]
    lines += ["", f"**My suggestion:** {suggest(data, doubt, scope)[0]}"]
    return "\n".join(lines)


def where(data, doubt):
    """Short 'where': the files and sheets the rows come from, and how many rows."""
    spots = []
    for p in places(data, doubt, limit=len(doubt.get("rows", []))):
        spot = " · ".join(x for x in (str(p["file"]).rsplit(".", 1)[0], str(p["sheet"])) if x)
        if spot not in spots:
            spots.append(spot)
    rows = len(doubt.get("rows", []))
    return (", ".join(spots[:2]) + (" …" if len(spots) > 2 else "")) + (f" ({rows} rows)" if rows > 1 else "")


def short(data, doubt):
    """One line for the list: what is wrong."""
    return _what(doubt) if doubt["check"] == "blank_column" else doubt["question"].split("?")[0].replace("\n", " ")[:140]


def doubt_list(data, doubts, scope=None, title="things to settle before building"):
    """All the doubts in one message: a table with a suggestion for each, and how to reply once. Returns (text, items)."""
    title = title.replace("things", "thing", 1) if len(doubts) == 1 else title
    items, lines = [], [f"I found **{len(doubts)} {title}**:", "", "| # | What | Where | My suggestion |", "|---|---|---|---|"]
    for n, d in enumerate(doubts, start=1):
        label, reply = suggest(data, d, scope)
        items.append({"number": n, "id": d["id"], "suggestion": reply})
        lines.append(f"| {n} | {short(data, d)} | {where(data, d)} | {label} |")
    lines += ["", "**Reply in one message:**", "- **ok** to accept all my suggestions, or",
              "- only what you want changed, for example *1: 25, 3: skip* (the rest take my suggestion)",
              "- **details 2** to see every row of one item"]
    return "\n".join(lines), items


def describe(data, doubt, reply):
    """One plain sentence saying exactly what `reply` will change, to ask the coordinator before doing it."""
    kind, n = reply.get("type"), len(doubt.get("rows", []))
    what = word(doubt.get("key"))
    if kind == "fill_column":
        return f"Set {what} to {reply.get('value')} for these {n} rows"
    if kind == "set_cells":
        cells = reply.get("cells") or []
        return "Set " + ", ".join(f"{word(c.get('key'))} = {c.get('value')} in row {c.get('row')}" for c in cells[:6])
    if kind == "remove":
        return f"Remove rows {', '.join(str(r) for r in reply.get('rows') or [])}"
    if kind == "merge":
        return f"Keep row {reply.get('keep')} and merge row {reply.get('drop')} into it"
    if kind == "add_rows":
        return f"Add {len(reply.get('rows') or [])} rows"
    if kind == "ignore":
        return f"Skip this for now: {_what(doubt)}"
    return f"Answer with {kind}"


def said_values(reply):
    """The values a coordinator must have said for `reply` to be their own answer (a 'skip' needs a skip word instead)."""
    kind = reply.get("type")
    if kind == "fill_column":
        return [reply.get("value")]
    if kind == "set_cells":
        return [c.get("value") for c in reply.get("cells") or []]
    if kind == "remove":
        return list(reply.get("rows") or [])
    if kind == "merge":
        return [reply.get("keep"), reply.get("drop")]
    return []
