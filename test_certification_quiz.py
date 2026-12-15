"""Offline tests for the collector and the quiz engine. No network, no model.

Run with: .venv/bin/python test_certification_quiz.py
"""

import random
from datetime import date, datetime, timedelta, timezone

from certification_agent import collector, quiz, skills
from certification_agent.store import MemoryStore

TODAY = date(2026, 12, 11)
NOW = datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc)


def roster():
    store = MemoryStore()
    store.upsert_person({"email": "fac@c.edu", "name": "Dr F", "role": "faculty"})
    store.upsert_person({"email": "s1@c.edu", "name": "Asha Rao", "role": "student",
                         "profile_url": "https://www.skills.google/public_profiles/a"})
    store.upsert_person({"email": "s2@c.edu", "name": "Ravi K", "role": "student",
                         "profile_url": "https://www.skills.google/public_profiles/b"})
    store.upsert_person({"email": "s3@c.edu", "name": "No Link", "role": "student"})
    return store


# --- collector ---------------------------------------------------------------

def test_collector_snapshots_every_registered_profile_and_reports_failures():
    store = roster()

    def fake_fetch(url):
        if url.endswith("/b"):
            raise skills.PageChanged("layout moved")
        return {"name": "Asha Rao", "points": 50, "badges": []}

    report = collector.refresh_profiles(store, TODAY, fetch=fake_fetch, pause=0)
    assert report["ok"] == ["s1@c.edu"]
    assert report["failed"] == [("s2@c.edu", "layout moved")]
    assert report["skipped"] == ["s3@c.edu"]
    assert store.snapshots("s1@c.edu")[0]["points"] == 50
    # A failed read writes nothing: no snapshot is better than a wrong one.
    assert store.snapshots("s2@c.edu") == []


def test_collector_flags_a_name_mismatch_without_dropping_the_read():
    store = roster()
    report = collector.refresh_profiles(
        store, TODAY, fetch=lambda url: {"name": "Somebody Else", "points": 1, "badges": []},
        pause=0)
    assert ("s1@c.edu", "Somebody Else") in report["name_mismatch"]
    assert store.snapshots("s1@c.edu")


def test_names_match_loosely():
    assert collector.names_match("Asha Rao", "asha  rao")
    assert collector.names_match("Asha Rao", "Rao Asha")
    assert collector.names_match("Bhanu Prakash Damerla", "Bhanu prakash")
    assert not collector.names_match("Asha Rao", "Ravi Kumar")


# --- quiz ----------------------------------------------------------------------

def q(text, answer=0, status="approved", course="1268"):
    return {"course_id": course, "text": text, "options": ["A", "B", "C", "D"],
            "answer": answer, "explanation": f"why {text}", "source_type": "faculty",
            "source_ref": "", "status": status}


def bank(store):
    return store.add_questions([q("Q1", 0), q("Q2", 1), q("Q3", 2, status="draft"),
                                q("Q4", 3, status="retired")])


def test_validate_rejects_malformed_model_questions():
    good = {"text": "What is X?", "options": ["a", "b", "c"], "answer": 2, "explanation": "e"}
    assert quiz.validate_question(good)
    for bad in [{**good, "answer": 3}, {**good, "options": ["only"]},
                {**good, "text": " "}, {**good, "answer": "1"},
                {**good, "options": ["a", "a"]}]:
        try:
            quiz.validate_question(bad)
        except ValueError:
            continue
        raise AssertionError(f"accepted {bad}")


def test_practice_uses_drafts_but_never_retired_and_hides_answers():
    store = roster()
    bank(store)
    started = quiz.start(store, "s1@c.edu", "1268", "practice", NOW, size=10, rng=random.Random(1))
    texts = sorted(x["text"] for x in started["questions"])
    assert texts == ["Q1", "Q2", "Q3"]
    for shown in started["questions"]:
        assert set(shown) == {"id", "text", "options"}, shown


def test_graded_needs_an_open_window_and_uses_approved_only():
    store = roster()
    bank(store)
    try:
        quiz.start(store, "s1@c.edu", "1268", "graded", NOW)
    except quiz.QuizError as e:
        assert "not open" in str(e)
    else:
        raise AssertionError("graded quiz started without a window")
    quiz.open_window(store, "fac@c.edu", "1268", NOW, minutes=60, size=5)
    started = quiz.start(store, "s1@c.edu", "1268", "graded", NOW + timedelta(minutes=5))
    assert sorted(x["text"] for x in started["questions"]) == ["Q1", "Q2"]


def test_graded_window_closes():
    store = roster()
    bank(store)
    quiz.open_window(store, "fac@c.edu", "1268", NOW, minutes=30, size=5)
    try:
        quiz.start(store, "s1@c.edu", "1268", "graded", NOW + timedelta(minutes=31))
    except quiz.QuizError:
        return
    raise AssertionError("started after the window closed")


def test_grading_happens_on_the_server_and_counts_correct_answers():
    store = roster()
    bank(store)
    started = quiz.start(store, "s1@c.edu", "1268", "practice", NOW, size=10, rng=random.Random(1))
    key = {x["id"]: store.get_question(x["id"])["answer"] for x in started["questions"]}
    first, *rest = started["questions"]
    quiz.answer(store, "s1@c.edu", started["attempt_id"], first["id"], key[first["id"]])
    for shown in rest:
        quiz.answer(store, "s1@c.edu", started["attempt_id"], shown["id"], (key[shown["id"]] + 1) % 4)
    result = quiz.submit(store, "s1@c.edu", started["attempt_id"], NOW)
    assert result["score"] == 1 and result["total"] == 3
    assert any(r["correct"] for r in result["review"])
    assert all("explanation" in r for r in result["review"])


def test_unanswered_questions_score_zero():
    store = roster()
    bank(store)
    started = quiz.start(store, "s1@c.edu", "1268", "practice", NOW, size=10, rng=random.Random(1))
    result = quiz.submit(store, "s1@c.edu", started["attempt_id"], NOW)
    assert result["score"] == 0 and result["total"] == 3


def test_one_graded_attempt_per_course():
    store = roster()
    bank(store)
    quiz.open_window(store, "fac@c.edu", "1268", NOW, minutes=60, size=5)
    first = quiz.start(store, "s1@c.edu", "1268", "graded", NOW)
    quiz.submit(store, "s1@c.edu", first["attempt_id"], NOW)
    try:
        quiz.start(store, "s1@c.edu", "1268", "graded", NOW)
    except quiz.QuizError as e:
        assert "already" in str(e)
        return
    raise AssertionError("second graded attempt allowed")


def test_restarting_an_unfinished_graded_quiz_resumes_the_same_questions():
    # Otherwise a student could peek at the questions, abandon, and redraw.
    store = roster()
    store.add_questions([q(f"Q{i}") for i in range(10)])
    quiz.open_window(store, "fac@c.edu", "1268", NOW, minutes=60, size=3)
    first = quiz.start(store, "s1@c.edu", "1268", "graded", NOW, rng=random.Random(1))
    again = quiz.start(store, "s1@c.edu", "1268", "graded", NOW, rng=random.Random(2))
    assert again["attempt_id"] == first["attempt_id"]
    assert [x["id"] for x in again["questions"]] == [x["id"] for x in first["questions"]]


def test_cannot_answer_someone_elses_attempt_or_after_submit():
    store = roster()
    bank(store)
    started = quiz.start(store, "s1@c.edu", "1268", "practice", NOW, size=10, rng=random.Random(1))
    qid = started["questions"][0]["id"]
    for call in (lambda: quiz.answer(store, "s2@c.edu", started["attempt_id"], qid, 0),
                 lambda: quiz.answer(store, "s1@c.edu", started["attempt_id"], "not-in-quiz", 0),
                 lambda: quiz.answer(store, "s1@c.edu", started["attempt_id"], qid, 9)):
        try:
            call()
        except quiz.QuizError:
            continue
        raise AssertionError("bad answer accepted")
    quiz.submit(store, "s1@c.edu", started["attempt_id"], NOW)
    try:
        quiz.answer(store, "s1@c.edu", started["attempt_id"], qid, 0)
    except quiz.QuizError:
        return
    raise AssertionError("answer accepted after submit")


def test_empty_bank_says_so():
    store = roster()
    try:
        quiz.start(store, "s1@c.edu", "1268", "practice", NOW)
    except quiz.QuizError as e:
        assert "no questions" in str(e).lower()
        return
    raise AssertionError("started a quiz with no questions")


def test_marks_export_lists_graded_scores_only():
    store = roster()
    bank(store)
    quiz.open_window(store, "fac@c.edu", "1268", NOW, minutes=60, size=5)
    graded = quiz.start(store, "s1@c.edu", "1268", "graded", NOW)
    quiz.submit(store, "s1@c.edu", graded["attempt_id"], NOW)
    practice = quiz.start(store, "s2@c.edu", "1268", "practice", NOW)
    quiz.submit(store, "s2@c.edu", practice["attempt_id"], NOW)
    rows = quiz.marks_export(store, "1268")
    assert [(r["email"], r["total"]) for r in rows] == [("s1@c.edu", 2)]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {name}")
    print("\nall checks passed")
