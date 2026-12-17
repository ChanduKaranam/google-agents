"""Question bank, quiz attempts and grading.

The answer key never leaves this module before an attempt is submitted: the
agent shows questions and passes the student's choice here, and grading
happens here. A model holding the key could be talked into revealing it.

Rules (decided 2026-12-11):
- practice: any draft or approved question, unlimited attempts, counts for nothing
- graded:   approved questions only, one attempt per student per course, and only
            inside a window a faculty member opens (taken under supervision)
"""

import random
from datetime import datetime, timedelta

PRACTICE_STATUSES = ("draft", "approved")
GRADED_STATUSES = ("approved",)
DEFAULT_SIZE = 5


class QuizError(Exception):
    """A quiz action that is not allowed; the message is safe to show the user."""


def validate_question(question: dict) -> bool:
    """Check a question before it enters the bank. Model output is untrusted."""
    text = question.get("text")
    options = question.get("options")
    answer = question.get("answer")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("question text is empty")
    if (not isinstance(options, list) or len(options) < 2
            or not all(isinstance(o, str) and o.strip() for o in options)):
        raise ValueError("a question needs at least two non-empty options")
    if len({o.strip().casefold() for o in options}) != len(options):
        raise ValueError("options must be different")
    if type(answer) is not int or not 0 <= answer < len(options):
        raise ValueError("answer must be the index of one of the options")
    return True


def open_window(store, faculty_email: str, course_id: str, now: datetime,
                minutes: int, size: int = DEFAULT_SIZE) -> dict:
    if not 1 <= minutes <= 24 * 60:
        raise QuizError("A graded window must be between 1 minute and 24 hours.")
    window = {"opens": now.isoformat(),
              "closes": (now + timedelta(minutes=minutes)).isoformat(),
              "size": size, "opened_by": faculty_email.lower()}
    store.save_window(course_id, window)
    return window


def _window_open(store, course_id: str, now: datetime) -> dict | None:
    window = store.get_window(course_id)
    if not window:
        return None
    opens = datetime.fromisoformat(window["opens"])
    closes = datetime.fromisoformat(window["closes"])
    return window if opens <= now < closes else None


def start(store, email: str, course_id: str, mode: str, now: datetime,
          size: int = DEFAULT_SIZE, rng: random.Random | None = None) -> dict:
    if mode == "graded":
        window = _window_open(store, course_id, now)
        if not window:
            raise QuizError("The graded quiz for this course is not open right now."
                            " Your faculty opens it during a supervised session.")
        previous = store.list_attempts(email, course_id, "graded")
        if any(a.get("submitted_at") for a in previous):
            raise QuizError("You have already taken the graded quiz for this course.")
        if previous:
            # Resume, never redraw: a fresh draw would let a student peek and restart.
            return _shown(previous[0], store)
        statuses, size = GRADED_STATUSES, window["size"]
    elif mode == "practice":
        statuses = PRACTICE_STATUSES
    else:
        raise QuizError("Quiz mode must be practice or graded.")

    pool = store.list_questions(course_id, statuses)
    if not pool:
        raise QuizError("There are no questions for this course yet.")
    chosen = (rng or random.Random()).sample(pool, min(size, len(pool)))
    attempt = {
        "email": email.lower(), "course_id": str(course_id), "mode": mode,
        "question_ids": [q["id"] for q in chosen], "answers": {},
        "score": None, "started_at": now.isoformat(), "submitted_at": None,
    }
    attempt["id"] = store.create_attempt(attempt)
    return _shown(attempt, store)


def _shown(attempt: dict, store) -> dict:
    """The attempt as the student may see it: questions and options, no key."""
    questions = [store.get_question(qid) for qid in attempt["question_ids"]]
    return {"attempt_id": attempt["id"], "mode": attempt["mode"],
            "course_id": attempt["course_id"],
            "questions": [{"id": q["id"], "text": q["text"], "options": q["options"]}
                          for q in questions]}


def _own_open_attempt(store, email: str, attempt_id: str) -> dict:
    attempt = store.get_attempt(attempt_id)
    if not attempt or attempt["email"] != email.lower():
        raise QuizError("That quiz was not found.")
    if attempt.get("submitted_at"):
        raise QuizError("That quiz has already been submitted.")
    return attempt


def answer(store, email: str, attempt_id: str, question_id: str, choice: int) -> None:
    attempt = _own_open_attempt(store, email, attempt_id)
    if question_id not in attempt["question_ids"]:
        raise QuizError("That question is not part of this quiz.")
    options = store.get_question(question_id)["options"]
    if type(choice) is not int or not 0 <= choice < len(options):
        raise QuizError("Pick one of the listed options.")
    answers = {**attempt["answers"], question_id: choice}
    store.update_attempt(attempt_id, {"answers": answers})


def submit(store, email: str, attempt_id: str, now: datetime) -> dict:
    attempt = _own_open_attempt(store, email, attempt_id)
    review = []
    for qid in attempt["question_ids"]:
        question = store.get_question(qid)
        chosen = attempt["answers"].get(qid)
        review.append({"id": qid, "text": question["text"],
                       "chosen": chosen, "answer": question["answer"],
                       "options": question["options"],
                       "correct": chosen == question["answer"],
                       "explanation": question.get("explanation", "")})
    score = sum(r["correct"] for r in review)
    store.update_attempt(attempt_id, {"score": score, "total": len(review),
                                      "submitted_at": now.isoformat()})
    return {"attempt_id": attempt_id, "mode": attempt["mode"], "score": score,
            "total": len(review), "review": review}


def marks_export(store, course_id: str) -> list[dict]:
    """Submitted graded scores for a coordinator to review before faculty enter them.

    The agent never writes marks into the college system itself.
    """
    rows = [{"email": a["email"], "score": a["score"], "total": a.get("total"),
             "submitted_at": a["submitted_at"]}
            for a in store.list_course_attempts(course_id, "graded")
            if a.get("submitted_at")]
    return sorted(rows, key=lambda r: r["email"])
