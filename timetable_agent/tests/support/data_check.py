"""Helpers for the data-check tests: a clean data set and a finder for one check's problems."""
from timetable_builder.engine.data.data_check import check


def teacher(fid, name, department="Mathematics", **more):
    return {"faculty_id": fid, "name": name, "department": department, "designation": "Professor",
            "theory_subjects": ["MAT101"], "lab_subjects": ["MAT101"], "theory_hours": 9, "lab_hours": 6, **more}


def subject(code="MAT101", kind="theory", **more):
    return {"programme": "CSE", "semester": 1, "subject_code": code, "short_name": code, "name": code, "type": kind,
            "periods_per_week": 3, "block_periods": 1, **more}


def good():
    return {
        "faculty": [teacher("T001", "Dr. A. Example"), teacher("T002", "Ms. B. Sample", "Physics", theory_subjects=["PHY101"], lab_subjects=[])],
        "subjects": [subject(), subject(kind="lab"), subject("PHY101")],
        "sections": [{"section": "1CSE01", "programme": "CSE", "year": 1, "semester": 1, "students": 60, "lab_batches": 2}],
        "rooms": [{"room": "A101", "type": "class", "department": "CSE", "seats": 60},
                  {"room": "LAB1", "type": "lab", "department": "CSE", "seats": 30}],
        "labs": [{"lab_name": "Maths lab", "short_name": "MAT101", "programme": "CSE", "rooms": ["LAB1"], "batch_limit": 30}],
    }


def found(data, name):
    return [d for d in check(data) if d["check"] == name]
