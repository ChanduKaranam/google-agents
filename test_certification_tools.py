"""Offline tests for the agent's tools: role checks, data flow, no answer-key leaks.

Run with: .venv/bin/python test_certification_tools.py
"""

import json
from datetime import date, datetime, timezone

from certification_agent import identity, tools
from certification_agent import store as store_module
from certification_agent.store import MemoryStore

PATH = {"id": "1951", "name": "Generative AI Leader Certification", "host": "www.skills.google",
        "courses": [{"id": "1268", "name": "Gen AI: Beyond the Chatbot"},
                    {"id": "1265", "name": "Gen AI: Unlock Foundational Concepts"}]}
PROFILE_URL = "https://www.skills.google/public_profiles/cb9d9919-cc9b-4ff9-94d9-f5c8d0c5c1a2"


class Ctx:
    def __init__(self, user_id):
        self.user_id = user_id
        self.state = {}


def setup():
    store = MemoryStore()
    store.save_path(PATH)
    store.upsert_person({"email": "fac@c.edu", "name": "Dr F", "role": "faculty"})
    store.upsert_person({"email": "s1@c.edu", "name": "Asha Rao", "role": "student", "section": "A"})
    store.upsert_person({"email": "s2@c.edu", "name": "Ravi K", "role": "student", "section": "A"})
    store_module._store = store  # the one place every module reads the store from
    tools.today = lambda: date(2026, 12, 11)
    tools.now = lambda: datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc)
    tools.fetch_profile = lambda url: {"name": "Asha Rao", "points": 300,
                                       "badges": [{"title": "Gen AI: Beyond the Chatbot",
                                                   "earned_raw": "Sep 22, 2026 EDT"}]}
    return store


# --- identity -------------------------------------------------------------------

def test_identity_uses_an_email_user_id():
    store = setup()
    assert identity.resolve("S1@c.edu", store, env={})["role"] == "student"


def test_identity_unknown_without_email_or_dev_override():
    store = setup()
    assert identity.resolve("A2A_USER_ctx123", store, env={}) is None
    assert identity.resolve("stranger@x.com", store, env={}) is None


def test_dev_override_only_applies_when_no_real_email_arrives():
    store = setup()
    env = {identity.DEV_ACT_AS_ENV: "fac@c.edu"}
    assert identity.resolve("A2A_USER_ctx123", store, env=env)["email"] == "fac@c.edu"
    # A real signed-in email always wins over the dev override.
    assert identity.resolve("s1@c.edu", store, env=env)["email"] == "s1@c.edu"


# --- roles ----------------------------------------------------------------------

def test_students_cannot_use_faculty_tools():
    setup()
    ctx = Ctx("s1@c.edu")
    for call in (lambda: tools.cohort_overview("1951", tool_context=ctx),
                 lambda: tools.behind_list("1951", tool_context=ctx),
                 lambda: tools.student_detail("s2@c.edu", tool_context=ctx),
                 lambda: tools.open_graded_quiz("1268", 30, tool_context=ctx),
                 lambda: tools.export_marks("1268", tool_context=ctx),
                 lambda: tools.list_questions("1268", tool_context=ctx)):
        result = call()
        assert result.get("error") == "faculty_only", result


def test_unknown_users_get_no_data():
    setup()
    result = tools.show_my_progress(tool_context=Ctx("A2A_USER_x"))
    assert result.get("error") == "not_on_roster"


# --- student --------------------------------------------------------------------

def test_register_profile_validates_saves_and_snapshots():
    store = setup()
    ctx = Ctx("s1@c.edu")
    bad = tools.register_profile("https://evil.example/x", tool_context=ctx)
    assert bad.get("error") == "bad_link"
    ok = tools.register_profile(PROFILE_URL, tool_context=ctx)
    assert "error" not in ok, ok
    assert store.get_person("s1@c.edu")["profile_url"] == PROFILE_URL
    assert store.snapshots("s1@c.edu")[0]["points"] == 300


def test_register_profile_warns_on_name_mismatch():
    setup()
    tools.fetch_profile = lambda url: {"name": "Someone Else", "points": 1, "badges": []}
    result = tools.register_profile(PROFILE_URL, tool_context=Ctx("s1@c.edu"))
    assert result.get("name_mismatch") is True
    assert "Someone Else" in result["say"]


def test_my_progress_reports_courses_and_sets_a_surface():
    setup()
    ctx = Ctx("s1@c.edu")
    tools.register_profile(PROFILE_URL, tool_context=ctx)
    result = tools.show_my_progress(tool_context=ctx)
    cert = result["certifications"][0]
    assert cert["status"] == "in_progress" and cert["done"] == 1 and cert["total"] == 2
    assert ctx.state["surface"]["kind"] == "my_progress"


def test_quiz_tools_never_expose_the_answer_key_before_submit():
    store = setup()
    store.add_questions([{"course_id": "1268", "text": "Q1", "options": ["a", "b"], "answer": 1,
                          "explanation": "e", "source_type": "faculty", "source_ref": "",
                          "status": "approved"}])
    ctx = Ctx("s1@c.edu")
    started = tools.start_quiz("1268", "practice", tool_context=ctx)
    dumped = json.dumps(started) + json.dumps(ctx.state, default=str)
    assert '"answer"' not in dumped and "explanation" not in dumped, dumped
    qid = started["questions"][0]["id"]
    tools.answer_quiz_question(started["attempt_id"], qid, 1, tool_context=ctx)
    result = tools.submit_quiz(started["attempt_id"], tool_context=ctx)
    assert result["score"] == 1 and result["total"] == 1


def test_quiz_errors_come_back_as_messages_not_exceptions():
    setup()
    result = tools.start_quiz("1268", "practice", tool_context=Ctx("s1@c.edu"))
    assert result.get("error") == "quiz" and "no questions" in result["say"].lower()


# --- faculty --------------------------------------------------------------------

def test_cohort_overview_and_behind_list():
    setup()
    tools.register_profile(PROFILE_URL, tool_context=Ctx("s1@c.edu"))
    fac = Ctx("fac@c.edu")
    overview = tools.cohort_overview("1951", tool_context=fac)
    assert overview["counts"] == {"complete": 0, "in_progress": 1, "not_started": 0, "no_profile": 1}
    behind = tools.behind_list("1951", tool_context=fac)
    assert [r["email"] for r in behind["students"]] == ["s2@c.edu", "s1@c.edu"]
    assert fac.state["surface"]["kind"] == "behind"


def test_overview_says_no_data_yet_not_no_link():
    # A student with a link that was never read is not "missing a link".
    store = setup()
    store.set_profile_url("s2@c.edu", PROFILE_URL)
    say = tools.cohort_overview("1951", tool_context=Ctx("fac@c.edu"))["say"]
    assert "no data yet" in say and "no profile link" not in say


def test_my_progress_with_a_link_but_no_read_does_not_ask_for_the_link_again():
    store = setup()
    store.set_profile_url("s1@c.edu", PROFILE_URL)
    result = tools.show_my_progress(tool_context=Ctx("s1@c.edu"))
    assert result.get("error") == "not_read_yet"
    assert "send" not in result["say"].lower()


def test_refresh_progress_reads_profiles_for_faculty_only():
    store = setup()
    store.set_profile_url("s1@c.edu", PROFILE_URL)
    assert tools.refresh_progress(tool_context=Ctx("s1@c.edu"))["error"] == "faculty_only"
    result = tools.refresh_progress(tool_context=Ctx("fac@c.edu"))
    assert result["read"] == 1 and result["failed"] == 0
    assert store.snapshots("s1@c.edu")


def test_refresh_progress_refuses_beyond_pilot_scale():
    store = setup()
    for n in range(tools.REFRESH_LIMIT + 1):
        store.upsert_person({"email": f"x{n}@c.edu", "role": "student", "profile_url": PROFILE_URL})
    result = tools.refresh_progress(tool_context=Ctx("fac@c.edu"))
    assert result["error"] == "too_many"


def test_unknown_certification_is_said_plainly():
    setup()
    result = tools.cohort_overview("4242", tool_context=Ctx("fac@c.edu"))
    assert result.get("error") == "unknown_certification"


def test_drafts_are_validated_and_need_approval_for_graded_use():
    store = setup()
    fac = Ctx("fac@c.edu")
    result = tools.save_draft_questions(
        "1268",
        [{"text": "Good?", "options": ["yes", "no"], "answer": 0, "explanation": "e"},
         {"text": "Broken", "options": ["only one"], "answer": 0, "explanation": ""}],
        "link", "https://www.skills.google/course_templates/1268", tool_context=fac)
    assert result["saved"] == 1 and len(result["rejected"]) == 1
    assert store.list_questions("1268", ("approved",)) == []
    drafts = tools.list_questions("1268", tool_context=fac)["questions"]
    assert drafts[0]["answer"] == 0  # faculty may see the key
    tools.approve_questions([drafts[0]["id"]], tool_context=fac)
    assert len(store.list_questions("1268", ("approved",))) == 1


def test_link_sourced_drafts_record_the_real_course_page_not_the_models_guess():
    # Measured: the model saved "skills.google/courses/1268", a page that doesn't exist.
    store = setup()
    tools.save_draft_questions(
        "1268", [{"text": "Q?", "options": ["a", "b"], "answer": 0, "explanation": ""}],
        "link", "https://www.skills.google/courses/1268", tool_context=Ctx("fac@c.edu"))
    saved = store.list_questions("1268", ("draft",))[0]
    assert saved["source_ref"] == "https://www.skills.google/course_templates/1268"


def test_draft_source_type_is_checked():
    setup()
    result = tools.save_draft_questions("1268", [], "made-up", "", tool_context=Ctx("fac@c.edu"))
    assert result.get("error") == "bad_source"


def test_open_window_then_export_marks():
    store = setup()
    store.add_questions([{"course_id": "1268", "text": "Q1", "options": ["a", "b"], "answer": 0,
                          "explanation": "", "source_type": "faculty", "source_ref": "",
                          "status": "approved"}])
    fac = Ctx("fac@c.edu")
    assert "error" not in tools.open_graded_quiz("1268", 30, tool_context=fac)
    s1 = Ctx("s1@c.edu")
    started = tools.start_quiz("1268", "graded", tool_context=s1)
    tools.answer_quiz_question(started["attempt_id"], started["questions"][0]["id"], 0, tool_context=s1)
    tools.submit_quiz(started["attempt_id"], tool_context=s1)
    marks = tools.export_marks("1268", tool_context=fac)
    assert marks["rows"][0]["email"] == "s1@c.edu" and marks["rows"][0]["score"] == 1
    assert "s1@c.edu,1,1" in marks["csv"]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {name}")
    print("\nall checks passed")
