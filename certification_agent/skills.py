"""Read public Google Skills pages: a path's courses and a course's description.

Trimmed from the previous build's skills.py (branch feature/certification-agent), which read
the same pages; badges and profiles are not read here. Public, no login. Checked 2026-12-17:

- A path page (``/paths/{id}``) carries a schema.org JSON-LD ``Course`` whose ``hasPart``
  lists the path's courses with ``/course_templates/{id}`` urls. The block is meant for
  search engines, so it is steadier than the visible layout, which fills in by script.
  Its script tag uses single quotes (``type='application/ld+json'``).
- A course page carries a JSON-LD ``Course`` with a description, topics and objectives.

Skills answers 403 to clients without a browser User-Agent, so requests send one.
Every parser raises ``PageChanged`` instead of returning an empty result: a broken read
must never look like "this path has no courses".
"""

import html
import json
import re

import httpx

SKILLS_HOSTS = ("www.skills.google", "partner.skills.google")
USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/130 Safari/537.36")
TIMEOUT_SECONDS = 20

_JSON_LD = re.compile(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", re.S)
_COURSE_ID = re.compile(r"/course_templates/(\d+)")


class PageChanged(Exception):
    """A Skills page no longer has the structure this module reads."""


def _items(page: str):
    for block in _JSON_LD.findall(page):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        yield from (data if isinstance(data, list) else [data])


def _clean(text: str) -> str:
    """A description as one tidy line of plain text."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def parse_path(page: str, path_id: str) -> dict:
    """``{"id", "name", "courses": [{"id", "name", "description"}]}`` for a path page, in the path's order.
    The description is the short official text the path page shows for each course (it can be empty)."""
    for item in _items(page):
        parts = item.get("hasPart") if isinstance(item, dict) else None
        if not parts:
            continue
        courses = []
        for part in parts:
            match = _COURSE_ID.search(part.get("url", ""))
            if match and part.get("name"):
                courses.append({"id": match.group(1), "name": html.unescape(part["name"]).strip(),
                                "description": _clean(part.get("description"))})
        if courses:
            return {"id": str(path_id), "name": html.unescape(item.get("name", "")).strip(), "courses": courses}
    courses = _menu_courses(page)
    if courses:
        name = re.search(r"<title>\s*(.*?)\s*(?:\||</title>)", page, re.S)
        return {"id": str(path_id), "name": html.unescape(name.group(1)).strip() if name else "", "courses": courses}
    raise PageChanged(f"path {path_id}: no course list in the page")


def _menu_courses(page: str) -> list[dict]:
    """The partner paths have no JSON-LD list. Their page embeds the contents menu as JSON in the
    `modules` attribute of <ql-contents-menu>: steps, each with activities {href, title}."""
    found = re.search(r"<ql-contents-menu[^>]*modules='(.*?)'", page, re.S)
    if not found:
        return []
    try:
        modules = json.loads(html.unescape(found.group(1)))
    except ValueError:
        return []
    courses = []
    for module in modules if isinstance(modules, list) else []:
        for step in module.get("steps", []):
            for activity in step.get("activities", []):
                match = _COURSE_ID.search(activity.get("href", ""))
                if match and activity.get("title"):
                    courses.append({"id": match.group(1), "name": html.unescape(activity["title"]).strip(),
                                    "description": _clean(activity.get("description"))})
    return courses


def parse_course(page: str, course_id: str) -> dict:
    """A course's name, description, topics and learning objectives."""
    for item in _items(page):
        if isinstance(item, dict) and item.get("@type") == "Course" and item.get("name"):
            description = re.sub(r"<[^>]+>", " ", item.get("description", ""))
            return {"id": str(course_id),
                    "name": html.unescape(item["name"]).strip(),
                    "description": re.sub(r"\s+", " ", html.unescape(description)).strip(),
                    "about": [html.unescape(a) for a in item.get("about", [])],
                    "teaches": [html.unescape(t) for t in item.get("teaches", [])]}
    raise PageChanged(f"course {course_id}: no course data in the page's JSON-LD")


def _get(url: str) -> str:
    response = httpx.get(url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT_SECONDS, follow_redirects=False)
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
