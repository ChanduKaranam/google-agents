"""The data as ONE editable Excel file for the coordinator: every sheet in our format, problems coloured where they are.

Red cells must be fixed before building; yellow cells should be checked. Each coloured cell has its remark in the row's Remark
column and as a cell note, in plain words (what is wrong, why it matters, the suggestion). The coordinator fixes the file and
uploads it back: `is_review_file` tells the reader to REPLACE the data with the file's sheets (not merge), the data is checked
again, and a new file is made in which only what is still open is coloured.

Layout of a data sheet: row 1 plain names, row 2 our column keys (grey; the reader finds the header there), data from row 3.
"""
import re

import openpyxl
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill

from timetable_builder.engine.data import doubt_words
from timetable_builder.engine.data.data_format import SHEETS, needed

MARK = "Timetable data - review file"
README = "Read me"
RED = PatternFill("solid", fgColor="FFC7CE")
YELLOW = PatternFill("solid", fgColor="FFEB9C")
_HEAD = PatternFill("solid", fgColor="D9E1F2")
_FIRST_DATA_ROW = 3
_ORDER = ("faculty", "subjects", "sections", "rooms", "labs", "time_grid")


def sheet_title(kind):
    return kind.replace("_", " ").capitalize()


def _text(value):
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    return value


def is_review_file(sheet_names):
    return README in sheet_names


def _remark(data, doubt, scope):
    label = "MUST FIX" if doubt["severity"] == "blocks" else "CHECK"
    if doubt["check"] == "blank_column":
        what = f"{doubt_words.word(doubt.get('key')).capitalize()} is blank."
    else:
        what = doubt["question"].replace("\n", " ")
    hint, reply = doubt_words.suggest(data, doubt, scope)
    tip = f" Suggestion: {hint}." if reply and reply != doubt_words.SKIP else ""
    return f"{label}: {what} {doubt_words.why(doubt)}{tip}"


def _suggested_values(data, doubt, scope):
    """{row: value} the program can fill in for a blank column (the suggestion), or {} when there is none."""
    if doubt["check"] != "blank_column":
        return {}
    _, reply = doubt_words.suggest(data, doubt, scope)
    if not reply or reply.get("type") == "ignore":
        return {}
    if reply["type"] == "fill_column":
        return {n: reply["value"] for n in doubt.get("rows", [])}
    return {c["row"]: c["value"] for c in reply.get("cells") or [] if c.get("key") == doubt.get("key")}


def marks(data, doubts, scope=None):
    """{(kind, row_index): [(key or None, severity, remark, filled)]} for every open doubt, and the blank hours taken as 0.
    `filled` is the suggested value written into a blank cell (shown yellow), or None."""
    out = {}
    for d in doubts:
        filled = _suggested_values(data, d, scope)
        for n in d.get("rows", []):
            if 1 <= n <= len(data.get(d["sheet"]) or []):
                key = d.get("key") if d.get("key") in {k for k, _ in SHEETS[d["sheet"]]} else None
                if n in filled:
                    remark = (f"SUGGESTED: {doubt_words.word(key).capitalize()} was blank, so I filled in {filled[n]}. "
                              f"{doubt_words.why(d)} Change it if it is wrong.")
                    out.setdefault((d["sheet"], n), []).append((key, "ask", remark, filled[n],
                                                                f"CHECK: {_word(key)} filled in as {filled[n]}"))
                else:
                    out.setdefault((d["sheet"], n), []).append((key, d["severity"], _remark(data, d, scope), None, _short(d)))
    for n, row in enumerate(data.get("faculty") or [], start=1):
        for key in row.get("taken_as_zero") or []:
            kind = "theory" if key == "theory_hours" else "labs"
            out.setdefault(("faculty", n), []).append(
                (key, "ask", f"CHECK: {doubt_words.word(key).capitalize()} was blank, so I took it as 0 (teaches no {kind}). "
                             f"Change it if they do teach {kind}.", None, f"CHECK: {_word(key)} taken as 0"))
    return out


def _word(key):
    return doubt_words.word(key).capitalize() if key else "Row"


def _short(doubt):
    """The remark column's few words; the full reason is in the note on the coloured cell."""
    label = "MUST FIX" if doubt["severity"] == "blocks" else "CHECK"
    if doubt["check"] == "blank_column":
        return f"{label}: {_word(doubt.get('key'))} blank"
    first = re.split(r"(?<=[a-z0-9)]{3})[.?]\s", doubt["question"].replace("\n", " "))[0].rstrip(".?")  # not at "Ms." or "Dr."
    return f"{label}: {first[:70] + '…' if len(first) > 70 else first}"


def _fit(page, columns):
    """Each column as wide as its longest value (within limits), so rows stay one line and nothing is oversized."""
    for c, (low, high) in enumerate(columns, start=1):
        letter = openpyxl.utils.get_column_letter(c)
        longest = max((len(str(cell.value)) for cell in page[letter] if cell.value is not None), default=0)
        page.column_dimensions[letter].width = max(low, min(high, longest + 2))


def write_review_file(path, data, doubts, scope=None, missing=()):
    """Write the review file to `path`. Returns {"path", "red", "yellow", "sheets": {title: {"red", "yellow"}}}."""
    found = marks(data, doubts, scope)
    book = openpyxl.Workbook()
    readme = book.active
    readme.title = README
    counts = {}
    for kind in _ORDER:
        if kind == "labs" and not data.get("labs"):
            continue  # lab rooms are named in the Rooms sheet's Used for column now; a Labs sheet only when a file had one
        keys = [k for k, _ in SHEETS[kind]]
        page = book.create_sheet(sheet_title(kind))
        remark_col = len(keys) + 1
        page.append([doubt_words.word(k).capitalize() + (" *" if k in needed(kind) else "") for k in keys] + ["Remark"])
        page.append(keys + ["remark"])
        for cell in page[1]:
            cell.font, cell.fill = Font(bold=True), _HEAD
        for cell in page[2]:
            cell.font = Font(color="808080", size=8)
        red = yellow = 0
        for n, row in enumerate(data.get(kind) or [], start=1):
            line = n + _FIRST_DATA_ROW - 1
            for c, key in enumerate(keys, start=1):
                page.cell(line, c, _text(row.get(key)))
            notes = found.get((kind, n), [])
            if notes:
                page.cell(line, remark_col, "; ".join(dict.fromkeys(s for *_, s in notes)))
            for key, severity, remark, filled, _short_text in notes:
                if filled is not None and key:
                    page.cell(line, keys.index(key) + 1, _text(filled))
                fill = RED if severity == "blocks" else YELLOW
                red, yellow = red + (fill is RED), yellow + (fill is YELLOW)
                cell = page.cell(line, keys.index(key) + 1 if key else 1)
                if cell.fill is not RED:  # red wins when a cell has both
                    cell.fill = fill
                cell.comment = Comment(remark if not cell.comment else cell.comment.text + "\n" + remark, "Timetable Builder")
        page.freeze_panes = "A3"
        _fit(page, [(6, 35)] * len(keys) + [(10, 90)])
        counts[sheet_title(kind)] = {"red": red, "yellow": yellow, "rows": len(data.get(kind) or [])}
    total_red, total_yellow = sum(c["red"] for c in counts.values()), sum(c["yellow"] for c in counts.values())
    lines = [[MARK], [],
             ["How to use this file"],
             ["1. Open each sheet. Fix the RED cells (must fix) and look at the YELLOW cells (please check)."],
             ["   Some yellow cells were blank: I filled in a suggestion. Keep it, or type the right value."],
             ["2. The Remark column says what is wrong in a few words. Point at a coloured cell to read its note: why it matters."],
             ["3. You can also add, change or delete rows. Keep the first two rows of each sheet as they are."],
             ["4. Upload this file back in the chat and say 'updated'. I check it again and send a new file with only what is left."],
             [],
             ["Scope", " · ".join(str(x) for x in ((scope or {}).get("academic_year"), (scope or {}).get("year") and f"year {scope['year']}",
                                                    (scope or {}).get("semester") and f"semester {scope['semester']}") if x) or "not given yet"],
             [], ["Sheet", "Rows", "Red (must fix)", "Yellow (check)"]]
    lines += [[title, c["rows"], c["red"], c["yellow"]] for title, c in counts.items()]
    if missing:
        lines += [[], ["Still missing: " + ", ".join(sheet_title(m) for m in missing) + ". Fill those sheets (one row each)."]]
    for line in lines:
        readme.append(line)
    readme["A1"].font = Font(bold=True, size=14)
    readme["A3"].font = Font(bold=True)
    readme.column_dimensions["A"].width = 30
    for col in "BCD":
        readme.column_dimensions[col].width = 18
    book.save(path)
    return {"path": path, "red": total_red, "yellow": total_yellow, "sheets": counts}
