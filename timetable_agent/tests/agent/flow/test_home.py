"""The first screen: the saved timetables with Open on each, and what each suggestion on the start page opens."""
import json
from pathlib import Path

import pytest

pytest.importorskip("google.adk")

from google.genai import types  # noqa: E402

from timetable_builder.agent import callbacks  # noqa: E402
from timetable_builder.agent import tools as agent_tools  # noqa: E402
from timetable_builder.storage import docs as docs_module  # noqa: E402

from support.agent import Context, a2ui_messages, run  # noqa: E402
from support.flow import buttons_first, comps_of, ids_ok, turn  # noqa: E402
from flow.test_step7 import TERM, built, imported  # noqa: E402

PAGE = json.loads((Path(__file__).resolve().parents[3] / "deploy" / "start_page.json").read_text())
EXISTING, DRAFT, NEW, NEEDED = [p["text"] for p in PAGE["starterPrompts"]]


def say(context, words):
    context.user_content = types.Content(role="user", parts=[types.Part(text=words)])
    return run(callbacks.read_uploads(context))


def title(answer):
    return next(c["cardTitle"] for c in comps_of(a2ui_messages(answer)) if c["component"] == "Canvas")


def rows(answer):
    ids_ok(a2ui_messages(answer))
    return next(c for c in comps_of(a2ui_messages(answer)) if c["component"] == "DataTable")["rows"]


def listed(answer):
    return [(r["branch"], r["year"], r["sections"], r["status"]) for r in rows(answer)]


BOTH = [("CSE", "Year 1", "1", "✅ Published v3"), ("ECE", "Year 1", "1", "✅ Published v3")]


@pytest.mark.parametrize("words", [EXISTING, "hi"])
def test_a_new_chat_shows_the_saved_timetables_and_open_fills_one_in(screen_on, memory_docs, words):
    imported(memory_docs)
    context = Context()
    answer = say(context, words)
    assert title(answer) == "Timetables" and listed(answer) == BOTH
    table = next(c for c in comps_of(a2ui_messages(answer)) if c["component"] == "DataTable")
    event = table["columns"][0]["actions"][0]["action"]["event"]
    assert event["name"] == "home_open" and event["context"]["key"] == "$row.key"
    opened = turn(context, "home_open", {"key": rows(answer)[0]["key"]})
    assert context.state["step"] == 7 and "published v3" in opened.parts[0].text
    assert set(context.state["teacher_timetable"]) == {"1CSE01"}


def test_create_new_asks_how_to_start(screen_on, memory_docs):
    imported(memory_docs)
    context = Context()
    assert title(say(context, NEW)) == "New timetable" and not context.state.get("step")
    other = Context()
    say(other, "hi")
    assert title(turn(other, "home_new", {})) == "New timetable"


def test_what_do_i_need_lists_it_and_asks_how_to_start(screen_on, memory_docs):
    imported(memory_docs)
    answer = say(Context(), NEEDED)
    assert "Periods per week" in answer.parts[0].text and "Faculty ID" in answer.parts[0].text
    assert title(answer) == "New timetable"


def test_continue_my_draft_shows_only_what_is_not_published(screen_on, memory_docs):
    imported(memory_docs)
    none = say(Context(), DRAFT)
    assert "No timetable has unpublished changes" in none.parts[0].text and listed(none) == BOTH
    memory_docs.set(f"{TERM}/4", {"status": "draft", "basedOn": {"termId": "2026-09", "versionNo": 3}})
    for code, doc in memory_docs.list(f"{TERM}/3/sections"):
        memory_docs.set(f"{TERM}/4/sections/{code}", {**doc, **({"classes": []} if code == "1ECE01" else {})})
    assert listed(say(Context(), DRAFT)) == [("ECE", "Year 1", "1", "✏️ Draft v4")]
    assert listed(say(Context(), "hi")) == [BOTH[0], ("ECE", "Year 1", "1", "✏️ Draft v4")]


def test_every_term_is_listed_newest_first(screen_on, memory_docs):
    imported(memory_docs)
    memory_docs.set("terms/2027-02", {})
    memory_docs.set("terms/2027-02/versions/1", {"status": "draft"})
    memory_docs.set("terms/2027-02/versions/1/sections/2CSE01", {"programme": "CSE", "year": 1, "semester": 2})
    found = rows(say(Context(), "hi"))
    assert [r["key"] for r in found] == ["2026-27|1|2|CSE", "2026-27|1|1|CSE", "2026-27|1|1|ECE"]


def test_nothing_saved_or_no_database_starts_a_new_one(screen_on, memory_docs, monkeypatch):
    answer = say(Context(), EXISTING)
    assert "no saved timetables yet" in answer.parts[0].text and title(answer).startswith("Step 1")
    monkeypatch.setattr(docs_module, "_OPEN", None)  # opening the real one is refused in tests
    answer = say(Context(), EXISTING)
    assert "could not reach" in answer.parts[0].text and title(answer).startswith("Step 1")


def test_opening_another_timetable_warns_first_and_leaves_nothing_of_the_old_one(screen_on, memory_docs):
    context = built("CSE", "2")
    imported(memory_docs)
    agent_tools.show_timetables(context)
    shown = callbacks.draw_screen(context)
    assert any("Save it as a draft first" in c.get("text", "") for c in comps_of(a2ui_messages(shown)))
    assert set(context.state["flow_timetable"]) == {"1CSE01", "1CSE02"}  # looking at the list loses nothing
    turn(context, "home_open", {"key": "2026-27|1|1|ECE"})
    assert set(context.state["flow_timetable"]) == {"1ECE01"}
    assert {r["section"] for r in context.state["inputs"]["data"]["sections"]} == {"1ECE01"}
    assert {f["faculty_id"] for f in context.state["inputs"]["data"]["faculty"]} == {"F1", "F2"}


def test_a_timetable_is_opened_by_words_after_the_list(screen_on, memory_docs):
    imported(memory_docs)
    context = Context()
    say(context, "hi")
    assert say(context, "open CSE first year") is None  # the model answers, with its tools
    assert agent_tools.open_timetable("cse", 1, context)["ok"]
    assert "published v3" in callbacks.draw_screen(context).parts[0].text and context.state["step"] == 7
    missed = agent_tools.open_timetable("MECH", 1, context)
    assert not missed["ok"] and title(callbacks.draw_screen(context)) == "Timetables" and context.state["flow_timetable"]


def test_a_key_that_is_not_there_shows_the_list_again(screen_on, memory_docs):
    imported(memory_docs)
    for key in ("2026-27|1|1|MECH", "rubbish", None):
        answer = turn(Context(), "home_open", {"key": key})
        assert "could not be opened" in answer.parts[0].text and listed(answer) == BOTH


def menu(answer):
    return next(c for c in comps_of(a2ui_messages(answer)) if c["component"] == "MaterialMenu")


def test_the_branch_dropdown_shows_one_branch_at_once_and_all_again(screen_on, memory_docs):
    imported(memory_docs)
    context = Context()
    first = say(context, "hi")
    pick = menu(first)
    row = next(c for c in comps_of(a2ui_messages(first)) if pick["id"] in (c.get("children") or []))
    assert row["align"] == "center"  # level with Create new timetable, which has a margin of its own
    assert pick["label"] == "Branch: All" and [o["label"] for o in pick["options"]] == ["All branches", "CSE", "ECE"]
    assert pick["action"]["event"]["name"] == "home_branch" and pick["action"]["event"]["context"]["branch"] == pick["value"]
    one = turn(context, "home_branch", {"branch": "ECE"})
    assert listed(one) == [BOTH[1]] and menu(one)["label"] == "Branch: ECE" and "ECE" in one.parts[0].text
    assert [o["value"] for o in menu(one)["options"]] == ["all", "CSE", "ECE"]  # the other branches can still be picked
    assert listed(turn(context, "home_branch", {"branch": "all"})) == BOTH
    assert listed(turn(context, "home_branch", {"branch": None})) == BOTH
    assert agent_tools.show_timetables(context, "cse")["ok"]  # "show me the CSE timetables"
    assert listed(callbacks.draw_screen(context)) == [BOTH[0]]
    agent_tools.show_timetables(context)
    assert listed(callbacks.draw_screen(context)) == BOTH


def test_every_results_screen_has_its_buttons_on_top(screen_on, memory_docs):
    context = built()
    for action in ("step3_start", "step6_start", "step6_check", "step7_start", "step7_publish"):
        assert buttons_first(turn(context, action, {})), action
    assert buttons_first(say(Context(), "hi"))  # v1 is saved now: the list
