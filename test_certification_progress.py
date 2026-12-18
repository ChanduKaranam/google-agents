"""Offline checks for progress records, update rules and course matching.
Run: .venv/bin/python test_certification_progress.py"""
import sys

from certification_agent import progress, skills
from certification_agent.store import MemoryStore

failed = []


def check(label, ok):
    print(("ok   " if ok else "FAIL ") + label)
    if not ok:
        failed.append(label)


PATH = {"id": "12", "name": "Cloud Architect", "courses": [
    {"id": "21", "name": "A Tour of Google Cloud Hands-on Labs"},
    {"id": "35", "name": "Introduction to Google Cloud Compute Engine"},
    {"id": "41", "name": "Introduction to Google Cloud Storage"},
    {"id": "60", "name": "Build Infrastructure with Terraform on Google Cloud"}]}

# --- a new record ----------------------------------------------------------------------------------------------------
rec = progress.new_record("u1", PATH)
check("new record has every course, not started", len(rec["courses"]) == 4 and rec["total"] == 4
      and all(c["status"] == "not_started" for c in rec["courses"].values()))
check("new record is 0%", rec["overall_percent"] == 0 and rec["completed_count"] == 0 and rec["status"] == "not_started")

# --- applying updates --------------------------------------------------------------------------------------------------
new, applied, rejected = progress.apply_updates(rec, PATH, {"21": 100, "35": 42}, "screenshot", "2026-12-17")
check("both updates applied", sorted(a[0] for a in applied) == ["21", "35"] and not rejected)
check("100% is completed, 42% in progress", new["courses"]["21"]["status"] == "completed"
      and new["courses"]["35"]["status"] == "in_progress")
check("source and date are kept", new["courses"]["35"]["source"] == "screenshot" and new["courses"]["35"]["as_of"] == "2026-12-17")
check("overall counts completed courses", new["completed_count"] == 1 and new["overall_percent"] == 25
      and new["status"] == "in_progress" and new["last_source"] == "screenshot")
check("the old record is not changed", rec["courses"]["21"]["percent"] == 0)

_, applied, rejected = progress.apply_updates(new, PATH, {"21": 50}, "screenshot", "2026-12-18")
check("a lower number is rejected", not applied and rejected[0][1].startswith("lower than"))
_, applied, _ = progress.apply_updates(new, PATH, {"35": 42}, "screenshot", "2026-12-18")
check("the same number changes nothing", applied == [])
_, applied, rejected = progress.apply_updates(new, PATH, {"999": 50}, "screenshot", "x")
check("a course not on the path is rejected", not applied and "not a course" in rejected[0][1])
for bad in (101, -1, 42.5, "42", None, True):
    _, applied, rejected = progress.apply_updates(new, PATH, {"41": bad}, "screenshot", "x")
    check(f"bad percent {bad!r} is rejected", not applied and rejected)
_, applied, rejected = progress.apply_updates(new, PATH, {"41": 100, "999": 10, "60": 30}, "screenshot", "x")
check("good updates stand even when another is rejected", [a[0] for a in applied] == ["41", "60"] and len(rejected) == 1)

done, _, _ = progress.apply_updates(rec, PATH, {c["id"]: 100 for c in PATH["courses"]}, "screenshot", "x")
check("all courses done = completed 100%", done["overall_percent"] == 100 and done["status"] == "completed")
grown = {**PATH, "courses": PATH["courses"] + [{"id": "78", "name": "A New Course"}]}
more, _, _ = progress.apply_updates(done, grown, {}, "screenshot", "x")
check("a course added to the path appears, not started", more["courses"]["78"]["status"] == "not_started"
      and more["total"] == 5 and more["overall_percent"] == 80)

# --- matching a screenshot's course name -----------------------------------------------------------------------------------
check("exact name matches", progress.match_course("Introduction to Google Cloud Storage", PATH) == "41")
check("case and punctuation do not matter", progress.match_course("introduction to google cloud storage!", PATH) == "41")
check("a one-word slip still matches", progress.match_course("Introduction to Google Cloud Storag", PATH) == "41")
check("a different course does not match", progress.match_course("Machine Learning Crash Course", PATH) is None)
check("an empty name does not match", progress.match_course("", PATH) is None)
check("a half name does not match", progress.match_course("Introduction to Google Cloud", PATH) is None)
twins = {"id": "1", "name": "x", "courses": [{"id": "1", "name": "Intro to Cloud Storage Part A"},
                                             {"id": "2", "name": "Intro to Cloud Storage Part B"}]}
check("two equally close courses: none", progress.match_course("Intro to Cloud Storage Part", twins) is None)

# --- rows and summary --------------------------------------------------------------------------------------------------
rows = progress.course_rows(new, PATH)
check("rows follow the path order", [r["id"] for r in rows] == ["21", "35", "41", "60"] and rows[0]["n"] == 1)
check("summary says counts", "1 of 4 courses completed (25%)" in progress.summary(new, PATH)
      and "1 in progress" in progress.summary(new, PATH))

# --- the store makes a per-course record on enroll --------------------------------------------------------------------------
store = MemoryStore()
store.save_path(PATH)
store.enroll("u1", "12")
saved = store.get_progress("u1", "12")
check("enrolling creates a per-course record", saved["total"] == 4 and len(saved["courses"]) == 4)
updated, _, _ = progress.apply_updates(saved, PATH, {"21": 100}, "screenshot", "x")
store.save_progress(updated)
check("a saved update reads back", store.get_progress("u1", "12")["completed_count"] == 1)
store.unenroll("u1", "12")
store.enroll("u1", "12")
check("re-enrolling keeps the progress", store.get_progress("u1", "12")["completed_count"] == 1)

# --- the page readers ---------------------------------------------------------------------------------------------------------
LD = ("<script type='application/ld+json'>{\"@type\":\"Course\",\"name\":\"Cert &amp; Path\",\"hasPart\":["
      "{\"url\":\"https://www.skills.google/course_templates/21?x=1\",\"name\":\"Tour\"},"
      "{\"url\":\"https://www.skills.google/course_templates/35\",\"name\":\"Compute &amp; Storage\"},"
      "{\"url\":\"https://www.skills.google/other/9\",\"name\":\"Not a course\"}]}</script>")
parsed = skills.parse_path(LD, "12")
check("path reader takes single-quoted JSON-LD", [c["id"] for c in parsed["courses"]] == ["21", "35"])
check("path reader unescapes names", parsed["name"] == "Cert & Path" and parsed["courses"][1]["name"] == "Compute & Storage")
MENU = ("<title>Partner Path | Google Skills</title><ql-contents-menu modules='[{\"steps\":[{\"activities\":["
        "{\"href\":\"/paths/4739/course_templates/1665\",\"title\":\"Deploy Gemini\"},"
        "{\"href\":\"/paths/4739/course_templates/1749\",\"title\":\"Govern Agents\"}]}]}]'></ql-contents-menu>")
menu = skills.parse_path(MENU, "4739")
check("partner path falls back to the contents menu", [c["id"] for c in menu["courses"]] == ["1665", "1749"])
check("a course's description is read from the JSON-LD", skills.parse_path(LD.replace('"name":"Tour"', '"name":"Tour","description":"<p>Hello  there</p>"'), "12")["courses"][0]["description"] == "Hello there")
check("a course's description is read from the contents menu", skills.parse_path(MENU.replace('"title":"Deploy Gemini"', '"title":"Deploy Gemini","description":"Do it."'), "4739")["courses"][0]["description"] == "Do it.")
try:
    skills.parse_path("<html>nothing</html>", "1")
    check("an unreadable page raises", False)
except skills.PageChanged:
    check("an unreadable page raises, never returns empty", True)
check("course reader gets description", skills.parse_course(
    "<script type='application/ld+json'>{\"@type\":\"Course\",\"name\":\"C\",\"description\":\"<p>Hi  there</p>\","
    "\"teaches\":[\"a\"]}</script>", "5")["description"] == "Hi there")
for bad in ("../x", "12a"):
    try:
        skills.fetch_path(bad)
        check(f"fetch_path refuses {bad!r}", False)
    except ValueError:
        check(f"fetch_path refuses {bad!r}", True)
try:
    skills.fetch_path("12", "evil.example.com")
    check("fetch_path refuses other hosts", False)
except ValueError:
    check("fetch_path refuses other hosts", True)

if failed:
    print(f"\n{len(failed)} FAILED")
    sys.exit(1)
print("\nall checks passed")
