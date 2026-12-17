"""Function tools for the certification agent.

Every tool resolves the caller from the roster and checks the role HERE, on the
server. The instruction also tells the model who may do what, but a prompt is
not access control: a student can always ask.

Each tool returns a dict with a `say` sentence for the model to open its reply
with. A tool that has something to draw puts it in `state["surface"]`; the
after-agent callback turns that into an A2UI card.

Errors come back as `{"error": <code>, "say": <plain sentence>}` rather than
exceptions, so the model reports them instead of inventing an answer.
"""

import re
from datetime import date, datetime, timezone

from google.adk.tools import ToolContext

from . import collector, identity, progress, quiz, skills
from . import store as store_module
from .collector import names_match


def get_store():
    return store_module.get_store()

# Indirections the tests replace.
fetch_profile = skills.fetch_profile
fetch_path = skills.fetch_path
fetch_course = skills.fetch_course


def today() -> date:
    return date.today()


def now() -> datetime:
    return datetime.now(timezone.utc)


SOURCE_TYPES = ("name", "link", "document", "faculty")
BEHIND_LIMIT = 25
# shortcut: reading profiles inside a chat turn only works at pilot scale (one
# page a second). At 8,000 students the scheduled collector is the only path.
REFRESH_LIMIT = 50
REFRESH_PAUSE = 0.5


def _error(code: str, say: str) -> dict:
    return {"error": code, "say": say}


def _caller(tool_context: ToolContext) -> dict | None:
    return identity.resolve(tool_context.user_id, get_store())


def _not_on_roster() -> dict:
    return _error("not_on_roster",
                  "I can't find you on the college roster, so I can't show any"
                  " progress or quizzes. Please ask your coordinator to add your"
                  " college email. I can still help with lab steps.")


def _faculty(tool_context: ToolContext) -> tuple[dict | None, dict | None]:
    """(person, None) for faculty; (None, error) for everyone else."""
    person = _caller(tool_context)
    if person is None:
        return None, _not_on_roster()
    if person.get("role") != "faculty":
        return None, _error("faculty_only", "That is only available to faculty.")
    return person, None


def _student_or_faculty(tool_context: ToolContext) -> tuple[dict | None, dict | None]:
    person = _caller(tool_context)
    return (person, None) if person else (None, _not_on_roster())


def _path(path_id: str) -> dict | None:
    return get_store().get_path(str(path_id).strip())


def _unknown_path(path_id: str) -> dict:
    known = ", ".join(f"{p['name']} ({p['id']})" for p in get_store().list_paths())
    return _error("unknown_certification",
                  f"I don't track a certification with id {path_id}."
                  f" Tracked: {known or 'none yet'}.")


def _surface(tool_context: ToolContext, kind: str, data: dict) -> None:
    tool_context.state["surface"] = {"kind": kind, "data": data}


def _plain(value):
    """Dates to ISO strings so state and tool results stay JSON-safe."""
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value.isoformat() if isinstance(value, date) else value


def _status_of(person: dict, path: dict) -> dict:
    snaps = get_store().snapshots(person["email"])
    return {**progress.student_status(path, snaps, today()),
            "email": person["email"], "name": person.get("name"),
            "section": person.get("section")}


# --- everyone ---------------------------------------------------------------------

def list_certifications(tool_context: ToolContext) -> dict:
    """List the certifications being tracked and the courses in each."""
    paths = get_store().list_paths()
    _surface(tool_context, "certifications", {"paths": paths})
    names = ", ".join(p["name"] for p in paths) or "none yet"
    return {"say": f"Tracked certifications: {names}.", "certifications": paths}


# --- student ----------------------------------------------------------------------

def register_profile(profile_url: str, tool_context: ToolContext) -> dict:
    """Save the student's Google Skills public profile link and read it once.

    Args:
        profile_url: The link to the student's public profile, like
            https://www.skills.google/public_profiles/<id>.
    """
    person, error = _student_or_faculty(tool_context)
    if error:
        return error
    try:
        url = skills.normalize_profile_url(profile_url)
    except ValueError:
        return _error("bad_link", "That isn't a Google Skills public profile link."
                      " It should look like https://www.skills.google/public_profiles/…")
    try:
        profile = fetch_profile(url)
    except Exception:  # noqa: BLE001 - say it plainly, store nothing
        return _error("unreadable", "I couldn't read that profile. Check that it is"
                      " set to public in Google Skills, then send it again.")
    store = get_store()
    store.set_profile_url(person["email"], url)
    store.add_snapshot(person["email"], {"points": profile["points"],
                                         "badges": profile["badges"],
                                         "profile_name": profile["name"],
                                         "taken_on": today()})
    mismatch = bool(person.get("name")) and not names_match(person["name"], profile["name"])
    say = f"Saved. I found {len(profile['badges'])} badges on that profile."
    if mismatch:
        say += (f" Note: the profile name is {profile['name']!r}, which doesn't match"
                f" the roster name {person['name']!r}. Your coordinator will see this.")
    return {"say": say, "name_mismatch": mismatch, "badges": len(profile["badges"])}


def show_my_progress(tool_context: ToolContext) -> dict:
    """Show the caller's progress on every tracked certification."""
    person, error = _student_or_faculty(tool_context)
    if error:
        return error
    if not person.get("profile_url"):
        return _error("no_profile", "I don't have your Google Skills public profile"
                      " link yet. Send it to me and I'll start tracking your badges.")
    if not get_store().snapshots(person["email"], limit=1):
        return _error("not_read_yet", "I have your profile link, but I haven't read it"
                      " yet. Progress appears after the next update.")
    certs =[_plain({**_status_of(person, p), "path_id": p["id"], "path_name": p["name"]})
             for p in get_store().list_paths()]
    _surface(tool_context, "my_progress", {"certifications": certs})
    parts = [f"{c['path_name']}: {c['done']} of {c['total']} courses" for c in certs]
    return {"say": "Your progress — " + "; ".join(parts) + ".", "certifications": certs}


def start_quiz(course_id: str, mode: str, tool_context: ToolContext) -> dict:
    """Start a quiz for one course.

    Args:
        course_id: The Skills course id, e.g. "1268".
        mode: "practice" (any time, counts for nothing) or "graded" (only while
            faculty has opened a supervised window; one attempt).
    """
    person, error = _student_or_faculty(tool_context)
    if error:
        return error
    try:
        started = quiz.start(get_store(), person["email"], course_id, mode, now())
    except quiz.QuizError as e:
        return _error("quiz", str(e))
    _surface(tool_context, "quiz", {"attempt_id": started["attempt_id"]})
    return {"say": f"Here is your {mode} quiz: {len(started['questions'])} questions.",
            **started}


def answer_quiz_question(attempt_id: str, question_id: str, choice: int,
                         tool_context: ToolContext) -> dict:
    """Record the student's choice for one question. Never says if it was right.

    Args:
        attempt_id: The quiz attempt id from start_quiz.
        question_id: The question's id.
        choice: The 0-based index of the option the student picked.
    """
    person, error = _student_or_faculty(tool_context)
    if error:
        return error
    try:
        quiz.answer(get_store(), person["email"], attempt_id, question_id, int(choice))
    except (quiz.QuizError, ValueError) as e:
        return _error("quiz", str(e))
    _surface(tool_context, "quiz", {"attempt_id": attempt_id})
    return {"say": "Answer saved."}


def submit_quiz(attempt_id: str, tool_context: ToolContext) -> dict:
    """Submit a quiz for grading and show the score with explanations."""
    person, error = _student_or_faculty(tool_context)
    if error:
        return error
    try:
        result = quiz.submit(get_store(), person["email"], attempt_id, now())
    except quiz.QuizError as e:
        return _error("quiz", str(e))
    _surface(tool_context, "quiz_result", result)
    return {"say": f"You scored {result['score']} out of {result['total']}.", **result}


# --- faculty ----------------------------------------------------------------------

def cohort_overview(path_id: str, tool_context: ToolContext, section: str = "") -> dict:
    """Count students by status on one certification.

    Args:
        path_id: The certification (learning path) id, e.g. "1951".
        section: Optional section to limit to; empty for everyone.
    """
    _, error = _faculty(tool_context)
    if error:
        return error
    path = _path(path_id)
    if not path:
        return _unknown_path(path_id)
    rows = [_status_of(p, path) for p in get_store().list_people("student", section or None)]
    counts = progress.cohort_counts(rows)
    stale = sum(r["stale"] for r in rows)
    data = {"path": path, "counts": counts, "students": len(rows), "stale": stale,
            "section": section or None}
    _surface(tool_context, "cohort", _plain(data))
    say = (f"{path['name']}: {counts['complete']} complete, {counts['in_progress']} in"
           f" progress, {counts['not_started']} not started, {counts['no_profile']} with"
           f" no data yet (link missing or not read yet), out of {len(rows)} students.")
    if stale:
        say += f" {stale} rows are more than 4 days old — the collector may have stopped."
    return {"say": say, "counts": counts, "students": len(rows), "stale": stale}


def behind_list(path_id: str, tool_context: ToolContext, section: str = "") -> dict:
    """List students not yet complete on a certification, neediest first.

    Args:
        path_id: The certification (learning path) id, e.g. "1951".
        section: Optional section to limit to; empty for everyone.
    """
    _, error = _faculty(tool_context)
    if error:
        return error
    path = _path(path_id)
    if not path:
        return _unknown_path(path_id)
    rows = [_status_of(p, path) for p in get_store().list_people("student", section or None)]
    late = progress.behind(rows)
    shown = [_plain({k: r[k] for k in ("email", "name", "section", "status", "done",
                                       "total", "activity", "stale")})
             for r in late[:BEHIND_LIMIT]]
    _surface(tool_context, "behind", {"path": path, "students": shown, "more": len(late) - len(shown)})
    if not late:
        return {"say": f"Everyone is complete on {path['name']}.", "students": []}
    say = f"{len(late)} students are not complete on {path['name']}."
    if len(late) > len(shown):
        say += f" Showing the first {len(shown)}."
    return {"say": say, "students": shown}


def student_detail(email: str, tool_context: ToolContext) -> dict:
    """One student's course-by-course progress on every tracked certification."""
    _, error = _faculty(tool_context)
    if error:
        return error
    person = get_store().get_person(email)
    if not person or person.get("role") != "student":
        return _error("unknown_student", f"There is no student {email} on the roster.")
    certs = [_plain({**_status_of(person, p), "path_id": p["id"], "path_name": p["name"]})
             for p in get_store().list_paths()]
    _surface(tool_context, "my_progress", {"certifications": certs, "email": person["email"]})
    return {"say": f"Progress for {person['email']}.", "certifications": certs}


def refresh_progress(tool_context: ToolContext) -> dict:
    """Read every registered student's public profile now (pilot scale only)."""
    _, error = _faculty(tool_context)
    if error:
        return error
    store = get_store()
    registered = [p for p in store.list_people("student") if p.get("profile_url")]
    if len(registered) > REFRESH_LIMIT:
        return _error("too_many", f"{len(registered)} profiles is too many to read during a"
                      " chat; the scheduled collector updates them.")
    report = collector.refresh_profiles(store, today(), fetch=fetch_profile, pause=REFRESH_PAUSE)
    say = f"Read {len(report['ok'])} profiles."
    if report["failed"]:
        say += f" {len(report['failed'])} could not be read: " + ", ".join(e for e, _ in report["failed"]) + "."
    if report["name_mismatch"]:
        say += " Name doesn't match the roster for: " + ", ".join(e for e, _ in report["name_mismatch"]) + "."
    return {"say": say, "read": len(report["ok"]), "failed": len(report["failed"]),
            "name_mismatch": report["name_mismatch"]}


def add_certification(path_url: str, tool_context: ToolContext) -> dict:
    """Start tracking a Google Skills learning path from its link.

    Args:
        path_url: e.g. https://www.skills.google/paths/1951
    """
    _, error = _faculty(tool_context)
    if error:
        return error
    match = re.match(r"^https?://(www\.skills\.google|partner\.skills\.google)/paths/(\d+)/?$",
                     path_url.strip())
    if not match:
        return _error("bad_link", "That isn't a Google Skills learning path link.")
    try:
        path = fetch_path(match.group(2), match.group(1))
    except Exception:  # noqa: BLE001
        return _error("unreadable", "I couldn't read the course list from that path page.")
    path["host"] = match.group(1)
    get_store().save_path(path)
    return {"say": f"Now tracking {path['name']} ({len(path['courses'])} courses).", "path": path}


def course_outline(course_id: str, tool_context: ToolContext) -> dict:
    """Read a course's public description and learning objectives, to write questions from.

    Args:
        course_id: The Skills course id, e.g. "1268".
    """
    _, error = _faculty(tool_context)
    if error:
        return error
    try:
        return {"say": "Course outline read.", **fetch_course(course_id)}
    except Exception:  # noqa: BLE001
        return _error("unreadable", f"I couldn't read course {course_id}'s page.")


def save_draft_questions(course_id: str, questions: list[dict], source_type: str,
                         source_ref: str, tool_context: ToolContext) -> dict:
    """Save multiple-choice questions as drafts for faculty review.

    Args:
        course_id: The Skills course id the questions are about.
        questions: Each {"text", "options": [..], "answer": <0-based index>, "explanation"}.
        source_type: "name" (written from the course name), "link" (from course_outline),
            "document" (from material faculty provided) or "faculty" (written by faculty).
        source_ref: The link or document the questions came from; empty for "name".
    """
    person, error = _faculty(tool_context)
    if error:
        return error
    if source_type not in SOURCE_TYPES:
        return _error("bad_source", f"source_type must be one of {', '.join(SOURCE_TYPES)}.")
    if source_type == "link":
        # The model guesses course urls wrong; course_outline reads this exact page.
        source_ref = f"https://www.skills.google/course_templates/{course_id}"
    good, rejected = [], []
    for index, question in enumerate(questions or []):
        try:
            quiz.validate_question(question)
        except ValueError as e:
            rejected.append({"index": index, "reason": str(e)})
            continue
        good.append({"course_id": str(course_id), "text": question["text"].strip(),
                     "options": [o.strip() for o in question["options"]],
                     "answer": question["answer"],
                     "explanation": str(question.get("explanation", "")).strip(),
                     "source_type": source_type, "source_ref": source_ref,
                     "status": "draft", "created_by": person["email"]})
    ids = get_store().add_questions(good) if good else []
    return {"say": f"Saved {len(ids)} draft questions; {len(rejected)} rejected."
                   " Drafts are used for practice only until you approve them.",
            "saved": len(ids), "ids": ids, "rejected": rejected}


def list_questions(course_id: str, tool_context: ToolContext, status: str = "draft") -> dict:
    """List a course's questions with their answers (faculty only).

    Args:
        course_id: The Skills course id.
        status: "draft", "approved" or "retired".
    """
    _, error = _faculty(tool_context)
    if error:
        return error
    found = get_store().list_questions(course_id, (status,))
    return {"say": f"{len(found)} {status} questions for course {course_id}.", "questions": found}


def approve_questions(question_ids: list[str], tool_context: ToolContext) -> dict:
    """Approve questions so they can appear in graded quizzes."""
    person, error = _faculty(tool_context)
    if error:
        return error
    get_store().set_question_status(question_ids, "approved", person["email"])
    return {"say": f"Approved {len(question_ids)} questions."}


def retire_questions(question_ids: list[str], tool_context: ToolContext) -> dict:
    """Retire questions so they are never used again."""
    person, error = _faculty(tool_context)
    if error:
        return error
    get_store().set_question_status(question_ids, "retired", person["email"])
    return {"say": f"Retired {len(question_ids)} questions."}


def open_graded_quiz(course_id: str, minutes: int, tool_context: ToolContext,
                     size: int = quiz.DEFAULT_SIZE) -> dict:
    """Open a supervised graded-quiz window for a course.

    Args:
        course_id: The Skills course id.
        minutes: How long the window stays open.
        size: Questions per student (drawn from approved questions).
    """
    person, error = _faculty(tool_context)
    if error:
        return error
    if not get_store().list_questions(course_id, quiz.GRADED_STATUSES):
        return _error("quiz", "There are no approved questions for that course yet.")
    try:
        window = quiz.open_window(get_store(), person["email"], course_id, now(), int(minutes), int(size))
    except quiz.QuizError as e:
        return _error("quiz", str(e))
    return {"say": f"The graded quiz for course {course_id} is open for {minutes} minutes.",
            **window}


def export_marks(course_id: str, tool_context: ToolContext) -> dict:
    """Graded-quiz scores for a course, as CSV for review before entering marks."""
    _, error = _faculty(tool_context)
    if error:
        return error
    rows = quiz.marks_export(get_store(), course_id)
    csv = "email,score,total,submitted_at\n" + "\n".join(
        f"{r['email']},{r['score']},{r['total']},{r['submitted_at']}" for r in rows)
    return {"say": f"{len(rows)} graded attempts. Please review before entering marks;"
                   " I don't write marks anywhere.", "rows": rows, "csv": csv}


STUDENT_TOOLS = [register_profile, show_my_progress, start_quiz,
                 answer_quiz_question, submit_quiz]
FACULTY_TOOLS = [cohort_overview, behind_list, student_detail, refresh_progress, add_certification,
                 course_outline, save_draft_questions, list_questions,
                 approve_questions, retire_questions, open_graded_quiz, export_marks]
ALL_TOOLS = [list_certifications] + STUDENT_TOOLS + FACULTY_TOOLS
