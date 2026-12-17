"""Export to Excel: a whole semester from the list of saved timetables (one workbook, a tab for each branch, its sections one
under another, as the university's sheets), or the timetable open in step 7. Programs only; nothing here changes the chat's own
timetable, and a version is read into a throw-away session."""
import os
import re
import tempfile

from google.genai import types

from timetable_builder.agent.panel import XLSX, reply
from timetable_builder.agent.state import data_of
from timetable_builder.agent.steps.common import chosen_sections, flow_scope
from timetable_builder.engine import session as tools
from timetable_builder.engine.reports.excel_reports import write_branches

SCHOOL = "School of Engineering & Technology"  # the same school the sheet's signatures name
LABEL = {"published": "Published", "draft": "Draft"}


def export_bar(rows):
    """What the list's export bar offers, from the saved timetables (versions.listing rows): {"semesters": [{"label", "value"}],
    "semester": the one shown first, "status": Published or Draft (Draft when the first semester has one), "branches"}, or None."""
    seen = {}
    for r in rows:
        seen.setdefault((r["academic_year"], r["semester"]), []).append(r)
    if not seen:
        return None
    first = next(iter(seen))
    status = "draft" if any(r["draft"] for r in seen[first]) else "published"
    try:  # a draft older than the published version is out of date: Published is what is shown first then
        from timetable_builder.storage import versions
        held = versions.find(_docs(), {"academic_year": first[0], "semester": first[1], "branches": []})
        if held["draft"]:
            status = "draft" if not held["published"] or held["draft"] > held["published"] else "published"
    except Exception:
        pass
    return {"semesters": [{"label": f"{ay} · Semester {sem}", "value": f"{ay}|{sem}"} for ay, sem in seen],
            "semester": f"{first[0]}|{first[1]}", "status": status,
            "branches": sorted({r["branch"] for r in rows})}


def _docs():
    from timetable_builder.storage import docs
    return docs.open_docs()


def _file(text, path, name):
    """The reply: its words and the Excel file."""
    answer = reply(text)
    with open(path, "rb") as handle:
        answer.parts.append(types.Part(inline_data=types.Blob(data=handle.read(), mime_type=XLSX, display_name=name)))
    return answer


def _advisors(docs, term, number):
    """{section: the class advisor's name} for a saved version; empty where none is given or the version cannot be read."""
    try:
        names = {k: str(d.get("fullName") or "") for k, d in docs.list(f"terms/{term}/versions/{number}/faculty")}
        return {code: names.get(str(d.get("classAdvisorId") or ""), "") for code, d in docs.list(f"terms/{term}/versions/{number}/sections")}
    except Exception:
        return {}


def _sheet_settings(academic_year, branch, advisor=""):
    return {"school": SCHOOL, "department": f"Department of {branch}", "academic_year": academic_year, "advisor": advisor, "starts": "", "ends": ""}


def _write(tabs, name):
    path = os.path.join(tempfile.mkdtemp(prefix="timetable_export_"), name)
    return write_branches(path, tabs)


def home_export(state, context):
    """The list's Export button: the semester picked, as the published version or the term's draft, every branch or one."""
    from timetable_builder.agent.steps.step7 import _final, open_saved
    from timetable_builder.storage import versions
    found = re.fullmatch(r"(\d{4}-\d{2})\|(\d)", str(context.get("semester") or ""))
    status, branch = str(context.get("status") or ""), str(context.get("branch") or "all").strip()
    if not found or status not in LABEL:
        return reply("❌ Pick a semester and Published or Draft first, then press Export to Excel.")
    academic_year, semester = found[1], int(found[2])
    where = f"Semester {semester} of {academic_year}"
    try:
        docs = _docs()
        info = versions.find(docs, {"academic_year": academic_year, "semester": semester, "branches": []})
        number = info[status]
        other = "draft" if status == "published" else "published"
        if not number:
            hint = f" {LABEL[other]} v{info[other]} exists: pick {LABEL[other]} instead." if info[other] else ""
            return reply(f"❌ There is no {status} for {where}." + hint)
        groups = {}
        for code, doc in docs.list(f"terms/{info['term']}/versions/{number}/sections"):
            if int(doc.get("semester") or 0) == semester and (branch.casefold() in ("all", "") or str(doc.get("programme")).casefold() == branch.casefold()):
                groups.setdefault((str(doc.get("programme")), int(doc.get("year") or 0)), []).append(code)
        if not groups:
            return reply(f"❌ {'Nothing' if branch.casefold() in ('all', '') else branch} is saved for {where} in {status} v{number}.")
        advisors = _advisors(docs, info["term"], number)
        tabs = {}
        for (programme, year), codes in sorted(groups.items()):
            scratch = tools.new_state()  # the version is read into a session of its own: the chat's timetable stays as it is
            tools.set_scope(scratch, academic_year, year, semester, [programme], standard_times=False)
            if not open_saved(scratch, number)[1]:
                continue
            timetable, data = _final(scratch)[0], data_of(scratch)
            for code in sorted(codes):
                if code in timetable:
                    tabs.setdefault(programme, []).append((data, timetable, code, _sheet_settings(academic_year, programme, advisors.get(code, ""))))
        label = f"{LABEL[status]} v{number}"
        name = f"Timetable {'' if branch.casefold() in ('all', '') else branch + ' '}Sem {semester} {label} {academic_year}.xlsx"
        path = _write(tabs, name)
    except ValueError:
        return reply(f"❌ I could not read any timetable for {where}.")
    except Exception as error:
        return reply(f"❌ Could not make the Excel file ({type(error).__name__}). Nothing was changed.")
    count = sum(len(v) for v in tabs.values())
    old = f" ⚠️ Draft v{number} is older than the published v{info['published']}, so it may be out of date." if status == "draft" and info["published"] and number < info["published"] else ""
    return _file(f"📥 {where}, {label}: {len(tabs)} tab{'s' if len(tabs) != 1 else ''} ({', '.join(tabs)}), {count} section{'s' if count != 1 else ''}. The Excel file is attached.{old}", path, name)


def step7_export(state):
    """Step 7's Export button: the timetable open now, as it is on the screen (saved or not)."""
    from timetable_builder.agent.steps.step7 import _final, not_saved
    scope = flow_scope(state)
    version = state.get("version") or {}
    number = version.get("number") or version.get("from")
    timetable = _final(state)[0]
    sections = [r for r in chosen_sections(state) if r.get("section") in timetable]
    if not sections:
        return reply("❌ There is no timetable to export yet.")
    try:
        advisors = _advisors(_docs(), version.get("term"), number) if number and version.get("term") else {}
        tabs = {}
        for row in sorted(sections, key=lambda r: (str(r.get("programme")), str(r.get("section")))):
            tabs.setdefault(str(row.get("programme")), []).append((data_of(state), timetable, row["section"], _sheet_settings(
                scope.get("academic_year", ""), row.get("programme"), advisors.get(row["section"], ""))))
        label = "not saved" if not_saved(state) else f"{LABEL.get(version.get('status') or 'published', 'Published')} v{number}"
        name = f"Timetable {', '.join(tabs)} Year {scope.get('year')} Sem {scope.get('semester')} ({label}).xlsx"
        path = _write(tabs, name)
    except Exception as error:
        return reply(f"❌ Could not make the Excel file ({type(error).__name__}). Nothing was changed.")
    unsaved = " It has changes that are not saved yet, so the file shows them but the saved version does not." if label == "not saved" else ""
    return _file(f"📥 {', '.join(tabs)}, Year {scope.get('year')}, Semester {scope.get('semester')} ({label}): {len(sections)} section{'s' if len(sections) != 1 else ''}. "
                 f"The Excel file is attached.{unsaved}", path, name)
