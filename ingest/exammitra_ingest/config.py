"""ExamMitra ingest configuration — single source of truth for constants."""

from __future__ import annotations

import os
import re
from pathlib import Path

PROJECT_ID = os.environ.get("GOOGLE_CLOUD_PROJECT", "ge-standard-trail")
DATABASE_ID = os.environ.get("EXAMMITRA_DB", "exammitra")
REGION = "asia-south1"

ROOT = Path(__file__).resolve().parents[2]  # ~/Documents/exammitra
RAW = ROOT / "data" / "raw"
CLEAN = ROOT / "data" / "clean"
REPORTS = ROOT / "data" / "reports"

SEATING_XLSX = RAW / "Seating Plan-IA2.xlsx"
FACULTY_XLSX = RAW / "UPDATED SoET Faculty List 30_11_2026.xlsx"
TIMETABLE_CSV = CLEAN / "exam_timetable_IA2.csv"

EXAM_ID = "IA2-2026-27"
EXAM_NAME = "Internal Assessment 2 (IA2), AY 2026-27"
EXAM_START = "2026-12-07"
EXAM_END = "2026-12-15"
TZ = "Asia/Kolkata"

# --- validation ---------------------------------------------------------
ROOM_RE = re.compile(r"^[AB]\d{3,4}$")
SECTION_RE = re.compile(r"^[35](CSE|AIML|ADS|DAS)\d{2}$")
DATE_MIN, DATE_MAX = "2026-12-07", "2026-12-15"

BUFFER_ROOMS = {"B1216"}

# Morning sheet column → (semester, branch_group key, display)
MORNING_GROUPS = {
    "CSE - P": (1, "CSE-P", "1st Sem CSE - P"),
    "CSE - E": (1, "CSE-E", "1st Sem CSE - E"),
    "CSE- Non IBM": (1, "CSE-NonIBM", "1st Sem CSE - Non IBM"),
    "DS": (1, "DS", "1st Sem DS"),
    "ADS": (1, "ADS", "1st Sem ADS"),
    "AIML": (1, "AIML", "1st Sem AIML"),
    "ECE": (1, "ECE", "1st Sem ECE"),
    "EEE": (1, "EEE", "1st Sem EEE"),
    "3rd Sem ECE": (3, "ECE", "3rd Sem ECE"),
    "5th Sem ECE": (5, "ECE", "5th Sem ECE"),
    "3rd Sem EEE": (3, "EEE", "3rd Sem EEE"),
    "5th Sem EEE": (5, "EEE", "5th Sem EEE"),
}

# Branch aliases (normalized form → canonical dept code)
BRANCH_ALIASES = {
    "cseds": "DAS", "cse-ds": "DAS", "ds": "DAS", "das": "DAS",
    "aids": "ADS", "ai&ds": "ADS", "aid": "ADS", "ads": "ADS",
    "ai&ml": "AIML", "aiml": "AIML", "ml": "AIML",
    "cse": "CSE", "ece": "ECE", "eee": "EEE",
}

DEPARTMENTS = {
    "CSE": ("Computer Science and Engineering", ["cs", "computer science"]),
    "AIML": ("Artificial Intelligence and Machine Learning", ["ai&ml", "ai ml", "machine learning"]),
    "ADS": ("Artificial Intelligence and Data Science", ["aids", "ai&ds", "ai ds"]),
    "DAS": ("Computer Science and Engineering (Data Science)", ["cse-ds", "cseds", "ds", "data science"]),
    "ECE": ("Electronics and Communication Engineering", ["electronics"]),
    "EEE": ("Electrical and Electronics Engineering", ["electrical"]),
}

DATA_GAPS = [
    ("roll_number_seating", "No roll-number-level seating data; students should be guided by their section."),
    ("invigilators", "No invigilation duty data has been provided yet."),
    ("proctors_flying_squad", "No exam proctor or flying-squad data has been provided yet."),
    ("online_slot_allocation", "No allocation of students to online-test slots has been provided."),
    ("online_test_venue", "The venue (if any) for online tests is not specified."),
    ("ece_eee_afternoon_seating", "No seating data exists for the ECE/EEE afternoon exams (15 Dec Life Skills 3rd sem; 12 Dec Digital Marketing 5th sem)."),
    ("cse_p_e_nonibm_meaning", "The meanings of 1st-sem groups CSE-P, CSE-E and CSE-Non IBM are unknown."),
    ("seating_daily_validity", "It is unknown whether the same seating plan applies on every exam day."),
]

EMBED_MODEL = "text-embedding-005"
EMBED_DIM = 768


def room_sort_key(room: str):
    """Numeric-aware ordering: B615 < B1016 (not alphabetical)."""
    return (room[0], int(room[1:]))


def floor_of(room: str) -> int:
    """Floor = the digits before the last two (A1203 -> 12, B106 -> 1)."""
    digits = room[1:]
    return int(digits[:-2]) if len(digits) > 2 else 0


def block_of(room: str) -> str:
    return "A-Block" if room.startswith("A") else "B-Block"


def norm(s: str) -> str:
    """Normalization used for aliases and fuzzy keys: lowercase, no spaces/hyphens."""
    return re.sub(r"[\s\-_./]+", "", str(s or "").lower())


def section_alias_variants(code: str) -> list[str]:
    """'3CSE05' -> 3cse05, 3cse5, '3 cse 05', '3-cse-05', '3cse 5'…(normalized)."""
    m = re.match(r"^([35])(CSE|AIML|ADS|DAS)(\d{2})$", code)
    if not m:
        return [norm(code)]
    sem, br, num = m.groups()
    nz = str(int(num))  # no leading zero
    outs = set()
    for n in (num, nz):
        for sep in ("", " ", "-"):
            outs.add(norm(f"{sem}{sep}{br}{sep}{n}"))
    return sorted(outs)
