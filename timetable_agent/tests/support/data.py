"""Sample timetable data used across the tests: a full data set, a week grid, a built timetable, and a fake AI."""
from timetable_builder.engine.scheduling.room_model import home_rooms
from timetable_builder.engine.scheduling.subject_placer import place_subjects
from timetable_builder.engine.scheduling.teacher_placer import assign_teachers


def teacher(fid, name, theory, lab=None, **more):
    row = {"faculty_id": fid, "name": name, "department": "CSE", "designation": "Professor", "theory_subjects": theory, "lab_subjects": lab or [],
           "theory_hours": 12, "lab_hours": 4 if lab else 0, "max_hours_per_day": 4}
    return {**row, **more}


def subject(code, short, kind="theory", ppw=4, block=1):
    return {"programme": "CSE", "semester": 1, "subject_code": code, "short_name": short, "name": short, "type": kind, "periods_per_week": ppw, "block_periods": block}


def full_data(sections=2):
    return {
        "faculty": [teacher("T001", "Dr. A. One", ["PH1"]), teacher("T002", "Dr. B. Two", ["PH1"]), teacher("T003", "Dr. C. Three", ["MA1"]),
                    teacher("T004", "Dr. D. Four", ["MA1"]), teacher("T005", "Dr. E. Five", ["EN1"]),
                    teacher("T006", "Dr. F. Six", ["PH1"], ["PL1"], theory_hours=0), teacher("T007", "Dr. G. Seven", ["PH1"], ["PL1"], theory_hours=0)],
        "subjects": [subject("PH1", "PHY"), subject("MA1", "MAT"), subject("EN1", "ENG", ppw=2, block=2), subject("LB1", "LIB", "activity", ppw=1),
                     subject("PL1", "PHYL", "lab", ppw=2, block=2)],
        "sections": [{"section": f"1CSE0{n}", "programme": "CSE", "year": 1, "semester": 1, "students": 60, "lab_batches": 2} for n in range(1, sections + 1)],
        "rooms": [{"room": f"A10{n}", "type": "class", "department": "CSE", "seats": 60} for n in range(1, sections + 1)]
                 + [{"room": "L1", "type": "lab", "department": "CSE", "seats": 30}, {"room": "L2", "type": "lab", "department": "CSE", "seats": 30}],
        "labs": [{"lab_name": "Physics lab", "short_name": "PHYL", "programme": "CSE", "rooms": ["L1", "L2"], "batch_limit": 30}],
        "time_grid": [{"year": 1, "working_days": "Mon-Fri", "period": r["period"], "start": r["start"], "end": r["end"]} for r in GRID],
    }


class NoAI:
    def __call__(self, prompt):
        raise AssertionError("the AI should not be asked")


GRID = [{"year": 1, "working_days": "Mon-Fri", "period": f"P{n}", "start": s, "end": e} for n, (s, e) in enumerate([
    ("08:30", "09:30"), ("09:30", "10:30"), ("10:45", "11:45"), ("11:45", "12:45"), ("13:45", "14:45"), ("14:45", "15:45")], start=1)]


SCOPE = {"year": 1, "semester": 1, "branches": ["CSE"], "cycle": ""}


def built(sections=2):
    """A finished week the way steps 4-6 make it: subjects placed, teachers given, theory in the section's own room."""
    d = full_data(sections)
    week = assign_teachers(d, SCOPE, d["sections"], place_subjects(d, SCOPE, d["sections"])["timetable"])["timetable"]
    homes, _ = home_rooms(d, list(week))
    return d, {s: {**w, "classes": [{**c, "rooms": [] if c["type"] == "lab" else [{"roomId": homes[s]}]} for c in w["classes"]]}
               for s, w in week.items()}
