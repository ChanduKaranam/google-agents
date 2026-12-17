"""Contract tests for the certification store, run against the in-memory backend.

The Firestore backend implements the same methods; it is checked live after
deploy, not here (no emulator offline).

Run with: .venv/bin/python test_certification_store.py
"""

from datetime import date

from certification_agent.store import MemoryStore


def fresh():
    store = MemoryStore()
    store.upsert_person({"email": "Fac@College.edu", "name": "Dr Faculty",
                         "role": "faculty", "section": None})
    store.upsert_person({"email": "s1@college.edu", "name": "Asha Rao",
                         "role": "student", "section": "CSE-A"})
    store.upsert_person({"email": "s2@college.edu", "name": "Ravi K",
                         "role": "student", "section": "CSE-B"})
    return store


def test_people_are_found_by_email_case_insensitively():
    store = fresh()
    assert store.get_person("fac@college.edu")["role"] == "faculty"
    assert store.get_person("FAC@college.edu")["email"] == "fac@college.edu"
    assert store.get_person("nobody@college.edu") is None


def test_list_students_filters_by_section():
    store = fresh()
    assert [p["email"] for p in store.list_people("student")] == ["s1@college.edu", "s2@college.edu"]
    assert [p["email"] for p in store.list_people("student", section="CSE-B")] == ["s2@college.edu"]


def test_profile_url_is_saved_on_the_person():
    store = fresh()
    store.set_profile_url("s1@college.edu", "https://www.skills.google/public_profiles/x")
    assert store.get_person("s1@college.edu")["profile_url"].endswith("/x")


def test_snapshots_come_back_newest_first():
    store = fresh()
    store.add_snapshot("s1@college.edu", {"points": 1, "badges": [], "taken_on": date(2026, 12, 1)})
    store.add_snapshot("s1@college.edu", {"points": 5, "badges": [], "taken_on": date(2026, 12, 8)})
    snaps = store.snapshots("s1@college.edu")
    assert [s["points"] for s in snaps] == [5, 1]
    assert snaps[0]["taken_on"] == date(2026, 12, 8)


def test_paths_round_trip():
    store = fresh()
    store.save_path({"id": "1951", "name": "GenAI Leader", "courses": [{"id": "1268", "name": "A"}]})
    assert store.get_path("1951")["courses"][0]["id"] == "1268"
    assert [p["id"] for p in store.list_paths()] == ["1951"]
    assert store.get_path("999") is None


def test_questions_filter_by_course_and_status():
    store = fresh()
    ids = store.add_questions([
        {"course_id": "1268", "text": "Q1", "options": ["a", "b"], "answer": 0,
         "explanation": "", "source_type": "name", "source_ref": "", "status": "draft"},
        {"course_id": "1268", "text": "Q2", "options": ["a", "b"], "answer": 1,
         "explanation": "", "source_type": "faculty", "source_ref": "", "status": "approved"},
    ])
    assert len(ids) == 2 and ids[0] != ids[1]
    assert [q["text"] for q in store.list_questions("1268", ("approved",))] == ["Q2"]
    store.set_question_status([ids[0]], "approved", "fac@college.edu")
    approved = store.list_questions("1268", ("approved",))
    assert len(approved) == 2
    assert store.get_question(ids[0])["approved_by"] == "fac@college.edu"


def test_attempts_round_trip_and_filter():
    store = fresh()
    attempt_id = store.create_attempt({"email": "s1@college.edu", "course_id": "1268",
                                       "mode": "graded", "question_ids": ["q1"],
                                       "answers": {}, "score": None})
    store.update_attempt(attempt_id, {"score": 1})
    assert store.get_attempt(attempt_id)["score"] == 1
    assert len(store.list_attempts("s1@college.edu", "1268", "graded")) == 1
    assert store.list_attempts("s1@college.edu", "1268", "practice") == []


def test_course_attempts_and_quiz_windows():
    store = fresh()
    store.create_attempt({"email": "s1@college.edu", "course_id": "1268", "mode": "graded",
                          "question_ids": [], "answers": {}, "score": 2})
    store.create_attempt({"email": "s2@college.edu", "course_id": "1268", "mode": "practice",
                          "question_ids": [], "answers": {}, "score": 1})
    assert [a["email"] for a in store.list_course_attempts("1268", "graded")] == ["s1@college.edu"]
    assert store.get_window("1268") is None
    store.save_window("1268", {"opens": "2026-12-11T10:00:00+00:00", "size": 5})
    assert store.get_window("1268")["size"] == 5


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {name}")
    print("\nall checks passed")
