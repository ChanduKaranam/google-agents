"""A student's progress in one certification, and the rules for changing it. Pure: no ADK, no I/O.

One record per student and path (the `progress` document):

    {user_id, path_id, status, overall_percent, completed_count, total, last_source, updated_at,
     courses: {course_id: {status, percent, source, as_of}}}

- `status` of a course: not_started | in_progress | completed. 100% is completed.
- `overall_percent` is courses completed out of the path's courses, so "3 of 24" and 12% agree.
- `source` says where a number came from: `none` (nothing yet) or `screenshot` (the student's own
  picture, confirmed by them). Later: `badge` (a verified profile).

Rules the code enforces, whatever the model said:
- only courses that are on the path can be updated;
- a percent is a whole number from 0 to 100;
- a number never goes DOWN: Google's progress only grows, so a lower reading is a misreading.
"""

import difflib
import re
import time

NOT_STARTED, IN_PROGRESS, COMPLETED = "not_started", "in_progress", "completed"
LABEL = {NOT_STARTED: "Not started", IN_PROGRESS: "In progress", COMPLETED: "Completed"}
SOURCE_LABEL = {"none": "No data yet", "screenshot": "Student-shown"}
MATCH_CUTOFF = 0.88  # how alike a screenshot's course name must be to a course on the path


def status_for(percent: int) -> str:
    return COMPLETED if percent >= 100 else IN_PROGRESS if percent > 0 else NOT_STARTED


def new_record(user_id: str, path: dict) -> dict:
    """An empty record: every course of the path is not started."""
    courses = {str(c["id"]): {"status": NOT_STARTED, "percent": 0, "source": "none", "as_of": None}
               for c in path.get("courses") or []}
    return {"user_id": user_id, "path_id": str(path["id"]), "status": NOT_STARTED, "overall_percent": 0,
            "completed_count": 0, "total": len(courses), "last_source": "none",
            "updated_at": time.time(), "courses": courses}


def _recount(record: dict) -> None:
    courses = record["courses"].values()
    done = sum(1 for c in courses if c["status"] == COMPLETED)
    total = len(record["courses"]) or 1
    record["completed_count"] = done
    record["total"] = len(record["courses"])
    record["overall_percent"] = round(100 * done / total)
    record["status"] = (COMPLETED if done == record["total"] and done
                        else IN_PROGRESS if any(c["percent"] > 0 for c in record["courses"].values())
                        else NOT_STARTED)


def apply_updates(record: dict, path: dict, updates: dict, source: str, as_of: str) -> tuple[dict, list, list]:
    """Apply {course_id: percent} to a copy of `record`.

    Returns (new record, applied, rejected). `applied` is [(course_id, old, new)];
    `rejected` is [(course_id, reason)]. Nothing is half-applied: each course stands on its own.
    """
    new = {**record, "courses": {k: dict(v) for k, v in record["courses"].items()}}
    known = {str(c["id"]) for c in path.get("courses") or []}
    for cid in known:  # a path that gained a course since the record was made
        new["courses"].setdefault(cid, {"status": NOT_STARTED, "percent": 0, "source": "none", "as_of": None})
    applied, rejected = [], []
    for cid, percent in updates.items():
        cid = str(cid)
        if cid not in known:
            rejected.append((cid, "not a course of this certification"))
            continue
        if isinstance(percent, bool) or not isinstance(percent, (int, float)) or percent != int(percent) \
                or not 0 <= int(percent) <= 100:
            rejected.append((cid, "not a percentage from 0 to 100"))
            continue
        percent = int(percent)
        old = new["courses"][cid]["percent"]
        if percent < old:
            rejected.append((cid, f"lower than the saved {old}%"))
            continue
        if percent == old:
            continue
        new["courses"][cid] = {"status": status_for(percent), "percent": percent, "source": source, "as_of": as_of}
        applied.append((cid, old, percent))
    if applied:
        new["last_source"] = source
        new["updated_at"] = time.time()
    _recount(new)
    return new, applied, rejected


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", (text or "").casefold())).strip()


def match_course(name: str, path: dict) -> str | None:
    """The id of the path's course a screenshot's `name` means, or None. Exact after tidying, else a
    close, UNIQUE match: two courses that are both close means we cannot tell, so none."""
    wanted = _norm(name)
    if not wanted:
        return None
    scored = sorted(((difflib.SequenceMatcher(None, wanted, _norm(c["name"])).ratio(), str(c["id"]))
                     for c in path.get("courses") or []), reverse=True)
    if not scored or scored[0][0] < MATCH_CUTOFF:
        return None
    if len(scored) > 1 and scored[1][0] >= MATCH_CUTOFF and scored[1][0] > scored[0][0] - 0.03:
        return None
    return scored[0][1]


def course_rows(record: dict, path: dict) -> list[dict]:
    """The path's courses in order, each with its saved status, for the progress panel."""
    rows = []
    for number, course in enumerate(path.get("courses") or [], start=1):
        saved = record["courses"].get(str(course["id"])) or {"status": NOT_STARTED, "percent": 0, "source": "none", "as_of": None}
        rows.append({"n": number, "id": str(course["id"]), "name": course["name"], "status": saved["status"],
                     "percent": saved["percent"], "source": saved["source"], "as_of": saved["as_of"]})
    return rows


def summary(record: dict, path: dict) -> str:
    done, total = record["completed_count"], record["total"]
    started = sum(1 for c in record["courses"].values() if c["status"] == IN_PROGRESS)
    return f"{path['name']}: {done} of {total} courses completed ({record['overall_percent']}%)" \
           + (f", {started} in progress." if started else ".")
