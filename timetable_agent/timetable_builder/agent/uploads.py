"""Files a coordinator attaches in Gemini Enterprise, turned back into files our readers know.

Gemini Enterprise does not pass an Excel file as it is: it sends each sheet as a CSV in the message, with a marker such as
`<start_of_user_uploaded_file: Staff.xlsx_Sheet1_CSE.csv, original_filename: Staff.xlsx, sheet_name: CSE>` (seen 10 Dec 2026).
`collect` finds the files in a message; `materialize` writes them to a folder, putting the sheets of one Excel file back into one
workbook. Reading the real sample files this way gives exactly the same data as reading the Excel files directly.
"""
import csv
import io
import os
import re

import openpyxl

from timetable_builder.ui.screens import is_action_part

_MARK = re.compile(r"<start_of_user_uploaded_file:\s*(?P<name>[^,>]+?)\s*(?:,\s*original_filename:\s*(?P<original>[^,>]+?)\s*)?"
                   r"(?:,\s*sheet_name:\s*(?P<sheet>[^>]+?)\s*)?>")
_NUMBER = re.compile(r"-?(0|[1-9]\d*)(\.\d+)?")


def collect(parts):
    """[{name, original, sheet, mime, data}] for every attached file in the message parts, in order. `data` is None when the message
    only names the file and its bytes are a stored file (artifact) to be loaded."""
    files, meta = [], {}

    def stored_only():  # a marker with no bytes after it: the file was kept as a stored file (artifact) instead
        if meta:
            files.append({"name": meta["name"], "original": meta.get("original") or "", "sheet": meta.get("sheet") or "", "mime": "",
                          "data": None})

    for part in parts or []:
        text = getattr(part, "text", None)
        if text:
            found = _MARK.search(text)
            if found:
                stored_only()
                meta = {k: (v or "").strip() for k, v in found.groupdict().items()}
            elif "<end_of_user_uploaded_file" in text:
                stored_only()
                meta = {}
            continue
        blob = getattr(part, "inline_data", None)
        if blob is None or blob.data is None or is_action_part(part):  # a button press, not a file
            continue
        name = meta.get("name") or getattr(blob, "display_name", None) or "upload"
        files.append({"name": name, "original": meta.get("original") or "", "sheet": meta.get("sheet") or "",
                      "mime": blob.mime_type or "", "data": blob.data})
        meta = {}
    stored_only()
    return files


def _cell(text):
    return (float(text) if "." in text else int(text)) if _NUMBER.fullmatch(text) else text


def _rows(data):
    return [[_cell(v) if v != "" else None for v in row] for row in csv.reader(io.StringIO(data.decode("utf-8-sig", errors="replace")))]


def _safe(name):
    return os.path.basename(name.replace("\\", "/")) or "upload"


def materialize(files, folder):
    """Write the files to `folder`; returns [(path, label)] with one entry per original file (label = the name the coordinator knows)."""
    books, order, out = {}, [], []
    for f in files:
        if f["data"] is None:
            continue
        is_csv = f["mime"] == "text/csv" or f["name"].lower().endswith(".csv")
        if is_csv:
            original = f["original"] or f["name"]
            if original not in books:
                books[original] = openpyxl.Workbook()
                books[original].remove(books[original].active)
                order.append(("book", original))
            title = (f["sheet"] or os.path.splitext(_safe(f["name"]))[0])[:31]
            sheet = books[original].create_sheet(title)
            for row in _rows(f["data"]):
                sheet.append(row)
        else:
            path = os.path.join(folder, _safe(f["name"]))
            with open(path, "wb") as handle:
                handle.write(f["data"])
            order.append(("file", (path, _safe(f["name"]))))
    for kind, item in order:
        if kind == "file":
            out.append(item)
            continue
        base = os.path.splitext(_safe(item))[0]
        path = os.path.join(folder, base + ".xlsx")
        books[item].save(path)
        out.append((path, _safe(item)))
    return out
