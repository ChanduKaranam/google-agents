"""Timetable versions and the user roster in Firestore. The loader (and later the builder agent)
writes here; the server reads only the single published version.

    timetable_versions/{id}                  semester, effective_from, source, status, faculty, notes
    timetable_versions/{id}/sections/{code}  programme, cycle, class_advisor, subjects, teaching, slots
    timetable_users/{email}                  role, section, batch, faculty_id
"""
from google.cloud.firestore_v1.base_query import FieldFilter

VERSIONS, SECTIONS, USERS = "timetable_versions", "sections", "timetable_users"
SLOT = ("day", "day_order", "start_time", "end_time", "subject", "room", "room_b1", "room_b2")
BATCH_LIMIT = 500  # Firestore's maximum writes per batch


def write_version(client, version_id, tables):
    """Write a draft. Section documents first, the version document last."""
    version = client.collection(VERSIONS).document(version_id)
    by_section = {code: {"programme": p, "cycle": c, "class_advisor": a,
                         "subjects": [], "teaching": [], "slots": []}
                  for code, p, c, a in tables["sections"]}
    for sec, code, name, course in tables["subjects"]:
        by_section[sec]["subjects"].append({"code": code, "name": name, "course_code": course})
    for sec, subject, batch, faculty_id in tables["teaching"]:
        by_section[sec]["teaching"].append({"subject": subject, "batch": batch, "faculty_id": faculty_id})
    for sec, *slot in tables["slots"]:
        by_section[sec]["slots"].append(dict(zip(SLOT, slot)))
    codes = sorted(by_section)
    for i in range(0, len(codes), BATCH_LIMIT):
        batch = client.batch()
        for code in codes[i:i + BATCH_LIMIT]:
            batch.set(version.collection(SECTIONS).document(code), by_section[code])
        batch.commit()
    version.set({**tables["version"], "status": "draft",
                 "faculty": dict(tables["faculty"]), "notes": list(tables["notes"])})


def published_id(client):
    found = list(client.collection(VERSIONS).where(filter=FieldFilter("status", "==", "published"))
                 .limit(2).stream())
    if len(found) > 1:
        raise LookupError("More than one published timetable version.")
    return found[0].id if found else None


def publish(client, version_id):
    """Make one draft the published version, archiving the old one, in a single atomic batch."""
    old = published_id(client)
    batch = client.batch()
    if old and old != version_id:
        batch.update(client.collection(VERSIONS).document(old), {"status": "archived"})
    batch.update(client.collection(VERSIONS).document(version_id), {"status": "published"})
    batch.commit()


def read_tables(client, version_id):
    """The inverse of write_version: rows in schema.sql column order."""
    version = client.collection(VERSIONS).document(version_id)
    v = version.get().to_dict()
    tables = {"version": {k: v[k] for k in ("semester", "effective_from", "source")},
              "sections": [], "subjects": [], "faculty": sorted(v["faculty"].items()),
              "teaching": [], "slots": [], "notes": list(v["notes"])}
    for doc in version.collection(SECTIONS).stream():
        s, code = doc.to_dict(), doc.id
        tables["sections"].append((code, s["programme"], s["cycle"], s["class_advisor"]))
        tables["subjects"] += [(code, x["code"], x["name"], x["course_code"]) for x in s["subjects"]]
        tables["teaching"] += [(code, x["subject"], x["batch"], x["faculty_id"]) for x in s["teaching"]]
        tables["slots"] += [(code, *(x[k] for k in SLOT)) for x in s["slots"]]
    return tables


def write_users(client, rows):
    """rows: validated (email, role, section, batch, faculty_id). Returns how many were written."""
    for i in range(0, len(rows), BATCH_LIMIT):
        batch = client.batch()
        for email, role, section, batch_, faculty_id in rows[i:i + BATCH_LIMIT]:
            batch.set(client.collection(USERS).document(email.lower()),
                      {"role": role, "section": section, "batch": batch_, "faculty_id": faculty_id})
        batch.commit()
    return len(rows)
