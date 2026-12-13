"""The AI reads typed or pasted text and text files into our format (TB-04i).

Text has no cell addresses to cite, so the check is different: the AI gives each row's line number and its
values, and the program keeps a value only if it really appears in that line (or in a heading line the AI
names as context). A value the AI made up is dropped and noted. Then the same steps as for Excel: every
non-empty line must be a row or have a skip reason, the verifier runs, and rows that fail go back to the AI
once. The AI never grades its own work, and the coordinator still confirms the result.

`ask(prompt)` is any function that sends the prompt to a model and returns its text, so tests use a fake.
"""
import os
import re

from timetable_builder.engine.data.data_format import SHEETS
from timetable_builder.engine.reading.ai_conversion import _fixable, _parse
from timetable_builder.engine.reading.reading_helpers import LIST_KEYS, clean_value, codes_from, note, to_number
from timetable_builder.engine.reading.row_verifier import NUMBERS, verify

_TEXT_FILES = {".txt", ".csv", ".md"}


def _lines(text):
    """{line number: text} for every non-empty line; numbers count the blank lines too."""
    return {n: line.strip() for n, line in enumerate(str(text).splitlines(), start=1) if line.strip()}


def build_prompt(lines, redo=None):
    """The question for the model. `redo` ({line: [reasons]}) asks it to convert only those lines again."""
    kinds = "\n".join(f"- {kind}: " + ", ".join(key + ("*" if needed else "") for key, needed in columns)
                      for kind, columns in SHEETS.items())
    out = [
        "You convert typed text from a university timetable coordinator into our format.",
        "Our format (* means needed):", kinds,
        "Reply with JSON only:",
        '{"kind": "<one of the kinds above>",',
        ' "rows": [{"line": <line number>, "context": [<heading line numbers>], "values": {"<our column>": <value>}}],',
        ' "skipped": [{"line": <line number>, "reason": "<why this line is not data>"}]}',
        "Rules:",
        "- Copy each value exactly as it is written in the line (numbers as numbers). The program drops any value it cannot find in the line.",
        "- A value written only in a heading line, such as the department, needs that heading's number in context.",
        "- Use only our column names. Leave a column out if the text does not say it. Never guess.",
        "- Every line must be in rows or in skipped.",
    ]
    if redo:
        out.append("Convert ONLY these lines again, because the program found problems with them:")
        out += [f"- line {n}: " + "; ".join(reasons) for n, reasons in sorted(redo.items())]
    out.append("Text:")
    out += [f"{n}: {line}" for n, line in lines.items()]
    return "\n".join(out)


def _norm(text):
    return re.sub(r"\s+", " ", re.sub(r"[.,;:]", " ", str(text))).strip().casefold()


def _number_in(number, text):
    shown = str(int(number)) if float(number).is_integer() else repr(float(number))
    return re.search(rf"(?<![\d.]){re.escape(shown)}(?!\d|\.\d)", text) is not None


def _found(kind, key, raw, texts):
    """Is `raw` written in one of `texts`? Numbers must match a whole number, text must appear as written."""
    if key in NUMBERS.get(kind, ()):
        number = to_number(raw)
        return isinstance(number, (int, float)) and any(_number_in(number, t) for t in texts)
    if key in LIST_KEYS.get(kind, ()):
        codes = codes_from(", ".join(raw) if isinstance(raw, list) else raw)
        return bool(codes) and all(any(_norm(c) in _norm(t) for t in texts) for c in codes)
    return bool(_norm(raw)) and any(_norm(raw) in _norm(t) for t in texts)


def _read_reply(reply, lines, file):
    """Turn a parsed reply into ({line: (row, notes)}, {line: reason})."""
    kind, columns = reply["kind"], {key for key, _ in SHEETS[reply["kind"]]}
    rows, skipped = {}, {}
    for item in reply.get("rows") or []:
        if not isinstance(item, dict) or item.get("line") not in lines or item["line"] in rows:
            continue
        number, values, notes = item["line"], {}, []
        context = [c for c in (item.get("context") or []) if c in lines]
        texts = [lines[number]] + [lines[c] for c in context]
        for key, raw in (item.get("values") or {}).items():
            if key not in columns:
                notes.append(note("bad_value", None, number, f"{key} is not one of our columns"))
            elif not _found(kind, key, raw, texts):
                notes.append(note("not_in_text", None, number, f"{raw!r} is not written in line {number} (for {key})"))
            else:
                values[key] = clean_value(kind, key, raw)
        if values:
            rows[number] = ({**{k: v for k, v in values.items() if v is not None},
                             "source": {"file": file, "sheet": None, "row": number}}, notes)
    for item in reply.get("skipped") or []:
        if isinstance(item, dict) and item.get("line") in lines:
            skipped[item["line"]] = str(item.get("reason", ""))
    return rows, skipped


def _score(kind, row, notes):
    return len(_fixable(kind, row)) + len(notes)


def read_text(text, ask, name="typed text"):
    """Convert `text` (typed in chat, or the contents of a text file). Returns
    {"kind", "rows", "problems", "notes", "asked"}, like ai_conversion.convert_sheet; a row's source row is
    its line number.

    ponytail: one row per line, one kind per text, the whole text in one prompt, and this repeats the
    ask-check-retry steps of ai_conversion.convert_sheet instead of sharing them.
    """
    lines = _lines(text)
    if not lines:
        return {"kind": None, "rows": [], "problems": [], "notes": [note("not_read", None, None, "the text is empty")], "asked": 0}
    asked = 0

    def attempt(redo=None):
        nonlocal asked
        asked += 1
        reply = _parse(ask(build_prompt(lines, redo)))
        return (reply, *_read_reply(reply, lines, name)) if reply else (None, {}, {})

    reply, rows, skipped = attempt()
    kind = reply["kind"] if reply else None

    def weak(number):
        if number in rows:
            row, notes = rows[number]
            return [n["reason"] for n in notes] + [p["reason"] for p in _fixable(kind, row)]
        return [] if number in skipped else ["no row and no reason was given"]

    redo = {n: weak(n) for n in lines if weak(n)} if reply else {n: ["the reply could not be read"] for n in lines}
    if redo:
        again, more_rows, more_skipped = attempt(redo)
        if again and (kind is None or again["kind"] == kind):
            kind = again["kind"]
            for number in redo:
                old, new = rows.get(number), more_rows.get(number)
                if new and (old is None or _score(kind, *new) <= _score(kind, *old)):
                    rows[number] = new
                    skipped.pop(number, None)
                elif number in more_skipped and old is None:
                    skipped[number] = more_skipped[number]

    notes = []
    for number in lines:
        if number in rows:
            notes += rows[number][1]
        elif number in skipped:
            notes.append(note("ai_skipped", None, number, skipped[number]))
        else:
            notes.append(note("not_converted", None, number, "the AI gave no row and no reason for it"))
    data = [rows[n][0] for n in lines if n in rows]
    if kind == "faculty":  # temporary IDs in file order; combining renumbers them
        data = [{"faculty_id": f"T{i:03d}", **row} for i, row in enumerate(data, start=1)]
    return {"kind": kind, "rows": data, "problems": verify(kind, data) if kind else [], "notes": notes, "asked": asked}


def text_reader(ask):
    """A reader for the router's `readers={"text": text_reader(ask)}`: reads .txt, .csv and .md files."""
    def read(path):
        if os.path.splitext(str(path))[1].lower() not in _TEXT_FILES:
            raise ValueError(f"not a text file: {path}")
        with open(path, encoding="utf-8", errors="replace") as handle:
            return read_text(handle.read(), ask, os.path.basename(str(path)))
    return read
