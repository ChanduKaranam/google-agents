"""Turn profile snapshots into per-student progress on one learning path.

A public profile shows only finished badges and an account-wide points total,
so the statuses are deliberately coarse:

- complete     every course in the path has a badge
- in_progress  some courses have a badge
- not_started  no badge from this path (they may still be busy elsewhere)
- no_profile   no data yet: no profile link registered, or never read
               (shown to people as "no data yet", never "no link")

Points are account-wide, not per path. They say whether a student is active on
Skills at all, never whether they have started THIS path, so they feed the
separate `activity` field and never the status.
"""

import re
from datetime import date, timedelta

from .skills import earned_by_ist

ACTIVITY_WINDOW = timedelta(days=14)
# The collector runs about twice a week; a newest read older than this means it
# has stopped, and the row must not be presented as current.
STALE_AFTER = timedelta(days=4)
STATUSES = ("complete", "in_progress", "not_started", "no_profile")


def _key(title: str) -> str:
    return re.sub(r"\s+", " ", title).strip().casefold()


def course_rows(path: dict, badges: list[dict]) -> list[dict]:
    """One row per course: done, and the IST date it was certainly earned by."""
    earned = {_key(b["title"]): b["earned_raw"] for b in badges}
    rows = []
    for course in path["courses"]:
        raw = earned.get(_key(course["name"]))
        rows.append({"id": course["id"], "name": course["name"],
                     "done": raw is not None,
                     "earned_by": earned_by_ist(raw) if raw else None})
    return rows


def _activity(snapshots: list[dict]) -> str:
    latest = snapshots[0]
    for older in snapshots[1:]:
        if latest["taken_on"] - older["taken_on"] >= ACTIVITY_WINDOW:
            return "active" if latest["points"] > older["points"] else "inactive"
    return "unknown"


def student_status(path: dict, snapshots: list[dict], today: date) -> dict:
    """Progress on `path` from this student's snapshots, newest first."""
    total = len(path["courses"])
    if not snapshots:
        return {"status": "no_profile", "done": 0, "total": total,
                "courses": [], "activity": "unknown", "stale": False,
                "points": None, "as_of": None}
    latest = snapshots[0]
    rows = course_rows(path, latest["badges"])
    done = sum(r["done"] for r in rows)
    status = ("complete" if done == total
              else "in_progress" if done else "not_started")
    return {"status": status, "done": done, "total": total, "courses": rows,
            "activity": _activity(snapshots),
            "stale": today - latest["taken_on"] > STALE_AFTER,
            "points": latest["points"], "as_of": latest["taken_on"]}


def cohort_counts(statuses: list[dict]) -> dict:
    counts = dict.fromkeys(STATUSES, 0)
    for s in statuses:
        counts[s["status"]] += 1
    return counts


_ACTIVITY_ORDER = {"inactive": 0, "unknown": 1, "active": 2}


def behind(rows: list[dict]) -> list[dict]:
    """Everyone not yet complete, most in need of a nudge first.

    Students with no profile come first: nobody can see their progress at all.
    """
    return sorted(
        (r for r in rows if r["status"] != "complete"),
        key=lambda r: (r["status"] != "no_profile", r["done"],
                       _ACTIVITY_ORDER[r["activity"]]),
    )
