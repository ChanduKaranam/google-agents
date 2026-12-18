"""Offline checks for the enrollment flow. Run: .venv/bin/python test_certification_enroll.py"""
import json
import sys
from types import SimpleNamespace

from google.genai import types

from certification_agent import agent, enroll_flow, seed, ui
from certification_agent.store import MemoryStore

failed = []


def check(label, ok):
    print(("ok   " if ok else "FAIL ") + label)
    if not ok:
        failed.append(label)


def fresh():
    store = MemoryStore()
    seed.seed(store)
    return store, {}


def press(name, **context):
    return {"name": name, "context": context}


def comps(messages):
    return next(m["updateComponents"]["components"] for m in messages if "updateComponents" in m)


# --- store -------------------------------------------------------------------------------------------------------------
store, state = fresh()
check("catalogue has 6 paths", len(store.list_paths()) == 6)
check("enroll is new the first time", store.enroll("u1", "12") is True)
check("enroll again is a no-op", store.enroll("u1", "12") is False)
check("enrolled ids", store.enrolled_ids("u1") == {"12"})
check("progress starts empty", store.get_progress("u1", "12")["status"] == "not_started")
check("another user is not enrolled", store.enrolled_ids("u2") == set())
check("unenroll works", store.unenroll("u1", "12") is True and store.enrolled_ids("u1") == set())
check("unenroll twice is a no-op", store.unenroll("u1", "12") is False)
store.enroll("u1", "12")
check("re-enroll after unenroll", store.enrolled_ids("u1") == {"12"})

# --- screens -----------------------------------------------------------------------------------------------------------
store, state = fresh()
panel = ui.course_panel("courses-1", store.list_paths(), {"12"})
cs = comps(panel)
ids = [c["id"] for c in cs]
check("panel is JSON", bool(json.dumps(panel)))
check("panel ids are unique", len(ids) == len(set(ids)))
check("panel has a root Canvas", any(c["id"] == "root" and c["component"] == "Canvas" for c in cs))
tabs = next(c for c in cs if c["component"] == "Tabs")["tabs"]
check("Not enrolled tab is first (the default)", tabs[0]["title"] == "Not enrolled (5)" and tabs[1]["title"] == "Enrolled (1)")
byid = {c["id"]: c for c in cs}
open_t, mine_t = byid[tabs[0]["child"]], byid[tabs[1]["child"]]
check("not-enrolled table has the 5 other paths", open_t["component"] == "DataTable" and len(open_t["rows"]) == 5
      and "12" not in {r["id"] for r in open_t["rows"]})
check("enrolled table has only path 12", mine_t["component"] == "DataTable" and [r["id"] for r in mine_t["rows"]] == ["12"])
def acts(table):  # the row's own buttons (the "Google Skills" link column is checked separately)
    return [a for col in table["columns"] if col.get("field") == "act" for a in col["actions"]]
check("not-enrolled rows only offer Enroll", [a["label"] for a in acts(open_t)] == ["Enroll"])
check("enrolled rows offer Open and Unenroll", [a["label"] for a in acts(mine_t)] == ["Open", "Unenroll"])
check("row buttons carry the row id", all(a["action"]["event"]["context"]["path_id"] == "$row.id"
                                         for a in acts(open_t) + acts(mine_t)))
check("no Status column any more", all(c["field"] != "status" for t in (open_t, mine_t) for c in t["columns"]))
check("summary counts both", any(c.get("text") == "1 enrolled \u00b7 5 not enrolled" for c in cs))
check("panel messages are v0.9 with the catalog", panel[0]["version"] == "v0.9" and panel[0]["createSurface"]["catalogId"] == ui.CATALOG)

empty = comps(ui.course_panel("c-2", store.list_paths(), set()))
et = next(c for c in empty if c["component"] == "Tabs")["tabs"]
eb = {c["id"]: c for c in empty}
check("nobody enrolled: Enrolled tab says so in words", eb[et[1]["child"]]["component"] == "MaterialText"
      and "not enrolled in anything" in eb[et[1]["child"]]["text"])
full = comps(ui.course_panel("c-3", store.list_paths(), {p["id"] for p in store.list_paths()}))
ft = next(c for c in full if c["component"] == "Tabs")["tabs"]
fb = {c["id"]: c for c in full}
check("everything enrolled: Not enrolled tab says so in words", fb[ft[0]["child"]]["component"] == "MaterialText"
      and "every certification" in fb[ft[0]["child"]]["text"])
check("note is shown above the tabs", "Saved." in json.dumps(ui.course_panel("c-4", store.list_paths(), set(), "Saved.")))

btn = ui.buttons("c-1", "Sure?", [("Yes", "confirm", {"step": 1}), ("Cancel", "cancel", {})])
bs = comps(btn)
check("buttons screen has a root MaterialColumn", any(c["id"] == "root" and c["component"] == "MaterialColumn" for c in bs))
row = next(c for c in bs if c["component"] == "MaterialRow")
check("buttons sit side by side in one Row", row["children"] == ["c-1-b1", "c-1-b2"] and row["style"]["gap"] == "12px")
check("text sits above the row", next(c for c in bs if c["id"] == "root")["children"] == ["c-1-text", "c-1-row"])
nt = comps(ui.buttons("n-1", "", [("A", "a", {}), ("B", "b", {})]))
check("no text: the Row alone is shown", next(c for c in nt if c["id"] == "root")["children"] == ["n-1-row"])
check("first button is filled, the next outlined", next(c for c in bs if c["id"] == "c-1-b1")["appearance"] == "filled"
      and next(c for c in bs if c["id"] == "c-1-b2")["appearance"] == "outlined")
check("a button sends its label as the prompt", next(c for c in bs if c["id"] == "c-1-b1")["action"]["event"]["context"] == {"step": 1, "prompt": "Yes"})

# --- a press travels as a blob and comes back --------------------------------------------------------------------------
parts = ui.a2ui_parts([{"version": "v0.9", "action": {"name": "enroll", "context": {"path_id": "12"}}}])
check("a2ui part is flagged", ui.is_action_part(parts[0]))
sent = types.Part(inline_data=types.Blob(mime_type="text/plain", data=(
    b'<a2a_datapart_json>{"version":"v0.9","action":{"name":"enroll","context":{"path_id":"12"}}}</a2a_datapart_json>')))
check("user_action reads a v0.9 press", ui.user_action([sent]) == {"name": "enroll", "context": {"path_id": "12"}})
check("user_action ignores plain text", ui.user_action([types.Part(text="hi")]) is None)
check("user_action survives bad JSON", ui.user_action([types.Part(inline_data=types.Blob(
    mime_type="text/plain", data=b"<a2a_datapart_json>{oops</a2a_datapart_json>"))]) is None)

# --- the two confirmations ---------------------------------------------------------------------------------------------
store, state = fresh()
text, msgs = enroll_flow.handle_action(state, store, "u1", press("enroll", path_id="12"))
check("first confirmation is a card with the certification", text == "" and "Enroll in this certification?" in json.dumps(msgs)
      and "Professional Cloud Architect" in json.dumps(msgs) and "Yes" in json.dumps(msgs))
check("nothing saved after the first screen", store.enrolled_ids("u1") == set())
text, msgs = enroll_flow.handle_action(state, store, "u1", press("confirm", step=1))
check("second confirmation is a card that asks again", text == "" and "Please confirm" in json.dumps(msgs) and "Yes, enroll" in json.dumps(msgs))
check("still nothing saved after one yes", store.enrolled_ids("u1") == set())
text, msgs = enroll_flow.handle_action(state, store, "u1", press("confirm", step=2))
check("saved after the second yes", store.enrolled_ids("u1") == {"12"})
check("success is shown in a card and the panel refreshed", "Enrolled in Professional Cloud" in json.dumps(msgs)
      and sum("createSurface" in m for m in msgs) == 2 and "You are enrolled in" in json.dumps(msgs))
check("pending is cleared", state["pending"] is None)

text, _ = enroll_flow.handle_action(state, store, "u1", press("enroll", path_id="12"))
check("already enrolled is said", "already enrolled" in text and not state.get("pending"))

enroll_flow.handle_action(state, store, "u1", press("unenroll", path_id="12"))
enroll_flow.handle_action(state, store, "u1", press("confirm", step=1))
check("unenroll also waits for the second yes", store.enrolled_ids("u1") == {"12"})
enroll_flow.handle_action(state, store, "u1", press("confirm", step=2))
check("unenrolled after the second yes", store.enrolled_ids("u1") == set())

text, _ = enroll_flow.handle_action(state, store, "u1", press("unenroll", path_id="12"))
check("unenroll when not enrolled is said", "not enrolled" in text)

# cancel, stale and invalid presses
enroll_flow.handle_action(state, store, "u1", press("enroll", path_id="16"))
text, _ = enroll_flow.handle_action(state, store, "u1", press("cancel"))
check("cancel changes nothing", "Cancelled" in text and store.enrolled_ids("u1") == set() and state["pending"] is None)

text, _ = enroll_flow.handle_action(state, store, "u1", press("confirm", step=2))
check("a confirm with nothing pending does nothing", "expired" in text and store.enrolled_ids("u1") == set())

enroll_flow.handle_action(state, store, "u1", press("enroll", path_id="16"))
text, _ = enroll_flow.handle_action(state, store, "u1", press("confirm", step=2))
check("a step-2 press cannot skip step 1", "expired" in text and store.enrolled_ids("u1") == set())

text, _ = enroll_flow.handle_action(state, store, "u1", press("enroll", path_id="999"))
check("an unknown path is refused", "could not find" in text and store.enrolled_ids("u1") == set())
text, _ = enroll_flow.handle_action(state, store, "u1", press("enroll", path_id="$row.id"))
check("an unreplaced placeholder is refused", "could not find" in text)
check("a press that is not ours is passed on", enroll_flow.handle_action(state, store, "u1", press("say")) is None)

# users do not see each other's enrollments
store, state = fresh()
store.enroll("a", "12")
check("enrollments are per user", store.enrolled_ids("b") == set())

# --- start of a chat ---------------------------------------------------------------------------------------------------
store, state = fresh()
text, msgs = enroll_flow.start(state, store, "u1")
check("new student goes straight to the list", "not enrolled" in text and "Canvas" in json.dumps(msgs))
store.enroll("u1", "12")
text, msgs = enroll_flow.start(state, store, "u1")
check("enrolled student is asked what to do", "What would you like to do" in text and "continue" in json.dumps(msgs))
text, _ = enroll_flow.handle_action(state, store, "u1", press("continue"))
check("continue lists enrolled courses", "Professional Cloud Architect" in text)
s1 = enroll_flow.courses_screen(state, store, "u1", new_tab=True)[0]["createSurface"]["surfaceId"]
s2 = enroll_flow.courses_screen(state, store, "u1")[0]["createSurface"]["surfaceId"]
s3 = enroll_flow.courses_screen(state, store, "u1", new_tab=True)[0]["createSurface"]["surfaceId"]
check("a refresh reuses the open panel's id (updates in place)", s1 == s2)
check("asking again in the chat gets a new tab", s3 != s1)

# the panel updates in place while the student clicks through enroll
store, state = fresh()
_, first = enroll_flow.handle_action(state, store, "u1", press("show_courses"))
panel_id = first[0]["createSurface"]["surfaceId"]
enroll_flow.handle_action(state, store, "u1", press("enroll", path_id="12"))
enroll_flow.handle_action(state, store, "u1", press("confirm", step=1))
_, done = enroll_flow.handle_action(state, store, "u1", press("confirm", step=2))
check("enrolling redraws the SAME panel", [m["createSurface"]["surfaceId"] for m in done if "createSurface" in m][-1] == panel_id)
check("the result card is its own surface", done[0]["createSurface"]["surfaceId"].startswith("done-"))
_, cancelled = enroll_flow.handle_action(state, store, "u1", press("cancel"))
check("cancel redraws the SAME panel", cancelled[0]["createSurface"]["surfaceId"] == panel_id)

# a sentence is never sent twice: chat text OR inside the card, not both
store, state = fresh()
text, msgs = enroll_flow.handle_action(state, store, "u9", press("enroll", path_id="12"))
check("confirmation sends no chat text beside the card", text == "")
text, msgs = enroll_flow.handle_action(state, store, "u9", press("confirm", step=1))
check("second confirmation sends no chat text beside the card", text == "")
store.enroll("u9", "12")
text, msgs = enroll_flow.start(state, store, "u9")
check("welcome text is not repeated in the card", text and text not in json.dumps(msgs))
check("buttons screen with no text has only buttons", not any(c["component"] == "MaterialText" and c["id"].endswith("-text")
      for c in comps(ui.buttons("z-1", "", [("A", "a", {})]))))
check("surface ids differ between draws", enroll_flow.next_surface(state, "x") != enroll_flow.next_surface(state, "x"))

# --- the agent's callbacks -----------------------------------------------------------------------------------------------
agent.get_store = lambda: store
sent16 = types.Part(inline_data=types.Blob(mime_type="text/plain", data=(
    b'<a2a_datapart_json>{"version":"v0.9","action":{"name":"enroll","context":{"path_id":"16"}}}</a2a_datapart_json>')))
ctx = SimpleNamespace(state={}, user_id="u1", user_content=types.Content(role="user", parts=[sent16]))
reply = agent.handle_click(ctx)
check("handle_click answers a press without the model", reply is not None and reply.role == "model")
check("reply carries the card as a screen part", any(ui.is_action_part(p) for p in reply.parts))
ctx2 = SimpleNamespace(state={}, user_id="u1", user_content=types.Content(role="user", parts=[types.Part(text="hello")]))
check("typed text goes to the model", agent.handle_click(ctx2) is None)
ctx3 = SimpleNamespace(state={"draw": [{"version": "v0.9", "createSurface": {"surfaceId": "s", "catalogId": "c"}}]})
drawn = agent.draw_screen(ctx3)
check("draw_screen sends a queued screen once", drawn is not None and ctx3.state["draw"] is None and agent.draw_screen(ctx3) is None)

req = SimpleNamespace(contents=[
    types.Content(role="user", parts=[types.Part(text=ui.ACTION_PLACEHOLDER), sent]),
    types.Content(role="model", parts=ui.a2ui_parts([{"version": "v0.9"}]) + [types.Part(text="Here you go")]),
    types.Content(role="user", parts=[types.Part(text="what now?")])])
agent.hide_screens(None, req)
flat = [p for c in req.contents for p in c.parts]
check("model never sees screens or press words", not any(ui.is_action_part(p) for p in flat)
      and not any(p.text == ui.ACTION_PLACEHOLDER for p in flat))
check("model still sees the words", [p.text for p in flat] == ["Here you go", "what now?"])

check("agent has six tools", [t.__name__ for t in agent.root_agent.tools] == ["start", "show_courses", "my_enrollments", "my_progress", "course_info", "course_search"])
check("agent uses flash-lite", agent.root_agent.model.model == "gemini-3.5-flash-lite")


# --- open a certification and see its progress ------------------------------------------------------------------------------
from certification_agent import progress as prog

def with_courses():
    st = MemoryStore()
    seed.seed(st)
    st.save_path({**st.get_path("12"), "courses": [{"id": "21", "name": "A Tour of Google Cloud Hands-on Labs"},
                                                   {"id": "35", "name": "Introduction to Compute Engine"}], "activities": 2})
    st.save_path({**st.get_path("16"), "courses": [{"id": "5", "name": "Data Basics"}], "activities": 1})
    return st, {}

store, state = with_courses()
store.enroll("u1", "12")
text, msgs = enroll_flow.handle_action(state, store, "u1", press("open", path_id="12"))
cs = comps(msgs)
table = next(c for c in cs if c["component"] == "DataTable")
check("open shows the certification's courses", "Professional Cloud Architect" in text and len(table["rows"]) == 2)
check("open remembers which certification is open", state["open_path"] == "12")
check("detail rows start not started", [r["status"] for r in table["rows"]] == ["Not started", "Not started"]
      and [r["percent"] for r in table["rows"]] == ["—", "—"])
check("detail has a root Canvas titled with the certification", next(c for c in cs if c["id"] == "root")["cardTitle"].startswith("Professional Cloud"))
labels = {c["id"]: c.get("text") or c.get("label") for c in cs}
check("detail has Update progress and Back buttons", "Update progress" in labels.values() and "Back" in labels.values())
check("detail shows the count and percent as pills", "0 of 2 completed" in labels.values() and "0%" in labels.values())
check("detail title is the certification name", any(c.get("usageHint") == "h2" and c["text"].startswith("Professional Cloud") for c in cs))
check("detail uses the timetable margins", next(c for c in cs if c["id"].endswith("-col"))["style"] == ui.PAD)
ids = [c["id"] for c in cs]
check("detail ids are unique", len(ids) == len(set(ids)))

panel_before = state["panel_id"]
text, msgs = enroll_flow.handle_action(state, store, "u1", press("back"))
check("back returns to the list in the SAME tab", msgs[0]["createSurface"]["surfaceId"] == panel_before and "Tabs" in json.dumps(msgs))
check("back clears the open certification", state["open_path"] is None and text == "")
text, msgs = enroll_flow.handle_action(state, store, "u1", press("open", path_id="12"))
check("open reuses the same tab", msgs[0]["createSurface"]["surfaceId"] == panel_before)

text, msgs = enroll_flow.handle_action(state, store, "u1", press("open", path_id="16"))
check("a certification you are not in does not open", "not enrolled" in text and state["open_path"] == "12")
text, _ = enroll_flow.handle_action(state, store, "u1", press("open", path_id="999"))
check("an unknown path does not open", "not enrolled" in text)
text, msgs = enroll_flow.handle_action(state, store, "u1", press("update_help"))
check("update help explains the screenshot", "screenshot" in text and msgs == [])

# progress shows once saved
rec = store.get_progress("u1", "12")
new, _, _ = prog.apply_updates(rec, store.get_path("12"), {"21": 100, "35": 42}, "screenshot", "2026-12-17")
store.save_progress(new)
_, msgs = enroll_flow.handle_action(state, store, "u1", press("open", path_id="12"))
rows = next(c for c in comps(msgs) if c["component"] == "DataTable")["rows"]
check("saved progress is shown", rows[0]["status"] == "✅ Completed" and rows[1]["percent"] == "42%")
check("source and date are shown", rows[1]["source"] == "Student-shown · 17 Dec" and rows[0]["source"].startswith("Student-shown"))
texts = [c.get("text") for c in comps(msgs)]
check("pills show 1 of 2, 50% and 1 in progress", "1 of 2 completed" in texts and "50%" in texts and "1 in progress" in texts)

# continue
store, state = with_courses()
store.enroll("u1", "12")
text, msgs = enroll_flow.handle_action(state, store, "u1", press("continue"))
check("continue with one certification opens it", "Professional Cloud Architect" in text and state["open_path"] == "12"
      and any(c["component"] == "DataTable" for c in comps(msgs)))
store.enroll("u1", "16")
text, msgs = enroll_flow.handle_action(state, store, "u1", press("continue"))
bs2 = comps(msgs)
btns = [c for c in bs2 if c["component"] == "MaterialButton"]
check("continue with several asks which", text == "" and "Which certification" in json.dumps(msgs) and len(btns) == 2)
check("each choice opens its certification", sorted(b["action"]["event"]["context"]["path_id"] for b in btns) == ["12", "16"]
      and all(b["action"]["event"]["name"] == "open" for b in btns))
check("long choices are stacked, not side by side", next(c for c in bs2 if c["id"].endswith("-row"))["component"] == "MaterialColumn")

# the agent's progress tool
store, state = with_courses()
agent.get_store = lambda: store
tc = SimpleNamespace(state=state, user_id="u1")
check("progress tool: not enrolled says so", "not enrolled" in agent.my_progress(tc)["say"])
store.enroll("u1", "12")
out = agent.my_progress(tc)
check("progress tool: one enrollment is used without asking", "0 of 2 courses completed" in out["say"] and state["draw"])
check("progress tool: opens a fresh tab for a chat request", state["draw"][0]["createSurface"]["surfaceId"].startswith("courses-"))
store.enroll("u1", "16")
state.pop("open_path", None)
check("progress tool: several enrollments and none open asks which", "Which one" in agent.my_progress(tc)["say"])
check("progress tool: the named certification is shown", "Professional Data Engineer" in agent.my_progress(tc, "16")["say"])
check("progress tool: a certification not enrolled is refused", "not enrolled" in agent.my_progress(tc, "17")["say"])


# --- the question card and the panel spacing ----------------------------------------------------------------------------------------
qc = ui.question_card("q-1", "Heading", "Title", "Detail", [("Yes", "confirm", {"step": 1}), ("Cancel", "cancel", {})])
qcs = qc[1]["updateComponents"]["components"]
check("question card root is an outlined MaterialCard", next(c for c in qcs if c["id"] == "root")["component"] == "MaterialCard"
      and next(c for c in qcs if c["id"] == "root")["appearance"] == "outlined")
check("question card has heading, title, detail", [c.get("usageHint") for c in qcs if c["id"] in ("q-1-head", "q-1-title")] == ["caption", "h4"]
      and any(c["id"] == "q-1-detail" for c in qcs))
check("question card: divider then side-by-side buttons", any(c["component"] == "MaterialDivider" for c in qcs)
      and next(c for c in qcs if c["id"] == "q-1-row")["component"] == "MaterialRow")
check("question card ids are unique and all children exist", len({c["id"] for c in qcs}) == len(qcs) and all(
    k in {c["id"] for c in qcs} for c in qcs for k in (c.get("children") or []) + ([c["child"]] if c.get("child") else [])))
res = ui.question_card("r-1", "Done", "Enrolled", "ok")[1]["updateComponents"]["components"]
check("a result card has no buttons", not any(c["component"] in ("MaterialButton", "MaterialDivider") for c in res))
st, _ = fresh()
pn = ui.course_panel("c-1", st.list_paths(), {"12"})[1]["updateComponents"]["components"]
check("panel: summary is an h2 and the column has the timetable margins", next(c for c in pn if c["id"] == "c-1-sum")["usageHint"] == "h2"
      and next(c for c in pn if c["id"] == "c-1-col")["style"] == ui.PAD and next(c for c in pn if c["id"] == "c-1-col")["component"] == "MaterialColumn")
check("panel: status line is a pill", any(c["id"] == "c-5-note" and c["style"]["borderRadius"] == "999px"
      for c in ui.course_panel("c-5", st.list_paths(), set(), "Saved.")[1]["updateComponents"]["components"]))
check("panel: in-progress pill is amber", any(c.get("style", {}).get("backgroundColor") == ui.PILLS["warn"][0]
      for c in ui.progress_panel("p-1", {"id": "1", "name": "X"}, [{"n": 1, "id": "1", "name": "a", "status": "in_progress", "percent": 40, "source": "screenshot", "as_of": "2026-12-17"}], "s")[1]["updateComponents"]["components"]))
check("panel: every child exists", all(k in {c["id"] for c in pn} for c in pn for k in (c.get("children") or []) + ([c["child"]] if c.get("child") else [])))


# --- links to Google Skills ----------------------------------------------------------------------------------------------------------
st, _ = fresh()
lp = ui.course_panel("l-1", st.list_paths(), {"12"})[1]["updateComponents"]["components"]
tables = [c for c in lp if c["component"] == "DataTable"]
check("every certification row can open its page", all(any(col.get("actions") and col["actions"][0]["action"].get("functionCall", {}).get("call") == "openUrl"
      for col in t["columns"]) for t in tables) and all(r["url"].startswith("https://") and r["url"].endswith("/paths/" + r["id"]) for t in tables for r in t["rows"]))
demo = {"id": "4741", "name": "X", "url": "https://partner.skills.google/paths/4741"}
pp = ui.progress_panel("l-2", demo, [{"n": 1, "id": "1568", "name": "a", "status": "not_started", "percent": 0, "source": "none", "as_of": None}], "s")[1]["updateComponents"]["components"]
go = next(c for c in pp if c["id"] == "l-2-go")
check("the certification has an Open on Google Skills button", go["label"] == "Open on Google Skills"
      and go["action"] == {"functionCall": {"call": "openUrl", "args": {"url": demo["url"]}}})
check("each course row links to its own page", next(c for c in pp if c["component"] == "DataTable")["rows"][0]["url"]
      == "https://partner.skills.google/paths/4741/course_templates/1568")

card = json.load(open("certification_agent/agent_card.json"))
check("card announces v0.9 only", [e["uri"] for e in card["capabilities"]["extensions"]] == [ui.EXTENSION])

if failed:
    print(f"\n{len(failed)} FAILED")
    sys.exit(1)
print("\nall checks passed")
