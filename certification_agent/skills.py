"""Read public Google Skills pages: a learning path's courses and a learner's badges.

Both pages are public and need no login. Checked 2026-12-11:

- A path page (``/paths/{id}``) carries a schema.org JSON-LD ``Course`` whose
  ``hasPart`` lists the path's courses with ``/course_templates/{id}`` urls. That
  block is meant for search engines, so it is far steadier than the visible
  layout, which only fills in after scripts run.
- A public profile (``/public_profiles/{uuid}``) shows a display name, points and
  one entry per earned badge: its title and "Earned <date> <EST|EDT>". It has no
  email and no in-progress data.

Skills answers 403 to clients without a browser User-Agent, so requests send one.
Every parser raises ``PageChanged`` instead of returning an empty result: a
broken read must never look like "this student has no badges".
"""

import html
import json
import re
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

import httpx

SKILLS_HOSTS = ("www.skills.google", "partner.skills.google")
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130 Safari/537.36"
)
TIMEOUT_SECONDS = 20

_JSON_LD = re.compile(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", re.S)
_COURSE_ID = re.compile(r"/course_templates/(\d+)")
_NAME = re.compile(r"<h1 class='ql-display-small'>\s*(.*?)\s*</h1>", re.S)
_POINTS = re.compile(r"<strong>\s*([\d,]+)\s+points?\s*</strong>")
_BADGE = re.compile(
    r"<span class='ql-title-medium l-mts'>\s*(.*?)\s*</span>\s*"
    r"<span class='ql-body-medium l-mbs'>\s*Earned\s+(.*?)\s*</span>",
    re.S,
)
_PROFILE_PATH = re.compile(r"^/public_profiles/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/?$")
_EARNED = re.compile(r"^([A-Z][a-z]{2} \d{1,2}, \d{4}) (EST|EDT)$")
# End of the US Eastern day, in IST: EST is UTC-5 and EDT UTC-4; IST is UTC+5:30.
_US_DAY_END_TO_IST = {"EST": timedelta(hours=10, minutes=30),
                      "EDT": timedelta(hours=9, minutes=30)}


class PageChanged(Exception):
    """A Skills page no longer has the structure this module reads."""


def parse_path(page: str, path_id: str) -> dict:
    """Return ``{"id", "name", "courses": [{"id", "name"}]}`` for a path page."""
    for block in _JSON_LD.findall(page):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            parts = item.get("hasPart") if isinstance(item, dict) else None
            if not parts:
                continue
            courses = []
            for part in parts:
                match = _COURSE_ID.search(part.get("url", ""))
                if match and part.get("name"):
                    courses.append({"id": match.group(1),
                                    "name": html.unescape(part["name"]).strip()})
            if courses:
                return {"id": str(path_id),
                        "name": html.unescape(item.get("name", "")).strip(),
                        "courses": courses}
    raise PageChanged(f"path {path_id}: no course list in the page's JSON-LD")


def parse_course(page: str, course_id: str) -> dict:
    """Return a course's name, description, topics and learning objectives."""
    for block in _JSON_LD.findall(page):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict) and item.get("@type") == "Course" and item.get("name"):
                description = re.sub(r"<[^>]+>", " ", item.get("description", ""))
                return {"id": str(course_id),
                        "name": html.unescape(item["name"]).strip(),
                        "description": re.sub(r"\s+", " ", html.unescape(description)).strip(),
                        "about": [html.unescape(a) for a in item.get("about", [])],
                        "teaches": [html.unescape(t) for t in item.get("teaches", [])]}
    raise PageChanged(f"course {course_id}: no course data in the page's JSON-LD")


def parse_profile(page: str) -> dict:
    """Return ``{"name", "points", "badges": [{"title", "earned_raw"}]}``."""
    name = _NAME.search(page)
    points = _POINTS.search(page)
    if not name or not points:
        raise PageChanged("profile: name or points block not found")
    badges = [{"title": html.unescape(re.sub(r"\s+", " ", title)).strip(),
               "earned_raw": raw.strip()}
              for title, raw in _BADGE.findall(page)]
    # Every badge entry has an "Earned" line; a count mismatch means the badge
    # markup changed and some badges were silently skipped.
    if page.count("class='profile-badge'") != len(badges):
        raise PageChanged("profile: some badges could not be read")
    return {"name": html.unescape(name.group(1)).strip(),
            "points": int(points.group(1).replace(",", "")),
            "badges": badges}


def earned_by_ist(raw: str) -> date:
    """The IST date by which a badge printed as e.g. "Dec 8, 2026 EST" was certainly earned."""
    match = _EARNED.match(re.sub(r"\s+", " ", raw).strip())
    if not match:
        raise PageChanged(f"unreadable badge date {raw!r}")
    us_day = datetime.strptime(match.group(1), "%b %d, %Y")
    return (us_day + timedelta(days=1) + _US_DAY_END_TO_IST[match.group(2)]).date()


def normalize_profile_url(url: str) -> str:
    """Accept only a Skills public-profile url; return it in canonical form.

    This is a trust boundary: the url comes from a student, and the collector
    will fetch it.
    """
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or parts.hostname not in SKILLS_HOSTS:
        raise ValueError("Not a Google Skills public profile link.")
    match = _PROFILE_PATH.match(parts.path)
    if not match or parts.query or parts.fragment:
        raise ValueError("Not a Google Skills public profile link.")
    return f"https://{parts.hostname}/public_profiles/{match.group(1)}"


def _get(url: str) -> str:
    response = httpx.get(url, headers={"User-Agent": USER_AGENT},
                         timeout=TIMEOUT_SECONDS, follow_redirects=False)
    response.raise_for_status()
    return response.text


def fetch_path(path_id: str, host: str = "www.skills.google") -> dict:
    if host not in SKILLS_HOSTS or not str(path_id).isdigit():
        raise ValueError("Unknown Skills path.")
    return parse_path(_get(f"https://{host}/paths/{path_id}"), str(path_id))


def fetch_course(course_id: str, host: str = "www.skills.google") -> dict:
    if host not in SKILLS_HOSTS or not str(course_id).isdigit():
        raise ValueError("Unknown Skills course.")
    return parse_course(_get(f"https://{host}/course_templates/{course_id}"), str(course_id))


def fetch_profile(url: str) -> dict:
    return parse_profile(_get(normalize_profile_url(url)))
