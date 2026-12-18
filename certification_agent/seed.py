"""The certification catalogue shown in the course list.

Path numbers and names are from skills.google (read 2026-12-17). The courses inside each path
are read live from the public path pages (`skills.py`), so they follow Google's own lists.

Load into Firestore (reads each path's courses from Google at the same time):

    python -m certification_agent.seed <project> [database]

A path whose page cannot be read is skipped and reported: its saved courses are never replaced
by an empty list.
"""

import sys

CATALOGUE = [
    {"id": "1951", "name": "Generative AI Leader Certification", "host": "www.skills.google"},
    {"id": "12", "name": "Professional Cloud Architect Certification", "host": "www.skills.google"},
    {"id": "16", "name": "Professional Data Engineer Certification", "host": "www.skills.google"},
    {"id": "17", "name": "Professional Machine Learning Engineer Certification", "host": "www.skills.google"},
    {"id": "4739", "name": "Gemini Deployment Certified Partner Specialist (fast track)", "host": "partner.skills.google"},
    {"id": "4741", "name": "Gemini Agent Development Certified Partner Specialist (fast track)", "host": "partner.skills.google"},
]


def entry(item: dict, courses: list[dict] | None) -> dict:
    out = {"id": item["id"], "name": item["name"], "url": f"https://{item['host']}/paths/{item['id']}"}
    if courses is not None:
        out["courses"] = courses
        out["activities"] = len(courses)
    return out


def seed(store, fetch=None) -> list[str]:
    """Write the catalogue. `fetch(path_id, host)` returns {"courses": [...]}; without it the paths are
    saved with no courses (tests and local runs). Returns the ids that could not be read."""
    failed = []
    for item in CATALOGUE:
        courses = None
        if fetch is not None:
            try:
                courses = fetch(item["id"], item["host"])["courses"]
            except Exception as error:  # noqa: BLE001 - report and keep what is saved
                print(f"  skipped {item['id']}: {error}")
                failed.append(item["id"])
                continue
        store.save_path(entry(item, courses))
    return failed


if __name__ == "__main__":
    from . import skills
    from .store import FirestoreStore

    if len(sys.argv) < 2:
        raise SystemExit("usage: python -m certification_agent.seed <project> [database]")
    project = sys.argv[1]
    database = sys.argv[2] if len(sys.argv) > 2 else "(default)"
    failed = seed(FirestoreStore(project, database), fetch=skills.fetch_path)
    print(f"seeded {len(CATALOGUE) - len(failed)} of {len(CATALOGUE)} paths into {project}/{database}")
    raise SystemExit(1 if failed else 0)
