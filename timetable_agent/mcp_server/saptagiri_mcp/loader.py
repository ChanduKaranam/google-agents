"""Load the SOET timetable workbook into SQLite (local) or Firestore (deployed).

    python -m saptagiri_mcp.loader "/path/to/SOET TT.xlsx" [--anonymize]
    python -m saptagiri_mcp.loader "/path/to/SOET TT.xlsx" --firestore --version-id ID [--publish] [--users CSV]

--anonymize replaces faculty names, for test deployments.
data/users.csv (email,role,section,batch,faculty_name) adds sign-in accounts.
"""
import csv
import re
import sqlite3
import sys
from pathlib import Path


from .names import clean_name, faculty_key

HERE = Path(__file__).parent
SLOTS = {2: ("08:30", "09:30"), 3: ("09:30", "10:30"), 5: ("10:45", "11:45"), 6: ("11:45", "12:45"),
         8: ("13:45", "14:40"), 9: ("14:40", "15:35"), 10: ("15:35", "16:30")}
DAYS = {"MON": (1, "Monday"), "TUE": (2, "Tuesday"), "WED": (3, "Wednesday"),
        "THU": (4, "Thursday"), "THUR": (4, "Thursday"), "FRI": (5, "Friday")}
# Section codes in the file use short forms for two programmes.
PROGRAMMES = {"AML": "AIML", "ADS": "AIDS"}
LABS = {"PSCL", "MATL", "PHYL", "CAEGL", "BECL"}


def split_faculty(text):
    """Return ([(batch, name)], note). Batch is '' when the file does not say."""
    text = " ".join(text.split())
    tags = list(re.finditer(r"\bB\s?([12])\b\s*[-:]*", text))
    if not tags:
        return [("", clean_name(text))] if clean_name(text) else [], None
    found = []
    for i, tag in enumerate(tags):
        end = tags[i + 1].start() if i + 1 < len(tags) else len(text)
        part = text[tag.end():end].strip(" -/:")
        if part:
            found.append(("B" + tag.group(1), part))
    people, note = [], None
    for batch, part in found:
        names = [clean_name(n) for n in re.split(r"\band\b|&|,", part) if clean_name(n)]
        if len(names) > 1:
            batch, note = "", f"Batch unclear in faculty text: {text}"
        people += [(batch, n) for n in names]
    if len({b for b, _ in people if b}) < 2 and note is None:
        note = f"Only one lab batch named: {text}"
    return people, note


def split_rooms(text, is_lab):
    rooms = ["A" + n if p.upper() == "A" else "B" + n if p.upper() == "B" else n
             for p, n in re.findall(r"\b([AB])\s?-?\s?(\d{3,4})\b", text, re.I)]
    if is_lab and len(rooms) == 2:
        return None, rooms[0], rooms[1]
    return ("/".join(rooms) or None), None, None


def parse(path):
    import openpyxl  # dev-only: the server imports this module for write_sqlite
    wb = openpyxl.load_workbook(path, data_only=True)
    sections, subjects, slots, teaching, notes, names = [], {}, [], [], [], {}
    for ws in wb:
        span = {(m.min_row, m.min_col): m.max_col for m in ws.merged_cells.ranges}

        def val(r, c):
            v = ws.cell(r, c).value
            return "" if v in (None, "") else str(v).strip()

        starts = [r for r in range(1, ws.max_row + 1)
                  if any("Class Advisor Name" in val(r, c) for c in (1, 2))]
        for i, start in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else ws.max_row + 1
            header = " ".join(val(r, c) for r in range(max(1, start - 1), start + 2) for c in range(1, 14))
            found = re.search(r"Section\s*:?\s*([0-9]?\s*[A-Z]+\s*[0-9]+)", header)
            if not found:
                notes.append(f"Block without section code: sheet {ws.title} row {start}")
                continue
            sec = found.group(1).replace(" ", "")
            programme = re.sub(r"\d", "", sec)
            programme = PROGRAMMES.get(programme, programme)
            advisor = next((val(start, c) for c in range(2, 8)
                            if val(start, c) and "Section" not in val(start, c)), None)
            sections.append((sec, programme, "Physics" if ws.title == "PC" else "Electronics", advisor))
            for r in range(start, end):
                label = val(r, 1).upper().replace(".", "")
                if label == "COURSE ALLOCATION":
                    break
                if label not in DAYS:
                    continue
                order, day = DAYS[label]
                for col in SLOTS:
                    code = val(r + 1, col).upper()
                    if not code:
                        continue
                    last = span.get((r + 1, col), col)
                    cols = [k for k in SLOTS if col <= k <= last]
                    if code in LABS and len(cols) == 1:
                        cols.append(min(k for k in SLOTS if k > col))
                    room_text = ""
                    for rc in range(col, 1, -1):
                        if rc in (4, 7):
                            break
                        if val(r, rc):
                            room_text = val(r, rc)
                            break
                    room = split_rooms(room_text, code in LABS)
                    if not any(room):
                        notes.append(f"No room: {sec} {day} {SLOTS[col][0]} {code}")
                    slots += [(sec, day, order, *SLOTS[k], code, *room) for k in cols]
            for r in range(start, end):
                if not (re.match(r"^\d+(\.0)?$", val(r, 1)) and val(r, 6)):
                    continue
                code = val(r, 6).upper()
                subjects[(sec, code)] = (val(r, 3) or None, val(r, 2) or None)
                people, note = split_faculty(val(r, 7))
                if note:
                    notes.append(f"{sec} {code}: {note}")
                for batch, name in people:
                    names.setdefault(faculty_key(name), name)
                    teaching.append((sec, code, batch, faculty_key(name)))
    return sections, subjects, slots, teaching, notes, names


def anonymize(db_path):
    """Replace every faculty name and ID, and drop other free text that holds names."""
    db = sqlite3.connect(db_path)
    ids = [r[0] for r in db.execute("SELECT id FROM faculty ORDER BY id")]
    for n, old in enumerate(ids):
        # Letters, not digits: faculty_key ignores digits, so numbered names would all look alike.
        code = "".join(chr(65 + n // 26 ** i % 26) for i in (2, 1, 0))
        name = f"Faculty {code}"
        new = faculty_key(name)
        db.execute("UPDATE faculty SET id=?, name=? WHERE id=?", (new, name, old))
        for table in ("teaching", "app_user"):
            db.execute(f"UPDATE {table} SET faculty_id=? WHERE faculty_id=?", (new, old))
    db.execute("UPDATE section SET class_advisor=NULL")
    db.execute("DELETE FROM data_note")
    db.commit()
    db.execute("VACUUM")  # removes the old values from free pages in the file
    db.close()


def read_users_csv(users_csv):
    with open(users_csv, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def validate_users(rows, section_codes, faculty_ids):
    """Check every row against the timetable before anything is written.
    Returns (email, role, section, batch, faculty_id); raises ValueError at the first bad row."""
    out, seen = [], set()
    for row in rows:
        email, role, section, batch, name = (
            (row.get(k) or "").strip() for k in ("email", "role", "section", "batch", "faculty_name"))
        email = email.lower()
        if email in seen:
            raise ValueError(f"users.csv: {email} appears twice")
        seen.add(email)
        faculty = faculty_key(name) if name else None
        if not email or role not in ("student", "faculty", "coordinator"):
            raise ValueError(f"users.csv: bad email or role: {email} {role}")
        if role == "student" and section not in section_codes:
            raise ValueError(f"users.csv: unknown section for {email}: {section}")
        if role == "faculty" and faculty not in faculty_ids:
            raise ValueError(f"users.csv: unknown faculty name for {email}: {name}")
        out.append((email, role, section or None, batch or None, faculty))
    return out


def add_users(db_path, users_csv):
    """Add sign-in accounts from a CSV. Stops at the first row that does not match the data."""
    db = sqlite3.connect(db_path)
    try:
        with db:
            rows = validate_users(read_users_csv(users_csv),
                                  {r[0] for r in db.execute("SELECT code FROM section")},
                                  {r[0] for r in db.execute("SELECT id FROM faculty")})
            db.executemany("INSERT OR REPLACE INTO app_user VALUES (?,?,?,?,?)", rows)
    finally:
        db.close()


VERSION = {"semester": "Semester I 2026-27", "effective_from": "2026-09-07"}
# Made-up demo accounts, replaced by the real user mapping later. None = the PSC teacher of 1CSE01.
DEMO_USERS = [
    ("student.cse@example.edu", "student", "1CSE01", "B1", None),
    ("student.ece@example.edu", "student", "1ECE01", "B2", None),
    ("faculty.demo@example.edu", "faculty", None, None, None),
    ("coordinator.demo@example.edu", "coordinator", None, None, None),
]


def tables_from_workbook(xlsx, alias_csv=None):
    """Everything one published timetable version holds, as rows in schema.sql column order
    (without version_id). Shared by the SQLite and Firestore paths."""
    sections, subjects, slots, teaching, notes, names = parse(xlsx)
    alias = {}
    if alias_csv and Path(alias_csv).exists():
        with open(alias_csv, newline="") as f:
            for row in csv.DictReader(f):
                key, agreed = faculty_key(row["name_in_file"]), row["agreed_name"].strip()
                if agreed:
                    alias[key] = faculty_key(agreed)
                    names[faculty_key(agreed)] = agreed
    teaching = [(s, c, b, alias.get(k, k)) for s, c, b, k in teaching]
    used = {t[3] for t in teaching}
    return {"version": {**VERSION, "source": Path(xlsx).name},
            "sections": sections,
            "subjects": [(s, c, *v) for (s, c), v in subjects.items()],
            "faculty": sorted((k, names[k]) for k in used),
            "teaching": teaching, "slots": slots, "notes": notes}


def write_sqlite(db_path, tables, users=DEMO_USERS):
    """Write one version as the published timetable. Temp file then replace, so readers never
    see a half-written database."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = db_path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    db.executescript((HERE / "schema.sql").read_text())
    v = tables["version"]
    db.execute("INSERT INTO timetable_version VALUES (1,?,?,?,'published')",
               (v["semester"], v["effective_from"], v["source"]))
    db.executemany("INSERT INTO section VALUES (1,?,?,?,?)", tables["sections"])
    db.executemany("INSERT INTO subject VALUES (1,?,?,?,?)", tables["subjects"])
    db.executemany("INSERT INTO faculty VALUES (?,?)", tables["faculty"])
    db.executemany("INSERT INTO teaching VALUES (1,?,?,?,?)", tables["teaching"])
    db.executemany("INSERT INTO class_slot VALUES (1,?,?,?,?,?,?,?,?,?)", tables["slots"])
    db.executemany("INSERT INTO data_note VALUES (1,?)", [(n,) for n in tables["notes"]])
    teacher = db.execute("SELECT faculty_id FROM teaching WHERE section='1CSE01' AND subject='PSC'").fetchone()
    db.executemany("INSERT INTO app_user VALUES (?,?,?,?,?)", [
        (e, r, s, b, f or (teacher[0] if r == "faculty" and teacher else None)) for e, r, s, b, f in users])
    db.commit()
    db.close()
    tmp.replace(db_path)


def build(xlsx, db_path, alias_csv=None, users_csv=None, anonymise=False):
    tables = tables_from_workbook(xlsx, alias_csv)
    db_path = Path(db_path)
    tmp = db_path.with_suffix(".build")
    try:
        write_sqlite(tmp, tables)
        if anonymise:
            anonymize(tmp)
        if users_csv and Path(users_csv).exists():
            add_users(tmp, users_csv)
        tmp.replace(db_path)
    except BaseException:
        tmp.unlink(missing_ok=True)  # the half-built file holds real faculty names
        raise
    return {"sections": len(tables["sections"]), "class_slots": len(tables["slots"]),
            "faculty": len(tables["faculty"]), "teaching_rows": len(tables["teaching"]),
            "notes": len(tables["notes"])}


def load_firestore(client, xlsx, version_id, alias_csv=None, users_csv=None, publish=False):
    """Write the workbook as a draft version, optionally publish it, optionally load the roster.
    The roster is validated first, so a bad row stops the load before anything is written."""
    from . import firestore_store as store
    tables = tables_from_workbook(xlsx, alias_csv)
    users = validate_users(read_users_csv(users_csv), {s[0] for s in tables["sections"]},
                           {f[0] for f in tables["faculty"]}) if users_csv else []
    store.write_version(client, version_id, tables)
    if publish:
        store.publish(client, version_id)
    return {"version_id": version_id, "published": publish, "sections": len(tables["sections"]),
            "class_slots": len(tables["slots"]), "users": store.write_users(client, users)}


def main(argv=None, client=None):
    import argparse
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("xlsx")
    p.add_argument("--anonymize", action="store_true")
    p.add_argument("--firestore", action="store_true", help="write to Firestore instead of data/timetable.db")
    p.add_argument("--version-id", help="Firestore version id, e.g. sem1-2026-27-v1")
    p.add_argument("--publish", action="store_true", help="make this version the one the server reads")
    p.add_argument("--users", help="roster CSV: email,role,section,batch,faculty_name")
    a = p.parse_args(argv)
    if a.firestore and a.anonymize:
        p.error("--anonymize works only for the local SQLite database, not --firestore")
    data = HERE.parent / "data"
    if not a.firestore:
        return build(a.xlsx, data / "timetable.db", data / "faculty_alias.csv", a.users or data / "users.csv",
                     anonymise=a.anonymize)
    if not a.version_id:
        p.error("--firestore needs --version-id")
    if client is None:
        from google.cloud import firestore
        from .config import Settings
        client = firestore.Client(database=Settings.from_env().firestore_database)
    return load_firestore(client, a.xlsx, a.version_id, data / "faculty_alias.csv", a.users, a.publish)


if __name__ == "__main__":
    print(main())
