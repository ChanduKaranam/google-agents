"""List faculty names that look like the same person, for the coordinator to confirm.

    python -m saptagiri_mcp.suggest_aliases
"""
import csv
import difflib
import sqlite3

from .config import ROOT

db = sqlite3.connect(ROOT / "data" / "timetable.db")
rows = db.execute("SELECT f.id,f.name,count(t.section) FROM faculty f JOIN teaching t ON t.faculty_id=f.id "
                  "GROUP BY f.id ORDER BY count(t.section) DESC, f.id").fetchall()
pairs = [(b, a) for i, a in enumerate(rows) for b in rows[i + 1:]
         if difflib.SequenceMatcher(None, a[0], b[0]).ratio() >= 0.87]
out = ROOT / "data" / "faculty_alias_suggestions.csv"
with out.open("w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["name_in_file", "agreed_name", "looks_like"])
    w.writerows([less[1], "", more[1]] for less, more in pairs)
print(len(pairs), "possible duplicates written to", out)
