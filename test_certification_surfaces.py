"""Offline tests for the certification agent's A2UI cards and button clicks.

Run with: .venv/bin/python test_certification_surfaces.py
"""

import json
from datetime import date, datetime, timezone

from certification_agent import agent, surfaces, tools
from certification_agent.store import MemoryStore
from test_certification_tools import PATH, PROFILE_URL, Ctx, setup


def components(messages):
    return [c for m in messages if "surfaceUpdate" in m for c in m["surfaceUpdate"]["components"]]


def texts(messages):
    return [c["component"]["Text"]["text"]["literalString"]
            for c in components(messages) if "Text" in c["component"]]


def actions(messages):
    return [c["component"]["Button"]["action"] for c in components(messages)
            if "Button" in c["component"]]


def assert_well_formed(messages):
    ids = [c["id"] for c in components(messages)]
    assert len(ids) == len(set(ids)), ids
    known = set(ids)
    for c in components(messages):
        spec = next(iter(c["component"].values()))
        refs = list(spec.get("children", {}).get("explicitList", []))
        if "child" in spec:
            refs.append(spec["child"])
        assert set(refs) <= known, (c["id"], refs)
    for m in messages:
        if "beginRendering" in m:
            assert m["beginRendering"]["root"] in known


def with_bank(store):
    return store.add_questions([
        {"course_id": "1268", "text": "Q1?", "options": ["a", "b"], "answer": 1,
         "explanation": "secret why", "source_type": "faculty", "source_ref": "", "status": "approved"},
        {"course_id": "1268", "text": "Q2?", "options": ["c", "d"], "answer": 0,
         "explanation": "secret why", "source_type": "faculty", "source_ref": "", "status": "approved"},
    ])


def test_every_surface_kind_is_well_formed():
    store = setup()
    with_bank(store)
    tools.register_profile(PROFILE_URL, tool_context=Ctx("s1@c.edu"))
    fac, stu = Ctx("fac@c.edu"), Ctx("s1@c.edu")
    calls = [
        (stu, lambda c: tools.show_my_progress(tool_context=c)),
        (stu, lambda c: tools.start_quiz("1268", "practice", tool_context=c)),
        (fac, lambda c: tools.cohort_overview("1951", tool_context=c)),
        (fac, lambda c: tools.behind_list("1951", tool_context=c)),
        (fac, lambda c: tools.list_certifications(tool_context=c)),
    ]
    for ctx, call in calls:
        call(ctx)
        messages = surfaces.render(ctx.state["surface"], store)
        assert messages, ctx.state["surface"]["kind"]
        assert_well_formed(messages)


def test_quiz_card_shows_the_next_question_with_option_buttons_and_no_key():
    store = setup()
    with_bank(store)
    ctx = Ctx("s1@c.edu")
    started = tools.start_quiz("1268", "practice", tool_context=ctx)
    messages = surfaces.render(ctx.state["surface"], store)
    dumped = json.dumps(messages)
    assert "secret why" not in dumped and '"answer"' not in dumped
    first = started["questions"][0]
    assert first["text"] in texts(messages)
    names = [a["name"] for a in actions(messages)]
    assert names.count("quiz_answer") == len(first["options"])


def test_quiz_card_offers_submit_once_everything_is_answered():
    store = setup()
    with_bank(store)
    ctx = Ctx("s1@c.edu")
    started = tools.start_quiz("1268", "practice", tool_context=ctx)
    for shown in started["questions"]:
        tools.answer_quiz_question(started["attempt_id"], shown["id"], 0, tool_context=ctx)
    messages = surfaces.render(ctx.state["surface"], store)
    assert [a["name"] for a in actions(messages)].count("quiz_submit") == 1


def click(ctx, name, **context):
    payload = {"data": {"userAction": {"name": name, "context": context}}}
    return agent.handle_action(ctx, "<a2a_datapart_json>" + json.dumps(payload) + "</a2a_datapart_json>")


def test_clicking_an_option_records_it_and_draws_the_next_question():
    store = setup()
    with_bank(store)
    ctx = Ctx("s1@c.edu")
    started = tools.start_quiz("1268", "practice", tool_context=ctx)
    first = started["questions"][0]
    reply, messages = click(ctx, "quiz_answer", attempt_id=started["attempt_id"],
                            question_id=first["id"], choice="1")
    assert store.get_attempt(started["attempt_id"])["answers"][first["id"]] == 1
    assert started["questions"][1]["text"] in texts(messages)


def test_clicking_submit_grades_and_shows_the_result():
    store = setup()
    with_bank(store)
    ctx = Ctx("s1@c.edu")
    started = tools.start_quiz("1268", "practice", tool_context=ctx)
    reply, messages = click(ctx, "quiz_submit", attempt_id=started["attempt_id"])
    assert "0 out of 2" in reply
    assert_well_formed(messages)


def test_student_chip_cannot_open_a_faculty_view():
    setup()
    ctx = Ctx("s1@c.edu")
    reply, messages = click(ctx, "show", view="behind", path_id="1951")
    assert "only available to faculty" in reply


def test_plain_text_is_not_an_action():
    assert agent.handle_action(Ctx("s1@c.edu"), "who is behind?") is None


def test_chips_depend_on_role():
    setup()
    student = texts(surfaces.chips(surfaces.chip_labels("student")))
    faculty = texts(surfaces.chips(surfaces.chip_labels("faculty")))
    assert "My progress" in student and "Who is behind?" not in student
    assert "Who is behind?" in faculty


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {name}")
    print("\nall checks passed")
