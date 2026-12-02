"""Parsers: Excel/CSV → validated plain dicts. Rejected rows are collected,
never silently dropped. Mobile numbers are dropped at parse time and never
leave this module."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field

import openpyxl

from . import config


@dataclass
class ParseResult:
    rows: list = field(default_factory=list)
    rejects: list = field(default_factory=list)  # {source_row, reason, raw}

    def reject(self, source_row, reason, raw=""):
        self.rejects.append({"source_row": source_row, "reason": reason, "raw": str(raw)[:200]})


# ---------------------------------------------------------------- seating
def parse_afternoon(path=config.SEATING_XLSX) -> ParseResult:
    """Afternoon Session: one row per room with 5th/3rd sem section (merged cells
    forward-filled) and per-row student counts."""
    out = ParseResult()
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb["Afternoon Session"]
    cur5 = cur3 = None
    for i, r in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        slno, block, room, cap5, sec5, cap3, sec3 = (list(r) + [None] * 7)[:7]
        if room is None and sec5 is None and sec3 is None:
            continue
        room = str(room or "").strip().upper()
        if not room:
            continue
        # forward-fill merged section labels
        s5 = str(sec5).strip().upper() if sec5 not in (None, "") else None
        s3 = str(sec3).strip().upper() if sec3 not in (None, "") else None
        if s5:
            cur5 = s5
        if s3:
            cur3 = s3
        if not config.ROOM_RE.match(room):
            out.reject(i, f"bad room code {room!r}", r)
            continue
        if room in config.BUFFER_ROOMS or (cur5 and "BUFFER" in cur5) or (cur3 and "BUFFER" in cur3):
            out.rows.append({"row": i, "room": room, "buffer": True,
                             "sec5": None, "n5": 0, "sec3": None, "n3": 0})
            continue
        n5 = int(cap5 or 0)
        n3 = int(cap3 or 0)
        entry = {"row": i, "room": room, "buffer": False,
                 "sec5": cur5 if n5 > 0 else None, "n5": n5,
                 "sec3": cur3 if n3 > 0 else None, "n3": n3}
        for sec, n in ((entry["sec5"], n5), (entry["sec3"], n3)):
            if sec and not config.SECTION_RE.match(sec):
                out.reject(i, f"bad section code {sec!r}", r)
                entry = None
                break
            if sec and n <= 0:
                out.reject(i, f"non-positive count for {sec}", r)
                entry = None
                break
        if entry:
            out.rows.append(entry)
    return out


def parse_morning(path=config.SEATING_XLSX) -> ParseResult:
    """Morning Session: one row per room, student counts per seating group."""
    out = ParseResult()
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb["Morning Session"]
    header = [str(c).strip() if c else "" for c in next(ws.iter_rows(min_row=1, max_row=1, values_only=True))]
    col_groups = {}
    for idx, h in enumerate(header):
        if h in config.MORNING_GROUPS:
            col_groups[idx] = config.MORNING_GROUPS[h]
    for i, r in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        room = str(r[1] or "").strip().upper() if len(r) > 1 else ""
        if not room:
            continue
        if not config.ROOM_RE.match(room):
            out.reject(i, f"bad room code {room!r}", r)
            continue
        groups = []
        for idx, (sem, grp, disp) in col_groups.items():
            v = r[idx] if idx < len(r) else None
            if v in (None, ""):
                continue
            try:
                n = int(v)
            except (TypeError, ValueError):
                out.reject(i, f"non-numeric count {v!r} for {grp}", r)
                continue
            if n <= 0:
                out.reject(i, f"non-positive count {n} for {grp}", r)
                continue
            groups.append({"semester": sem, "group": grp, "display": disp, "students": n})
        out.rows.append({"row": i, "room": room, "groups": groups})
    return out


# ---------------------------------------------------------------- faculty
_PHONE_RE = re.compile(r"\d{10}")


def parse_faculty(path=config.FACULTY_XLSX) -> ParseResult:
    """Faculty list. Header at row 7; data to ~504; 'PG' block below with its own
    numbering. Mobile numbers are DROPPED here and never stored or logged."""
    out = ParseResult()
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb[wb.sheetnames[0]]
    in_pg = False
    for i, r in enumerate(ws.iter_rows(min_row=8, values_only=True), start=8):
        a = str(r[0]).strip() if r[0] not in (None, "") else ""
        name = str(r[1]).strip() if len(r) > 1 and r[1] not in (None, "") else ""
        if a.upper().startswith("PG"):
            in_pg = True
            continue
        if not name:
            continue
        desig = str(r[2]).strip() if len(r) > 2 and r[2] else ""
        dept = str(r[3]).strip() if len(r) > 3 and r[3] else ""
        if _PHONE_RE.search(name) or _PHONE_RE.search(desig) or _PHONE_RE.search(dept):
            out.reject(i, "field looks like a phone number", "<redacted>")
            continue
        d_up = desig.upper()
        out.rows.append({
            "row": i,
            "name": name,
            "name_normalized": config.norm(name),
            "designation": desig,
            "department": dept.upper(),
            "is_hod": "HOD" in d_up or "HEAD" in d_up,
            "is_director": "DIRECTOR" in d_up,
            "pg_block": in_pg,
        })
    return out


# ---------------------------------------------------------------- timetable
def parse_timetable(path=config.TIMETABLE_CSV) -> ParseResult:
    out = ParseResult()
    with open(path, newline="", encoding="utf-8") as f:
        for i, row in enumerate(csv.DictReader(f), start=2):
            try:
                sem = int(row["semester"])
                date = row["date"].strip()
                st, et = row["start_time"].strip(), row["end_time"].strip()
                if not (config.DATE_MIN <= date <= config.DATE_MAX):
                    raise ValueError(f"date {date} outside exam window")
                if st >= et:
                    raise ValueError(f"start {st} not before end {et}")
                if row["mode"] not in ("offline", "online"):
                    raise ValueError(f"bad mode {row['mode']!r}")
                bg = row["branch_group"].strip()
                branches = (["CSE", "AIML", "ADS", "DAS", "ECE", "EEE"] if bg == "ALL"
                            else [config.BRANCH_ALIASES.get(config.norm(b), b.upper())
                                  for b in bg.split("+")])
                out.rows.append({
                    "row": i, "semester": sem, "branch_group": bg, "branches": branches,
                    "date": date, "day": row["day"].strip(),
                    "start_time": st, "end_time": et, "mode": row["mode"],
                    "slot_info": row.get("slot_info", "").strip(),
                    "course_codes": [c.strip() for c in row["course_codes"].split("/") if c.strip()],
                    "course_name": row["course_name"].strip(),
                    "note": row.get("note", "").strip(),
                })
            except Exception as e:  # noqa: BLE001 — collected, not dropped
                out.reject(i, str(e), row)
    return out
