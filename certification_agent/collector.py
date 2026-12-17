"""Read every registered student's public profile and store a dated snapshot.

Run on a schedule (about twice a week) with:
    python -m certification_agent.collector

Pilot scale is 10-20 profiles; automated reading of public profiles still needs
Google's OK (to confirm with Nigath). The pause between requests keeps the
load to one page at a time.

A failed read writes nothing and is reported: no snapshot is better than a
wrong one, because "no badges" would push a student onto the behind list.
"""

import logging
import re
import time
from datetime import date

from . import skills

logger = logging.getLogger(__name__)


def _tokens(name: str) -> set[str]:
    return {t for t in re.split(r"\W+", name.casefold()) if t}


def names_match(roster_name: str, profile_name: str) -> bool:
    """Loose check that a submitted profile belongs to the roster student.

    Profiles carry only a display name, often shorter than the roster's. Every
    word of the shorter name must appear in the longer one. This catches a
    friend's link, not a determined impersonation -- that needs Google's data.
    """
    a, b = _tokens(roster_name), _tokens(profile_name)
    if not a or not b:
        return False
    shorter, longer = sorted((a, b), key=len)
    return shorter <= longer


def refresh_profiles(store, today: date, fetch=skills.fetch_profile,
                     pause: float = 1.0) -> dict:
    report = {"ok": [], "failed": [], "skipped": [], "name_mismatch": []}
    for person in store.list_people("student"):
        url = person.get("profile_url")
        if not url:
            report["skipped"].append(person["email"])
            continue
        try:
            profile = fetch(url)
        except Exception as error:  # noqa: BLE001 - one bad page must not stop the run
            logger.warning("profile read failed for %s: %s", person["email"], error)
            report["failed"].append((person["email"], str(error)))
            continue
        store.add_snapshot(person["email"], {"points": profile["points"],
                                             "badges": profile["badges"],
                                             "profile_name": profile["name"],
                                             "taken_on": today})
        report["ok"].append(person["email"])
        if person.get("name") and not names_match(person["name"], profile["name"]):
            report["name_mismatch"].append((person["email"], profile["name"]))
        if pause:
            time.sleep(pause)
    return report


def refresh_paths(store, fetch=skills.fetch_path) -> dict:
    """Re-read each stored path's course list; keep the old one if a read fails."""
    report = {"ok": [], "failed": []}
    for path in store.list_paths():
        try:
            fresh = fetch(path["id"], path.get("host", "www.skills.google"))
        except Exception as error:  # noqa: BLE001
            report["failed"].append((path["id"], str(error)))
            continue
        store.save_path({**path, **fresh})
        report["ok"].append(path["id"])
    return report


def main() -> None:
    from .store import get_store

    logging.basicConfig(level=logging.INFO)
    store = get_store()
    today = date.today()
    paths = refresh_paths(store)
    profiles = refresh_profiles(store, today)
    logger.info("paths %s", paths)
    logger.info("profiles ok=%d failed=%s skipped=%d mismatch=%s",
                len(profiles["ok"]), profiles["failed"], len(profiles["skipped"]),
                profiles["name_mismatch"])
    if profiles["failed"] or paths["failed"]:
        raise SystemExit(1)  # a scheduler shows the run as failed, not green


if __name__ == "__main__":
    main()
