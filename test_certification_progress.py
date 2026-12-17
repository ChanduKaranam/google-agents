"""Offline tests for per-student progress on a learning path. No network.

Run with: .venv/bin/python test_certification_progress.py
"""

from datetime import date

from certification_agent import progress

PATH = {
    "id": "1951",
    "name": "Generative AI Leader Certification",
    "courses": [
        {"id": "1268", "name": "Gen AI: Beyond the Chatbot"},
        {"id": "1265", "name": "Gen AI: Unlock Foundational Concepts"},
        {"id": "1261", "name": "Gen AI: Navigate the Landscape"},
    ],
}


def snap(points, titles, taken_on, earned="Sep 22, 2026 EDT"):
    return {"points": points, "taken_on": taken_on,
            "badges": [{"title": t, "earned_raw": earned} for t in titles]}


TODAY = date(2026, 12, 11)


def test_course_rows_match_badges_by_title_ignoring_case_and_spacing():
    rows = progress.course_rows(PATH, snap(100, ["gen ai:  beyond the chatbot"], TODAY)["badges"])
    assert [r["done"] for r in rows] == [True, False, False]
    assert rows[0]["earned_by"] == date(2026, 9, 23)
    assert rows[1]["earned_by"] is None


def test_complete_when_every_course_has_a_badge():
    titles = [c["name"] for c in PATH["courses"]]
    s = progress.student_status(PATH, [snap(900, titles, TODAY)], TODAY)
    assert s["status"] == "complete" and s["done"] == 3 and s["total"] == 3


def test_in_progress_with_some_badges():
    s = progress.student_status(PATH, [snap(300, ["Gen AI: Beyond the Chatbot"], TODAY)], TODAY)
    assert s["status"] == "in_progress" and s["done"] == 1


def test_not_started_without_path_badges():
    s = progress.student_status(PATH, [snap(500, ["Some Other Badge"], TODAY)], TODAY)
    assert s["status"] == "not_started" and s["done"] == 0


def test_no_profile_when_never_collected():
    s = progress.student_status(PATH, [], TODAY)
    assert s["status"] == "no_profile" and s["activity"] == "unknown"


def test_activity_from_points_change_over_two_weeks():
    old = snap(200, [], date(2026, 11, 20))
    same = snap(200, [], TODAY)
    more = snap(260, [], TODAY)
    assert progress.student_status(PATH, [same, old], TODAY)["activity"] == "inactive"
    assert progress.student_status(PATH, [more, old], TODAY)["activity"] == "active"


def test_activity_unknown_without_a_snapshot_old_enough_to_compare():
    recent = snap(200, [], date(2026, 12, 5))
    latest = snap(200, [], TODAY)
    assert progress.student_status(PATH, [latest, recent], TODAY)["activity"] == "unknown"


def test_stale_data_is_flagged():
    # The newest read is a week old: the collector has stopped, and the
    # coordinator must not trust the row as current.
    s = progress.student_status(PATH, [snap(100, [], date(2026, 12, 1))], TODAY)
    assert s["stale"] is True


def test_cohort_summary_counts_each_status():
    statuses = [{"status": "complete"}, {"status": "in_progress"},
                {"status": "in_progress"}, {"status": "no_profile"}]
    assert progress.cohort_counts(statuses) == {
        "complete": 1, "in_progress": 2, "not_started": 0, "no_profile": 1}


def test_behind_list_puts_least_done_and_inactive_first_and_skips_complete():
    rows = [
        {"email": "a", "status": "in_progress", "done": 2, "activity": "active"},
        {"email": "b", "status": "complete", "done": 3, "activity": "active"},
        {"email": "c", "status": "not_started", "done": 0, "activity": "inactive"},
        {"email": "d", "status": "in_progress", "done": 2, "activity": "inactive"},
        {"email": "e", "status": "no_profile", "done": 0, "activity": "unknown"},
    ]
    assert [r["email"] for r in progress.behind(rows)] == ["e", "c", "d", "a"]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {name}")
    print("\nall checks passed")
