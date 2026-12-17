"""Timetable versions in the database (docs/firestore_schema.md): a version is the whole term, every branch.

- A term is one semester start: academic year "2026-27", odd semester -> "2026-09", even -> "2027-02".
- Building a branch makes the next version: the last published version's sections and copies, with this branch's sections
  (year and semester) in place of its old ones. Other branches are copied unchanged.
- Only one draft per term: saving again updates it. Publishing it archives the published one (meta/published, both
  versions' status and the log in one write).
- Besides the schema's own documents, a version keeps what the agent needs to open it again exactly as it was
  (versions/{n}/agent/{year}-{semester}-{branch} and {year}-shared, as JSON text): the inputs, the weeks before and after
  teachers, each section's classroom and the coordinator's own changes.
- A version made by the import (no agent documents) is read back from its sections: periods a week are counted from the
  classes, who teaches what from `teaching`; what the database does not hold (seats, students) stays blank.

No AI. The documents come through storage.docs (Firestore, or a MemoryDocs in tests).
"""
import datetime
import json
import re
from collections import Counter

DAYS = {"MON": "Mon", "TUE": "Tue", "WED": "Wed", "THU": "Thu", "FRI": "Fri", "SAT": "Sat", "SUN": "Sun"}
BUILDER = "Timetable Builder"
KEPT = ("classAdvisorId", "strength", "cycle", "batches")  # kept from the section a save replaces when the agent has none


def term_id(scope):
    """'2026-27' odd semester -> '2026-09'; even -> '2027-02'."""
    start = int(str(scope.get("academic_year") or "").split("-")[0])
    return f"{start}-09" if int(scope.get("semester") or 1) % 2 else f"{start + 1}-02"


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _mine(doc, scope):
    """Whether a section document is one of the scope's (its branch, year and semester)."""
    return (str(doc.get("programme") or "").casefold() in {str(b).casefold() for b in scope.get("branches") or []}
            and str(doc.get("year")) == str(scope.get("year")) and str(doc.get("semester")) == str(scope.get("semester")))


def _key(scope, branch):
    return f"{scope.get('year')}-{scope.get('semester')}-{str(branch).upper()}"


def find(docs, scope):
    """What the database has for the scope's term: {"term", "draft", "published", "open": the draft if any else the
    published version, "branches": the scope's branches that version holds, "others": its other branches}."""
    term = term_id(scope)
    versions = dict(docs.list(f"terms/{term}/versions"))
    live = docs.get("meta/published") or {}
    published = live.get("versionNo") if live.get("termId") == term else None
    if published is None:
        published = next((int(n) for n, v in versions.items() if v.get("status") == "published"), None)
    draft = next((int(n) for n, v in versions.items() if v.get("status") == "draft"), None)
    open_one = draft or published
    branches, others = [], []
    if open_one:
        for _, doc in docs.list(f"terms/{term}/versions/{open_one}/sections"):
            name = str(doc.get("programme") or "")
            (branches if _mine(doc, scope) else others).append(name)
    return {"term": term, "draft": draft, "published": published, "open": open_one,
            "branches": sorted(set(branches)), "others": sorted(set(others))}


def branches_of(docs, scope, number):
    """(the scope's branches that version `number` of its term holds, its other branches), as find says for the open one."""
    mine, others = [], []
    for _, doc in docs.list(f"terms/{term_id(scope)}/versions/{number}/sections"):
        (mine if _mine(doc, scope) else others).append(str(doc.get("programme") or ""))
    return sorted(set(mine)), sorted(set(others))


def listing(docs):
    """Every saved timetable, newest term first: one row for each branch, year and semester of each term's draft (else its
    published version): {"key", "academic_year", "year", "semester", "branch", "sections", "version", "draft"}. `draft` is
    True when the branch differs from the published version, so a draft's untouched branches still count as published."""
    live, rows = docs.get("meta/published") or {}, []
    for term, info in sorted(docs.list("terms"), reverse=True):
        base = f"terms/{term}/versions"
        found = {v.get("status"): int(n) for n, v in docs.list(base)}
        draft = found.get("draft")
        published = live.get("versionNo") if live.get("termId") == term else found.get("published")
        if not (draft or published):
            continue
        sections = dict(docs.list(f"{base}/{draft or published}/sections"))
        old = dict(docs.list(f"{base}/{published}/sections")) if draft and published else {}

        def group(all_sections):
            out = {}
            for code, doc in all_sections.items():
                out.setdefault((int(doc.get("year") or 0), int(doc.get("semester") or 0), str(doc.get("programme") or "")), {})[code] = doc
            return out
        before, start = group(old), int(term[:4]) - (0 if term.endswith("-09") else 1)
        year_name = info.get("academicYear") or f"{start}-{str(start + 1)[-2:]}"
        for (year, semester, branch), mine in sorted(group(sections).items()):
            changed = bool(draft) and before.get((year, semester, branch)) != mine
            rows.append({"key": f"{year_name}|{year}|{semester}|{branch}", "academic_year": year_name, "year": year, "semester": semester,
                         "branch": branch, "sections": len(mine), "version": draft if changed or not published else published,
                         "draft": changed})
    return rows


# --- the agent's week as schema documents --------------------------------------------------------------------------------

def subject_ids(subjects):
    """{(programme, label): subject ID}: the subject's code (or short name), unique: a lab sharing its course code with a
    theory subject gets "-L"; anything that cannot be in a document path is replaced."""
    from timetable_builder.engine.scheduling.subject_placer import is_lab, label
    ids, used = {}, {}
    for s in subjects:
        base = str(s.get("subject_code") or s.get("short_name") or label(s)).strip().upper()
        base = re.sub(r"[/\s]+", "-", base) or "SUBJECT"
        one = base if base not in used or used[base] == (s.get("programme"), label(s)) else base + ("-L" if is_lab(s) else "-T")
        while one in used and used[one] != (s.get("programme"), label(s)):
            one += "X"
        used[one] = (s.get("programme"), label(s))
        ids[(str(s.get("programme") or "").casefold(), label(s).casefold())] = one
    return ids


def section_docs(data, scope, timetable):
    """{section: document} for the scope's sections, from the agent's weeks (with rooms and teachers)."""
    from timetable_builder.engine.scheduling.subject_placer import branch_subjects
    ids = subject_ids(branch_subjects(data, scope))
    out = {}
    for row in data.get("sections") or []:
        if not _mine(row, scope) or row["section"] not in timetable:
            continue
        week = timetable[row["section"]]
        prog = str(row.get("programme") or "").casefold()

        def sid(name):
            return ids.get((prog, str(name).casefold()), re.sub(r"[/\s]+", "-", str(name).upper()))
        batches = int(row.get("lab_batches") or 0)
        out[row["section"]] = {
            "programme": row.get("programme"), "year": int(row.get("year") or scope.get("year")),
            "semester": int(row.get("semester") or scope.get("semester")), "cycle": str(row.get("cycle") or ""),
            **({"strength": row["students"]} if row.get("students") is not None else {}), "batches": [f"B{i}" for i in range(1, batches + 1)] if batches > 1 else [],
            "periodGridId": f"year-{row.get('year') or scope.get('year')}",
            "teaching": [{"subjectId": sid(t["subjectId"]), "batch": t.get("batch") or "", "facultyId": str(t["facultyId"])}
                         for t in week.get("teaching") or []],
            "classes": [{"day": str(c["day"])[:3].upper(), "periods": list(c["periods"]), "start": c["start"], "end": c["end"],
                         "subjectId": sid(c["subjectId"]), **({"batch": c["batch"]} if c.get("batch") else {}),
                         "rooms": [{"batch": r.get("batch") or "", "roomId": str(r["roomId"])} for r in c.get("rooms") or []]}
                        for c in week.get("classes") or []]}
    return out


def copies(data, scope):
    """The version's own copies of what it used: {"subjects", "rooms", "faculty", "periodGrids": {id: document}}."""
    from timetable_builder.engine.scheduling.subject_placer import block_of, branch_subjects, is_lab, label
    subjects = branch_subjects(data, scope)
    ids = subject_ids(subjects)
    out = {"subjects": {}, "rooms": {}, "faculty": {}, "periodGrids": {}}
    for s in subjects:
        out["subjects"][ids[(str(s.get("programme") or "").casefold(), label(s).casefold())]] = {
            "name": label(s), "courseCode": str(s.get("subject_code") or ""), "type": "lab" if is_lab(s) else "theory",
            "hoursPerWeek": s.get("periods_per_week"), "blockPeriods": block_of(s), "programme": s.get("programme")}
    for r in data.get("rooms") or []:
        name = re.sub(r"[\s/-]+", "", str(r.get("room") or "").upper())
        if name:
            out["rooms"][name] = {"type": "lab" if "lab" in str(r.get("type") or "").lower() else "classroom",
                                  "capacity": r.get("seats"), "department": r.get("department"), "active": True}
    for f in data.get("faculty") or []:
        if f.get("faculty_id"):
            out["faculty"][re.sub(r"[/\s]+", "-", str(f["faculty_id"]))] = {
                "fullName": str(f.get("name") or ""), "department": str(f.get("department") or ""), "kind": "person",
                "employment": "full_time", "active": True,
                **{name: f[key] for name, key in (("theoryHours", "theory_hours"), ("labHours", "lab_hours"))
                   if isinstance(f.get(key), (int, float)) and not f.get("hours_from_week") and key not in (f.get("taken_as_zero") or [])}}
    grid = sorted((r for r in data.get("time_grid") or [] if str(r.get("year")) == str(scope.get("year"))),
                  key=lambda r: str(r.get("start")))
    if grid:
        from timetable_builder.engine.scheduling.week import parse_days
        out["periodGrids"][f"year-{scope.get('year')}"] = {
            "years": [int(scope.get("year"))], "days": [d.upper() for d in parse_days(grid[0].get("working_days") or "Mon-Fri")],
            "periods": [{"no": i, "start": r["start"], "end": r["end"]} for i, r in enumerate(grid, start=1)], "breaks": []}
    return out


# --- saving and publishing ----------------------------------------------------------------------------------------------

def save_draft(docs, scope, sections, version_copies, agent, counts, note=""):
    """Save the scope's sections as the term's draft and return its number. A new draft (when the term has none) starts as a
    copy of the published version (every section, copy and agent document), numbered after the last one. The scope's
    branches (year and semester) are then replaced by `sections`; `agent` is {document name: JSON-able} for the agent's own
    documents (`_key` names)."""
    found = find(docs, scope)
    term = found["term"]
    base = f"terms/{term}/versions"
    batch = []
    if found["draft"]:
        number = found["draft"]
        version = docs.get(f"{base}/{number}") or {}
    else:
        info = docs.get(f"terms/{term}") or {}
        number = max([int(info.get("lastVersionNo") or 0)] + [int(n) for n, _ in docs.list(base)]) + 1
        start = term.split("-")[0]
        batch.append((f"terms/{term}", {**info, "label": info.get("label") or term, "lastVersionNo": number,
                                        "academicYear": info.get("academicYear") or scope.get("academic_year") or start}))
        version = {"status": "draft", "source": "generate", "createdBy": BUILDER, "createdAt": _now(), "sourceFiles": [],
                   "basedOn": {"termId": term, "versionNo": found["published"]} if found["published"] else None}
        if found["published"]:
            old = f"{base}/{found['published']}"
            for sub in ("sections", "subjects", "rooms", "faculty", "periodGrids", "rules", "agent"):
                for doc_id, doc in docs.list(f"{old}/{sub}"):
                    batch.append((f"{base}/{number}/{sub}/{doc_id}", doc))
    path = f"{base}/{number}"
    staged = {p: v for p, v in batch}
    current = {doc_id: doc for doc_id, doc in docs.list(f"{path}/sections")}
    current.update({p.rsplit("/", 1)[1]: v for p, v in staged.items() if p.startswith(f"{path}/sections/")})
    for doc_id, doc in current.items():  # the scope's old sections go; the new ones come
        if _mine(doc, scope) and doc_id not in sections:
            batch.append((f"{path}/sections/{doc_id}", None))
    grids = {doc_id: doc for doc_id, doc in docs.list(f"{path}/periodGrids")}
    grids.update({p.rsplit("/", 1)[1]: v for p, v in staged.items() if p.startswith(f"{path}/periodGrids/")})
    have_grid = next((g for g, doc in sorted(grids.items()) if int(scope.get("year") or 0) in (doc.get("years") or [])), None)
    times = lambda grid: (list(grid.get("days") or []), [(p["start"], p["end"]) for p in grid.get("periods") or []])  # noqa: E731
    new_grid = next(iter((version_copies.get("periodGrids") or {}).values()), None)
    own_grid = None
    if have_grid and new_grid and times(new_grid) != times(grids[have_grid]):  # its own times: the other branches keep theirs
        own_grid = "-".join([_key(scope, "-".join(map(str, scope.get("branches") or []))), "times"])
        batch.append((f"{path}/periodGrids/{own_grid}", {**new_grid, "years": []}))  # no year: never taken for the year's grid
    for code, doc in sections.items():
        old = current.get(code) or {}
        kept = {k: old[k] for k in KEPT if old.get(k) not in (None, "", []) and doc.get(k) in (None, "", [])}
        if have_grid:
            before = old.get("periodGridId")
            same = before in grids and (new_grid is None or times(grids[before]) == times(new_grid))
            kept["periodGridId"] = own_grid or (before if same else have_grid)
        batch.append((f"{path}/sections/{code}", {**doc, **kept}))
    for sub, found_docs in version_copies.items():
        if sub == "periodGrids" and have_grid:
            continue  # the version's own timing grid for this year is kept
        if sub == "faculty":  # what is known of a teacher stays: their department, hours, and that a "group" is not one person
            there = {**dict(docs.list(f"{path}/faculty")), **{p.rsplit("/", 1)[1]: v for p, v in staged.items() if p.startswith(f"{path}/faculty/")}}
            found_docs = {fid: {**(there.get(fid) or {}), **{k: v for k, v in doc.items() if v not in (None, "")},
                                **({"kind": there[fid]["kind"]} if (there.get(fid) or {}).get("kind") else {})} for fid, doc in found_docs.items()}
        batch += [(f"{path}/{sub}/{doc_id}", doc) for doc_id, doc in found_docs.items()]
    batch += [(f"{path}/agent/{name}", {"json": json.dumps(value, default=str)}) for name, value in agent.items()]
    batch.append((path, {**version, "status": "draft", "note": note or version.get("note") or "", "updatedAt": _now(),
                         "counts": counts}))
    there = {f"{path}/sections/{doc_id}" for doc_id, _ in docs.list(f"{path}/sections")}
    final = {}
    for one, value in batch:  # one write per document (the last one), and no deletes of documents never written
        final[one] = value
    docs.write([(one, value) for one, value in final.items() if value is not None or one in there])
    docs.__dict__.pop("_term_versions", None)  # term_use reads the term again
    return number


def publish(docs, scope, number, by=BUILDER):
    """Publish the term's draft `number`: it becomes published, the published one archived, meta/published points at it and
    the log says so, in one write. Returns {"ok", "error"?}. Refused when it is not the draft, or when it was based on a
    version that is no longer the published one (the draft is out of date)."""
    term = term_id(scope)
    path = f"terms/{term}/versions/{number}"
    version = docs.get(path)
    if not version or version.get("status") != "draft":
        return {"ok": False, "error": f"version {number} is not a draft"}
    live = docs.get("meta/published") or {}
    based = version.get("basedOn") or {}
    if live.get("termId") == term and based.get("versionNo") != live.get("versionNo"):
        return {"ok": False, "error": f"the draft was made from version {based.get('versionNo')}, but version "
                                      f"{live.get('versionNo')} is published now: save it again on the published version"}
    if (version.get("counts") or {}).get("blockingIssues"):
        return {"ok": False, "error": "it still has problems that must be fixed first"}
    now = _now()
    batch = [(path, {**version, "status": "published", "approvedBy": by, "approvedAt": now})]
    if live.get("termId") and live.get("versionNo"):
        old_path = f"terms/{live['termId']}/versions/{live['versionNo']}"
        old = docs.get(old_path)
        if old:
            batch.append((old_path, {**old, "status": "archived"}))
    batch.append(("meta/published", {"termId": term, "versionNo": number, "publishedAt": now, "publishedBy": by}))
    batch.append((f"publishLog/{now.strftime('%Y%m%dT%H%M%S%f')}", {
        "action": "publish", "from": {"termId": live.get("termId"), "versionNo": live.get("versionNo")} if live else None,
        "to": {"termId": term, "versionNo": number}, "by": by, "at": now}))
    docs.write(batch)
    docs.__dict__.pop("_term_versions", None)
    return {"ok": True}


# --- opening a version again --------------------------------------------------------------------------------------------

def load(docs, scope, number):
    """The scope's part of version `number`, as the agent keeps it: {"agent": {branch: saved state} for branches the agent
    saved, "imported": {"inputs": {kind: rows}, "timetable": weeks} for branches it did not, "branches": names found}."""
    term = term_id(scope)
    path = f"terms/{term}/versions/{number}"
    saved = {name: json.loads(doc.get("json") or "{}") for name, doc in docs.list(f"{path}/agent")}
    out = {"agent": {}, "imported": None, "branches": []}
    sections = {code: doc for code, doc in docs.list(f"{path}/sections") if _mine(doc, scope)}
    found = sorted({str(d.get("programme")) for d in sections.values()})
    out["branches"] = found
    rest = []
    for branch in found:
        mine = saved.get(_key(scope, branch))
        if mine is not None:
            out["agent"][branch] = mine
        else:
            rest.append(branch)
    if rest:
        out["imported"] = from_import(docs, path, scope, {c: d for c, d in sections.items() if str(d.get("programme")) in rest})
    return out


def from_import(docs, path, scope, sections):
    """Read sections the import wrote back into the agent's form: {"inputs": {kind: rows}, "timetable": weeks}."""
    subjects = dict(docs.list(f"{path}/subjects"))
    rooms = dict(docs.list(f"{path}/rooms"))
    faculty = dict(docs.list(f"{path}/faculty"))
    grids = dict(docs.list(f"{path}/periodGrids"))

    def kind(sid):
        found = str((subjects.get(sid) or {}).get("type") or "").lower()
        return "lab" if "lab" in found else "activity" if "activity" in found else "theory"

    def name(sid):
        doc = subjects.get(sid) or {}
        text = str(doc.get("name") or sid)
        lab = "lab" in str(doc.get("type") or "").lower()
        return text + (" lab" if lab and not re.search(r"\blab\s*$", text, re.IGNORECASE) else ""), lab

    rows, weeks, teaching_hours, counts = [], {}, Counter(), {}
    for code, doc in sorted(sections.items()):
        batches_of = {}
        for c in doc.get("classes") or []:
            label, lab = name(c["subjectId"])
            if lab:
                count = len({r.get("batch") or "" for r in c.get("rooms") or []} | ({c["batch"]} if c.get("batch") else set()))
                batches_of[label.casefold()] = max(batches_of.get(label.casefold(), 1), count)
        rows.append({"section": code, "programme": doc.get("programme"), "year": doc.get("year"), "semester": doc.get("semester"),
                     "cycle": doc.get("cycle") or "", "students": doc.get("strength"),
                     "lab_batches": max([n for n in batches_of.values()] or [1]), "lab_batches_of": batches_of,
                     "source": {"file": "database", "sheet": None, "row": None}})  # each lab: as many batches as it had rooms
        classes, mine = [], Counter()
        for c in doc.get("classes") or []:
            label, lab = name(c["subjectId"])
            classes.append({"subjectId": label, "name": label, "code": c["subjectId"], "type": kind(c["subjectId"]),
                            "day": DAYS.get(str(c["day"]).upper(), c["day"]), "start": c["start"], "end": c["end"],
                            "periods": list(c["periods"]), **({"batch": c["batch"]} if c.get("batch") else {}),
                            **({"own_rooms": True} if not lab else {}),
                            "rooms": [{"roomId": r["roomId"], **({"batch": r["batch"]} if r.get("batch") else {})}
                                      for r in c.get("rooms") or []]})
            if not c.get("batch") or c["batch"] == "B1":
                mine[c["subjectId"]] += len(c["periods"])
        teaching = [{"subjectId": name(t["subjectId"])[0], "batch": t.get("batch") or "", "facultyId": t["facultyId"]}
                    for t in doc.get("teaching") or []]
        for t in doc.get("teaching") or []:
            teaching_hours[(t["facultyId"], t["subjectId"])] += len({
                (c["day"], n) for c in doc.get("classes") or [] if c["subjectId"] == t["subjectId"]
                and (not c.get("batch") or not t.get("batch") or c["batch"] == t["batch"]) for n in c["periods"]})
        weeks[code] = {"classes": classes, "teaching": teaching}
        for sid, n in mine.items():
            counts.setdefault((doc.get("programme"), sid), Counter())[n] += 1
    given = {(doc.get("programme"), t["subjectId"]) for doc in sections.values() for t in doc.get("teaching") or []}
    subject_rows = [{"programme": prog, "subject_code": sid, "course_code": str((subjects.get(sid) or {}).get("courseCode") or ""), "name": name(sid)[0], "type": kind(sid),
                     "periods_per_week": seen.most_common(1)[0][0], "semester": scope.get("semester"),
                     **({} if (prog, sid) in given else {"no_teacher": True}),  # library and the like
                     "source": {"file": "database", "sheet": None, "row": None}} for (prog, sid), seen in sorted(counts.items())]
    for row in rows:  # sections of one branch may take different subjects (first-year cycles)
        mine = {c["subjectId"].casefold() for c in weeks[row["section"]]["classes"]}
        skips = [s["name"] for s in subject_rows if s["programme"] == row["programme"] and s["name"].casefold() not in mine]
        if mine and skips:
            row["skips"] = skips
    taught = {}
    for (fid, sid), _ in teaching_hours.items():
        taught.setdefault(fid, set()).add(sid)
    faculty_rows = [{"faculty_id": fid, "name": (faculty.get(fid) or {}).get("fullName") or fid,
                     "department": (faculty.get(fid) or {}).get("department") or "",
                     "theory_subjects": sorted(s for s in sids if not name(s)[1]), "lab_subjects": sorted(s for s in sids if name(s)[1]),
                     "theory_hours": sum(teaching_hours[(fid, s)] for s in sids if not name(s)[1]),
                     "lab_hours": sum(teaching_hours[(fid, s)] for s in sids if name(s)[1]),
                     "hours_from_week": True,  # the import has no weekly hours: these are the hours they teach in this timetable
                     "source": {"file": "database", "sheet": None, "row": None}}
                    for fid, sids in sorted(taught.items())]
    used = {r["roomId"] for w in weeks.values() for c in w["classes"] for r in c["rooms"]}
    room_rows = [{"room": rid, "type": (rooms.get(rid) or {}).get("type") or "classroom", "seats": (rooms.get(rid) or {}).get("capacity"),
                  "department": (rooms.get(rid) or {}).get("department"), "source": {"file": "database", "sheet": None, "row": None}}
                 for rid in sorted(used)]
    labs = {}
    for code, w in weeks.items():
        prog = next(r["programme"] for r in rows if r["section"] == code)
        for c in w["classes"]:
            if c["type"] == "lab":
                labs.setdefault((prog, c["subjectId"]), []).extend(r["roomId"] for r in c["rooms"])
    lab_rows = [{"lab_name": lab, "short_name": lab, "programme": prog, "rooms": list(dict.fromkeys(names)),
                 "source": {"file": "database", "sheet": None, "row": None}} for (prog, lab), names in sorted(labs.items())]
    grid = next((g for g in grids.values() if int(scope.get("year") or 0) in (g.get("years") or [])), None)
    time_rows = [{"year": int(scope.get("year")), "working_days": f"{DAYS.get(grid['days'][0], 'Mon')}-{DAYS.get(grid['days'][-1], 'Fri')}",
                  "period": f"P{p['no']}", "start": p["start"], "end": p["end"]} for p in (grid or {}).get("periods") or []]
    return {"inputs": {"sections": rows, "subjects": subject_rows, "faculty": faculty_rows, "rooms": room_rows, "labs": lab_rows,
                       "time_grid": time_rows}, "timetable": weeks}
