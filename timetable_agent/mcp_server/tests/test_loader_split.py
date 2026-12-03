"""The loader's parse and write halves, which the Firestore path reuses (TICKET-001)."""
import os
import sqlite3

import pytest

from saptagiri_mcp.loader import build, tables_from_workbook, write_sqlite

XLSX = os.environ.get("SOET_XLSX", "")
pytestmark = pytest.mark.skipif(not os.path.exists(XLSX), reason="set SOET_XLSX to the timetable workbook")
TABLES = ("timetable_version", "section", "subject", "faculty", "teaching", "class_slot", "app_user", "data_note")


def dump(path):
    with sqlite3.connect(path) as db:
        return {t: sorted(map(repr, db.execute(f"SELECT * FROM {t}"))) for t in TABLES}


def test_build_equals_write_sqlite_of_tables(tmp_path):
    build(XLSX, tmp_path / "a.db")
    write_sqlite(tmp_path / "b.db", tables_from_workbook(XLSX))
    assert dump(tmp_path / "a.db") == dump(tmp_path / "b.db")
