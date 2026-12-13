"""Screens in the chat (A2UI v0.9): the side-panel table and row form, the buttons, and the way back from a press."""
import json
from types import SimpleNamespace as NS

import pytest

from timetable_builder.engine.data.doubts import open_doubts
from timetable_builder.ui import screens
from timetable_builder.ui import sheet_page

from support.data import full_data


@pytest.fixture
def data():
    d = full_data()
    d["faculty"][0]["name"] = None  # a must-fix problem on faculty row 1
    return d


def page_of(data):
    return sheet_page.page_data(data, open_doubts(data, {}))


def test_the_sheet_shows_every_row_and_marks_the_problem_cell_red(data):
    page = page_of(data)
    faculty = next(s for s in page["sheets"] if s["key"] == "faculty")
    assert len(faculty["rows"]) == len(data["faculty"]) and faculty["red"] >= 1
    first = faculty["rows"][0]
    assert first["marks"]["name"][0] == "red" and "MUST FIX" in first["marks"]["name"][1] and first["remark"]
    assert faculty["rows"][1]["cells"]["name"] == data["faculty"][1]["name"]
    assert any(c["key"] == "name" and c["needed"] for c in faculty["cols"])


def test_an_empty_labs_sheet_is_left_out(data):
    data["labs"] = []
    assert "labs" not in [s["key"] for s in page_of(data)["sheets"]]


def test_saving_keeps_types_and_changes_only_what_was_edited(data):
    row = data["faculty"][1]
    edits = {2: {"name": "Dr. New Name", "theory_hours": "7", "theory_subjects": "AA1, BB2", "department": str(row["department"])},
             99: {"name": "nobody"}, 1: {"not_a_column": "x"}}
    rows, changed = screens.save_edits(data, "faculty", edits)
    assert changed == 3
    assert rows[1]["name"] == "Dr. New Name" and rows[1]["theory_hours"] == 7
    assert rows[1]["theory_subjects"] == (["AA1", "BB2"] if isinstance(row["theory_subjects"], list) else "AA1, BB2")
    assert data["faculty"][1]["name"] == row["name"]


def test_a_cleared_cell_becomes_blank(data):
    rows, changed = screens.save_edits(data, "faculty", {2: {"name": "  "}})
    assert changed == 1 and rows[1]["name"] is None


def _ids_ok(messages):
    update = next(m["updateComponents"] for m in messages if "updateComponents" in m)
    assert all(m["version"] == "v0.9" for m in messages)
    create = next(m["createSurface"] for m in messages if "createSurface" in m)
    assert create["surfaceId"] == update["surfaceId"] and create["catalogId"] == screens.CATALOG
    comps = {c["id"]: c for c in update["components"]}
    assert len(comps) == len(update["components"]) and "root" in comps
    for c in comps.values():
        for ref in ([c["child"]] if "child" in c else []) + list(c.get("children") or []):
            assert ref in comps
    json.dumps(messages)
    return comps


def test_choice_buttons_send_their_words_without_the_marks():
    comps = _ids_ok(screens.choice_buttons("choices-1", ["Approve the data *(suggested)*", "Show me the **checklist** again"]))
    sent = [c["action"]["event"]["context"]["text"] for c in comps.values() if c["component"] == "Button"]
    assert sent == ["Approve the data", "Show me the checklist again"]


def blob(payload):
    return NS(text=None, inline_data=NS(mime_type="text/plain", data=b"<a2a_datapart_json>" + json.dumps(payload).encode() + b"</a2a_datapart_json>"))


@pytest.mark.parametrize("payload", [
    {"data": {"version": "v0.9", "action": {"name": "save_data", "context": {"edits": "{}"}}}, "kind": "data"},
    {"data": {"version": "v0.9", "action": {"name": "save_data", "data": {"edits": "{}"}}}, "kind": "data"},
    {"data": {"userAction": {"name": "save_data", "context": {"edits": "{}"}}}, "kind": "data"},
])
def test_an_action_is_read_in_each_shape(payload):
    parts = [NS(text="User action triggered.", inline_data=None), blob(payload)]
    assert screens.user_action(parts) == {"name": "save_data", "context": {"edits": "{}"}}
    assert screens.is_action_part(parts[1]) and not screens.is_action_part(parts[0])


def test_a_csv_file_is_not_an_action():
    assert screens.user_action([NS(text=None, inline_data=NS(mime_type="text/csv", data=b"a,b"))]) is None


def test_an_action_passed_on_as_text_is_read():
    assert sheet_page.flat_action("Selected: save_data; edits=abc_-1; changes=2") == {"name": "save_data", "context": {"edits": "abc_-1", "changes": "2"}}
    assert sheet_page.flat_action("Selected: say; text=Show me the checklist") == {"name": "say", "context": {"text": "Show me the checklist"}}
    assert sheet_page.flat_action("please save this") is None


def _tabs_and_tables(comps):
    tabs = next(c for c in comps.values() if c["component"] == "Tabs")["tabs"]
    return tabs, [comps[t["child"]] for t in tabs]


def test_the_side_panel_is_a_copy_of_the_excel_file_with_every_row_marks_and_remarks(data):
    page = sheet_page.page_data(data, open_doubts(data, {}), every_column=True)
    comps = _ids_ok(screens.data_panel("sheet-1", page, note="Saved 1"))
    assert comps["root"]["component"] == "Canvas" and comps["root"]["autoOpen"] is True
    assert not any(c["component"].startswith("IFrame") for c in comps.values())
    tabs, tables = _tabs_and_tables(comps)
    assert [t["title"].split(" (")[0].split(" ✅")[0] for t in tabs] == [s["title"] for s in page["sheets"]]
    faculty = tables[0]
    headers = [c["header"] for c in faculty["columns"]]
    keys = [k for k, _ in screens.SHEETS["faculty"]]
    assert headers[0] == "Row" and headers[-1].startswith("Remark") and len(headers) == len(keys) + 2 and headers[2] == "Name *"
    assert [r["n"] for r in faculty["rows"]] == [str(n + 3) for n in range(len(data["faculty"]))]  # every row, in file order
    first = faculty["rows"][0]
    assert first["name"] == "🟥 missing" and first["remark"]
    assert faculty["rows"][1]["name"] == data["faculty"][1]["name"]  # unmarked cells as they are
    assert not any(c.get("actions") for c in faculty["columns"])  # view only for now
    edit = next(c for c in _tabs_and_tables(_ids_ok(screens.data_panel("s", page, editable=True)))[1][0]["columns"] if c.get("actions"))
    assert edit["actions"][0]["action"]["event"]["name"] == "edit_row"


def test_the_row_form_has_a_labelled_box_per_column_the_problem_and_save_sends_every_box(data):
    page = page_of(data)
    sheet = page["sheets"][0]
    row = sheet["rows"][0]
    messages = screens.edit_form("row-2", sheet, row)
    comps = _ids_ok(messages)
    boxes = [c for c in comps.values() if c["component"] == "MaterialInput"]
    assert len(boxes) == len(sheet["cols"]) and all(b["value"]["path"].startswith("/form/") for b in boxes)
    assert any("Must fix" in str(c.get("text")) for c in comps.values())
    save = next(c for c in comps.values() if c["component"] == "Button" and c["action"]["event"]["name"] == "save_row")
    context = save["action"]["event"]["context"]
    assert context["sheet"] == sheet["key"] and context["row"] == "3" and len([k for k in context if k.startswith("f_")]) == len(boxes)
    model = next(m["updateDataModel"] for m in messages if "updateDataModel" in m)
    assert model["value"]["form"]["name"] == row["cells"]["name"]


def test_form_values_come_back_by_column():
    assert screens.form_values({"sheet": "faculty", "row": "1", "f_name": "A", "f_theory_hours": 4, "f_x": None}) == \
        {"name": "A", "theory_hours": "4", "x": ""}



def test_a_timetable_panel_keeps_its_title_with_or_without_table_headings():
    from timetable_builder.ui import screens
    table = {"columns": [{"header": "A", "field": "a"}], "rows": [{"a": "1"}]}
    for given in (table, [table], [{**table, "title": "Heading"}, table]):
        messages = screens.timetable_panel("s1", [], "Step 4 · Subjects", "head", [], current=4, table=given)
        roots = [c for m in messages for c in (m.get("updateComponents") or {}).get("components") or [] if c["id"] == "root"]
        assert [r["cardTitle"] for r in roots] == ["Step 4 · Subjects"]
