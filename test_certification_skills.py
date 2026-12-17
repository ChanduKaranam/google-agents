"""Offline tests for reading Google Skills pages. No network.

The fixtures reproduce the real page structure (checked 2026-12-11 against
skills.google/paths/1951 and a public profile) with synthetic people in them.

Run with: .venv/bin/python test_certification_skills.py
"""

from datetime import date

from certification_agent import skills

PATH_HTML = """<html><head>
<script type='application/ld+json'>
{"@context":"https://schema.org","@type":"Course","name":"Generative AI Leader Certification",
 "hasPart":[
  {"@type":"Course","name":"Gen AI: Beyond the Chatbot","url":"https://www.skills.google/course_templates/1268"},
  {"@type":"Course","name":"Gen AI: Unlock Foundational Concepts","url":"https://www.skills.google/course_templates/1265"},
  {"@type":"Course","name":"Gen AI: Navigate the Landscape","url":"https://www.skills.google/course_templates/1261"}
 ]}
</script>
<script type='application/ld+json'>{"@type":"BreadcrumbList"}</script>
</head><body>Loading...</body></html>"""

PROFILE_HTML = """<html><body>
<ql-avatar size='160' src='x'></ql-avatar>
<h1 class='ql-display-small'>
Asha Rao
</h1>
<p class='ql-body-large l-mbl'>
Member since 2026
</p>
<div class='profile-league'>
<h2 class='ql-headline-medium'>Gold League</h2>
<strong>3,284 points</strong>
</div>
<div class='profile-badges'>
<div class='profile-badge'>
<a class="badge-image" href="#"><img src="x" /></a><span class='ql-title-medium l-mts'>
Gen AI: Beyond the Chatbot
</span>
<span class='ql-body-medium l-mbs'>
Earned Sep 22, 2026 EDT
</span>
</div>
<div class='profile-badge'>
<a class="badge-image" href="#"><img src="x" /></a><span class='ql-title-medium l-mts'>
Late Night Lab &amp; Quiz
</span>
<span class='ql-body-medium l-mbs'>
Earned Dec 8, 2026 EST
</span>
</div>
</div>
</body></html>"""

EMPTY_PROFILE_HTML = """<html><body>
<h1 class='ql-display-small'> New Learner </h1>
<div class='profile-league'><strong>0 points</strong></div>
<div class='profile-badges'></div>
</body></html>"""


def test_parse_path_reads_courses_from_json_ld():
    path = skills.parse_path(PATH_HTML, path_id="1951")
    assert path["id"] == "1951"
    assert path["name"] == "Generative AI Leader Certification"
    assert [c["id"] for c in path["courses"]] == ["1268", "1265", "1261"]
    assert path["courses"][0]["name"] == "Gen AI: Beyond the Chatbot"


def test_parse_path_fails_loudly_when_layout_changes():
    # A silent empty list would make every student look "not started".
    try:
        skills.parse_path("<html>no data here</html>", path_id="1951")
    except skills.PageChanged:
        return
    raise AssertionError("expected PageChanged")


def test_parse_profile_reads_name_points_and_badges():
    profile = skills.parse_profile(PROFILE_HTML)
    assert profile["name"] == "Asha Rao"
    assert profile["points"] == 3284
    assert [b["title"] for b in profile["badges"]] == [
        "Gen AI: Beyond the Chatbot", "Late Night Lab & Quiz"]
    assert profile["badges"][0]["earned_raw"] == "Sep 22, 2026 EDT"


def test_badge_dates_give_the_ist_date_it_was_certainly_earned_by():
    # Google prints only a US Eastern date, never the time. "Dec 8 EST" spans
    # 10:30 IST Dec 8 to 10:30 IST Dec 9, so the badge is certainly earned by
    # Dec 9 IST -- the safe date for a weekly cutoff.
    assert skills.earned_by_ist("Dec 8, 2026 EST") == date(2026, 12, 9)
    assert skills.earned_by_ist("Sep 22, 2026 EDT") == date(2026, 9, 23)
    assert skills.earned_by_ist("Dec 31, 2026 EST") == date(2027, 1, 1)
    # Real pages pad single-digit days with a second space.
    assert skills.earned_by_ist("Dec  8, 2026 EST") == date(2026, 12, 9)


def test_unreadable_badge_date_fails_loudly():
    try:
        skills.earned_by_ist("sometime last week")
    except skills.PageChanged:
        return
    raise AssertionError("expected PageChanged")


def test_empty_profile_is_valid_not_an_error():
    profile = skills.parse_profile(EMPTY_PROFILE_HTML)
    assert profile["points"] == 0 and profile["badges"] == []


def test_parse_profile_fails_loudly_without_points_block():
    try:
        skills.parse_profile("<html><h1 class='ql-display-small'>X</h1></html>")
    except skills.PageChanged:
        return
    raise AssertionError("expected PageChanged")


COURSE_HTML = """<script type='application/ld+json'>
{"@type":"Course","@id":"https://www.skills.google/course_templates/1268",
 "name":"Gen AI: Beyond the Chatbot",
 "description":"<p>Explore &amp; apply foundation models.</p>",
 "about":["Generative AI","Prompt Engineering"],
 "teaches":["Describe foundation models.","Describe prompt engineering."]}
</script>"""


def test_parse_course_reads_objectives_for_question_writing():
    course = skills.parse_course(COURSE_HTML, "1268")
    assert course["name"] == "Gen AI: Beyond the Chatbot"
    assert course["description"] == "Explore & apply foundation models."
    assert course["teaches"] == ["Describe foundation models.", "Describe prompt engineering."]
    assert course["about"] == ["Generative AI", "Prompt Engineering"]


def test_parse_course_fails_loudly_without_json_ld():
    try:
        skills.parse_course("<html></html>", "1268")
    except skills.PageChanged:
        return
    raise AssertionError("expected PageChanged")


def test_only_public_profile_urls_are_accepted():
    ok = "https://www.skills.google/public_profiles/cb9d9919-cc9b-4ff9-94d9-f5c8d0c5c1a2"
    assert skills.normalize_profile_url(ok + "/") == ok
    assert skills.normalize_profile_url(ok.replace("https", "http")) == ok
    for bad in [
        "https://evil.example/public_profiles/cb9d9919-cc9b-4ff9-94d9-f5c8d0c5c1a2",
        "https://www.skills.google/paths/24",
        "https://www.skills.google.evil.com/public_profiles/cb9d9919-cc9b-4ff9-94d9-f5c8d0c5c1a2",
        "https://www.skills.google/public_profiles/../admin",
        "javascript:alert(1)",
    ]:
        try:
            skills.normalize_profile_url(bad)
        except ValueError:
            continue
        raise AssertionError(f"accepted {bad}")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {name}")
    print("\nall checks passed")
