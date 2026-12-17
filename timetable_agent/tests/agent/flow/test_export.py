"""Export to Excel: a whole semester from the list of saved timetables (a tab for each branch, its sections one under another),
and the open timetable from step 7."""
import io

import openpyxl
import pytest

pytest.importorskip("google.adk")

from support.agent import Context, a2ui_messages  # noqa: E402
from support.flow import comps_of, resolve, model_of, turn  # noqa: E402
from flow.test_step7 import TERM, built, buttons, imported, texts  # noqa: E402

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def sheet_of(answer):
    """(the workbook in the reply, its file name), or (None, None) when the reply has no file."""
    for p in answer.parts:
        if p.inline_data is not None and p.inline_data.mime_type == XLSX:
            return openpyxl.load_workbook(io.BytesIO(p.inline_data.data)), p.inline_data.display_name
    return None, None


def words(ws):
    return [str(c.value) for row in ws.iter_rows() for c in row if c.value is not None]


def two_semesters(docs):
    """imported(): year 1 semester 1 of CSE and ECE, and a year 2 semester 3 CSE section, in published v3."""
    section = imported(docs)
    base = f"{TERM}/3"
    docs.set(f"{base}/periodGrids/second-year", {"years": [2], "days": ["MON", "TUE", "WED", "THU", "FRI"],
                                                 "periods": [{"no": 1, "start": "09:00", "end": "10:00"}, {"no": 2, "start": "10:00", "end": "11:00"}]})
    docs.set(f"{base}/sections/2CSE01", {**section, "year": 2, "semester": 3, "periodGridId": "second-year", "cycle": "",
                                         "classes": [{"day": "MON", "periods": [1], "start": "09:00", "end": "10:00", "subjectId": "MAT", "rooms": [{"batch": "", "roomId": "B101"}]}],
                                         "teaching": [{"subjectId": "MAT", "batch": "", "facultyId": "F1"}]})


def bar(answer):
    """The export bar of the list: {"semester": (options, shown), "status": ..., "branch": ...} and the button's action."""
    comps = {c["id"]: c for c in comps_of(a2ui_messages(answer))}
    model = model_of(a2ui_messages(answer))
    out = {}
    for key in ("semester", "status", "branch"):
        c = comps[next(i for i in comps if i.endswith(f"-x{key}"))]
        out[key] = ([o["value"] for o in c["options"]], resolve(model, c["value"]["path"]))
    button = next(c for c in comps.values() if c["component"] == "Button" and c["action"]["event"]["name"] == "home_export")
    return out, button["action"]["event"]["context"]


def test_the_list_has_an_export_bar_with_a_semester_a_version_and_a_branch(screen_on, memory_docs):
    two_semesters(memory_docs)
    context = Context(says="hi")
    answer = turn(context, "home_list", {})
    shown, send = bar(answer)
    assert shown["semester"] == (["2026-27|1", "2026-27|3"], "2026-27|1")
    assert shown["status"][0] == ["published", "draft"] and shown["status"][1] == "published"
    assert shown["branch"] == (["all", "CSE", "ECE"], "all")
    assert "Export" in texts(answer) and "Export to Excel" not in texts(answer)  # a short label that fits one line, in the main colour
    comps = {c["id"]: c for c in comps_of(a2ui_messages(answer))}
    assert next(c for c in comps.values() if c["component"] == "Button" and c["action"]["event"]["name"] == "home_export")["variant"] == "primary"
    row = next(c for c in comps.values() if c["id"].endswith("-xrow"))  # boxes and button start at the same top: the button's own space above puts it level with the boxes
    assert row["align"] == "start" and row["children"][-1] == next(i for i in comps if i.endswith("-export")) and "style" not in comps[row["children"][-1]]
    assert set(send) >= {"semester", "status", "branch"} and all("path" in v for k, v in send.items() if k in ("semester", "status", "branch"))


def test_a_semester_is_one_file_with_a_tab_for_each_branch_and_every_section(screen_on, memory_docs):
    two_semesters(memory_docs)
    context = Context(says="hi")
    book, name = sheet_of(turn(context, "home_export", {"semester": "2026-27|1", "status": "published", "branch": "all"}))
    assert book.sheetnames == ["CSE", "ECE"] and "Sem 1" in name and "Published v3" in name and "2026-27" in name and name.endswith(".xlsx")
    cse = words(book["CSE"])
    assert "Section : 1CSE01" in cse and "Semester : I" in cse and "Class Advisor : Sample One" in cse and "Academic Year : 2026-27" in cse
    assert "A901" in " ".join(cse) and "Section : 2CSE01" not in cse  # another semester is another file
    assert "Section : 1ECE01" in words(book["ECE"]) and "Section : 1CSE01" not in words(book["ECE"])


def test_another_semester_has_its_own_years_sections_and_times(screen_on, memory_docs):
    two_semesters(memory_docs)
    context = Context(says="hi")
    book, name = sheet_of(turn(context, "home_export", {"semester": "2026-27|3", "status": "published", "branch": "all"}))
    assert book.sheetnames == ["CSE"] and "Section : 2CSE01" in words(book["CSE"]) and "Semester : III" in words(book["CSE"])
    assert "9.00 - 10.00" in words(book["CSE"]) and "Sem 3" in name


def test_one_branch_can_be_picked(screen_on, memory_docs):
    two_semesters(memory_docs)
    context = Context(says="hi")
    book, name = sheet_of(turn(context, "home_export", {"semester": "2026-27|1", "status": "published", "branch": "ECE"}))
    assert book.sheetnames == ["ECE"] and "ECE" in name


def test_the_draft_is_the_whole_term_and_the_published_one_stays_apart(screen_on, memory_docs):
    two_semesters(memory_docs)
    context = Context(says="hi")
    none = turn(context, "home_export", {"semester": "2026-27|1", "status": "draft", "branch": "all"})
    assert sheet_of(none) == (None, None) and "no draft" in none.parts[0].text.lower() and "Published" in none.parts[0].text
    # a draft made from the published one: only CSE changed, ECE comes with it unchanged
    memory_docs.set(f"{TERM}/4", {"status": "draft", "source": "agent"})
    for kind in ("subjects", "faculty", "periodGrids", "rooms"):
        for key, doc in memory_docs.list(f"{TERM}/3/{kind}"):
            memory_docs.set(f"{TERM}/4/{kind}/{key}", doc)
    for key, doc in memory_docs.list(f"{TERM}/3/sections"):
        memory_docs.set(f"{TERM}/4/sections/{key}", doc)
    book, name = sheet_of(turn(context, "home_export", {"semester": "2026-27|1", "status": "draft", "branch": "all"}))
    assert book.sheetnames == ["CSE", "ECE"] and "Draft v4" in name
    assert "Published v3" in sheet_of(turn(context, "home_export", {"semester": "2026-27|1", "status": "published", "branch": "all"}))[1]


def test_a_branch_or_semester_that_is_not_there_says_so_and_makes_no_file(screen_on, memory_docs):
    two_semesters(memory_docs)
    context = Context(says="hi")
    for values in ({"semester": "2026-27|1", "status": "published", "branch": "MECH"}, {"semester": "2030-31|1", "status": "published", "branch": "all"},
                   {"semester": "nonsense", "status": "published", "branch": "all"}, {"semester": "2026-27|1", "status": "other", "branch": "all"}):
        answer = turn(context, "home_export", values)
        assert sheet_of(answer) == (None, None) and answer.parts[0].text.startswith("❌"), values


def test_exporting_from_the_list_never_changes_the_timetable_open_in_the_chat(screen_on, memory_docs):
    two_semesters(memory_docs)
    context = built("CSE")
    before = {k: context.state.get(k) for k in ("scope", "flow_timetable", "teacher_timetable", "version", "step")}
    assert sheet_of(turn(context, "home_export", {"semester": "2026-27|1", "status": "published", "branch": "all"}))[0] is not None
    assert {k: context.state.get(k) for k in before} == before


def test_the_open_timetable_exports_only_itself_and_says_when_it_is_not_saved(screen_on, memory_docs):
    context = built("CSE")
    answer = turn(context, "step7_export", {})
    book, name = sheet_of(answer)
    assert book.sheetnames == ["CSE"] and "Section : 1CSE01" in words(book["CSE"]) and "not saved" in name.lower() and "not saved" in answer.parts[0].text.lower()
    turn(context, "step7_save", {})
    saved, saved_name = sheet_of(turn(context, "step7_export", {}))
    assert "not saved" not in saved_name.lower() and "Draft v1" in saved_name and saved.sheetnames == ["CSE"]


def test_step_7_has_an_export_button(screen_on, memory_docs):
    context = built("CSE")
    assert "step7_export" in buttons(turn(context, "step7_start", {}))


def test_the_published_version_is_exported_whole_even_when_the_draft_holds_fewer_branches(screen_on, memory_docs):
    two_semesters(memory_docs)
    memory_docs.set(f"{TERM}/4", {"status": "draft", "source": "agent"})
    for kind in ("subjects", "faculty", "periodGrids", "rooms"):
        for key, doc in memory_docs.list(f"{TERM}/3/{kind}"):
            memory_docs.set(f"{TERM}/4/{kind}/{key}", doc)
    memory_docs.set(f"{TERM}/4/sections/1CSE01", memory_docs.get(f"{TERM}/3/sections/1CSE01"))
    context = Context(says="hi")
    book, name = sheet_of(turn(context, "home_export", {"semester": "2026-27|1", "status": "published", "branch": "all"}))
    assert book.sheetnames == ["CSE", "ECE"] and "Published v3" in name
    drafted, _ = sheet_of(turn(context, "home_export", {"semester": "2026-27|1", "status": "draft", "branch": "all"}))
    assert drafted.sheetnames == ["CSE"]


def test_the_export_bar_is_not_on_the_list_used_to_pick_a_timetable_to_copy(screen_on, memory_docs):
    two_semesters(memory_docs)
    context = Context(says="hi")
    turn(context, "home_list", {})
    assert "home_export" in buttons(turn(context, "home_list", {}))
    assert "home_export" not in buttons(turn(context, "home_existing", {}))


def test_the_bar_shows_draft_first_when_the_newest_semester_has_one(screen_on, memory_docs):
    two_semesters(memory_docs)
    memory_docs.set(f"{TERM}/4", {"status": "draft", "source": "agent"})
    for key, doc in memory_docs.list(f"{TERM}/3/sections"):
        memory_docs.set(f"{TERM}/4/sections/{key}", {**doc, "classes": doc["classes"][:1]} if key == "1CSE01" else doc)
    shown, _ = bar(turn(Context(says="hi"), "home_list", {}))
    assert shown["status"][1] == "draft"


def test_the_course_code_comes_from_the_database_and_the_short_code_is_the_subject_id(screen_on, memory_docs):
    two_semesters(memory_docs)
    memory_docs.set(f"{TERM}/3/subjects/MAT", {"name": "Maths", "type": "theory", "courseCode": "25BEPHY101"})
    book, _ = sheet_of(turn(Context(says="hi"), "home_export", {"semester": "2026-27|1", "status": "published", "branch": "CSE"}))
    ws = book["CSE"]
    row = next(r for r in ws.iter_rows() if r[2].value == "Maths" and isinstance(r[0].value, int))
    assert row[1].value == "25BEPHY101" and ws.cell(row[0].row, 6).value == "MAT"


def draft_numbered(docs, number):
    """A draft with this number, a copy of published v3 with its CSE section changed."""
    docs.set(f"{TERM}/{number}", {"status": "draft", "source": "agent"})
    for kind in ("subjects", "faculty", "periodGrids", "rooms", "sections"):
        for key, doc in docs.list(f"{TERM}/3/{kind}"):
            docs.set(f"{TERM}/{number}/{kind}/{key}", {**doc, "classes": doc["classes"][:1]} if key == "1CSE01" else doc)


def test_a_draft_older_than_the_published_version_is_not_the_default_and_is_warned_about(screen_on, memory_docs):
    two_semesters(memory_docs)
    draft_numbered(memory_docs, 2)  # lower than published v3
    context = Context(says="hi")
    shown, _ = bar(turn(context, "home_list", {}))
    assert shown["status"][1] == "published"
    answer = turn(context, "home_export", {"semester": "2026-27|1", "status": "draft", "branch": "all"})
    book, name = sheet_of(answer)
    assert book is not None and "Draft v2" in name and "older than the published v3" in answer.parts[0].text
    newer = turn(context, "home_export", {"semester": "2026-27|1", "status": "published", "branch": "all"})
    assert "older than" not in newer.parts[0].text


def test_a_draft_newer_than_the_published_version_is_the_default_and_has_no_warning(screen_on, memory_docs):
    two_semesters(memory_docs)
    draft_numbered(memory_docs, 4)
    context = Context(says="hi")
    assert bar(turn(context, "home_list", {}))[0]["status"][1] == "draft"
    answer = turn(context, "home_export", {"semester": "2026-27|1", "status": "draft", "branch": "all"})
    assert "Draft v4" in sheet_of(answer)[1] and "older than" not in answer.parts[0].text
