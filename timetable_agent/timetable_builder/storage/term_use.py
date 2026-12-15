"""Who and what the whole term uses: every teacher and room of every saved branch and year, read from the term's version.

- read(docs, scope): the term's weeks and people, from its draft (else the published version).
- people(book): one row per teacher: where they teach, and their theory and lab periods a week.
- others(book, scope, grid): what the OTHER branches and years use, for placing and checking the scope's own branches.
- match(rows, book): which rows of a faculty list are teachers the term already has, found by name.

Years may have different period times, so use is compared by clock time, never by period number. A "group" in the faculty (a
department, not a person) may be in many places at once and is left out of clashes. No AI.
"""
import difflib
import re
import time
from collections import Counter

from timetable_builder.engine.scheduling.week import _DAYS, norm_time, period_blocks
from timetable_builder.storage.versions import DAYS, _mine, term_id


def plain(name):
    """A person's name without titles, dots and case: "Dr. A. One" is "a one"."""
    return " ".join(re.findall(r"[a-z0-9]+", re.sub(r"\b(mr|mrs|ms|miss|dr|prof)\b\.?", " ", str(name or "").casefold())))


def room_key(room):
    return re.sub(r"[\s/-]+", "", str(room or "")).upper()


def read(docs, scope=None, published=False):
    """{"term", "version", "academic_year", "times", "week", "sections", "people", "rooms"} of the term's open version (`published`: the live one, even when
    there is a draft), or None when nothing is saved. No `scope`: the newest term that has one. "sections" is {code: {"programme",
    "year", "semester", "classes", "teaching"}} with the agent's day names and each class's "type"; "times" is {year: {period: (start, end)}}
    and "week" {year: how many periods its week has}."""
    if scope and scope.get("academic_year"):
        found = find_version(docs, term_id(scope), published)
    else:
        found = next((f for term, _ in sorted(docs.list("terms"), reverse=True) if (f := find_version(docs, term, published))), None)
    if not found:
        return None
    term, number, stamp = found
    kept = docs.__dict__.setdefault("_term_use", {}) if getattr(docs, "KEEP", 0) else {}
    if kept.get((term, number), (None,))[0] != stamp:
        kept[(term, number)] = (stamp, _read(docs, term, number))
    return kept[(term, number)][1]


def find_version(docs, term, published=False):
    """(term, version number, what changes when it is saved again), or None. Asked again at most every KEEP seconds."""
    keep, seen = getattr(docs, "KEEP", 0), docs.__dict__.setdefault("_term_versions", {})
    if keep and time.time() - seen.get(term, (0,))[0] < keep:
        live, versions = seen[term][1:]
    else:
        live, versions = docs.get("meta/published") or {}, dict(docs.list(f"terms/{term}/versions"))
        seen[term] = (time.time(), live, versions)
    number = None if published else next((int(n) for n, v in versions.items() if v.get("status") == "draft"), None)
    if number is None:
        number = live.get("versionNo") if live.get("termId") == term else next((int(n) for n, v in versions.items() if v.get("status") == "published"), None)
    if not number:
        return None
    version = versions.get(str(number)) or {}
    return term, int(number), f"{version.get('status')} {version.get('updatedAt')} {version.get('approvedAt')}"


def _read(docs, term, number):
    base = f"terms/{term}/versions/{number}"
    subjects, sections = dict(docs.list(f"{base}/subjects")), {}

    def kind(sid):
        found = str((subjects.get(sid) or {}).get("type") or "").lower()
        return "lab" if "lab" in found else "activity" if "activity" in found else "theory"
    for code, doc in docs.list(f"{base}/sections"):
        sections[code] = {"programme": str(doc.get("programme") or ""), "year": doc.get("year"), "semester": doc.get("semester"),
                          "classes": [{"day": DAYS.get(str(c["day"]).upper(), c["day"]), "start": norm_time(c["start"]), "end": norm_time(c["end"]),
                                       "periods": list(c["periods"]), "subjectId": c["subjectId"], "type": kind(c["subjectId"]),
                                       "name": str((subjects.get(c["subjectId"]) or {}).get("name") or c["subjectId"]),
                                       **({"batch": c["batch"]} if c.get("batch") else {}), "rooms": [dict(r) for r in c.get("rooms") or []]}
                                      for c in doc.get("classes") or []],
                          "teaching": [dict(t) for t in doc.get("teaching") or []]}
    start = int(term[:4]) - (0 if term.endswith("-09") else 1)
    grids = [(str(y), g) for _, g in docs.list(f"{base}/periodGrids") for y in g.get("years") or []]
    return {"term": term, "version": number, "week": {y: len(g.get("days") or []) * len(g.get("periods") or []) for y, g in grids}, "academic_year": (docs.get(f"terms/{term}") or {}).get("academicYear") or f"{start}-{str(start + 1)[-2:]}",
            "times": {y: {p["no"]: (norm_time(p["start"]), norm_time(p["end"])) for p in g.get("periods") or []}
                      for y, g in grids},
            "sections": sections, "people": {fid: {
                "name": str(f.get("fullName") or fid), "department": str(f.get("department") or ""), "group": f.get("kind") == "group",
                "theory_hours": f.get("theoryHours"), "lab_hours": f.get("labHours")} for fid, f in docs.list(f"{base}/faculty")},
            "rooms": {rid: {"type": r.get("type"), "seats": r.get("capacity")} for rid, r in docs.list(f"{base}/rooms")}}


def _teaches(section):
    """[(faculty ID, class)]: who is in front of each class; a batch's own teacher only for that batch."""
    return [(str(t["facultyId"]), c) for c in section["classes"] for t in section["teaching"] if t["subjectId"] == c["subjectId"]
            and (not t.get("batch") or not c.get("batch") or t["batch"] == c["batch"])]


def _load(sections):
    """{faculty ID: {"theory", "lab"}}: periods a week; the same hour with two batches counts once."""
    slots = {}
    for section in sections:
        for fid, c in _teaches(section):
            if c["type"] != "activity":
                slots.setdefault((fid, c["type"]), {})[(c["day"], c["start"], c["end"])] = len(c["periods"])
    out = {}
    for (fid, kind), times in slots.items():
        out.setdefault(fid, {"theory": 0, "lab": 0})[kind] = sum(times.values())
    return out


def people(book):
    """[{"id", "name", "department", "branches", "where", "subjects", "theory_subjects", "lab_subjects", "theory", "lab", "total", "week"}],
    the busiest first. "total" is the periods they teach, "week" the periods there are in the longest week of their years. "where" is [(branch, year, number of sections)]."""
    load = _load(book["sections"].values())
    where, subjects = {}, {}
    for section in book["sections"].values():
        for t in section["teaching"]:
            where.setdefault(str(t["facultyId"]), Counter())[(section["programme"], section["year"])] += 0
        for fid in {str(t["facultyId"]) for t in section["teaching"]}:
            where[fid][(section["programme"], section["year"])] += 1
        for fid, c in _teaches(section):
            name = c["name"] + (" lab" if c["type"] == "lab" and not re.search(r"\blab\s*$", c["name"], re.IGNORECASE) else "")
            subjects.setdefault(fid, {}).setdefault(name, c["type"])
    out = []
    for fid, person in book["people"].items():
        mine, given = subjects.get(fid, {}), load.get(fid) or {"theory": 0, "lab": 0}
        places = sorted((b, y, n) for (b, y), n in (where.get(fid) or {}).items())
        out.append({"id": fid, **person, "where": places, "branches": sorted({b for b, _, _ in places}), "subjects": sorted(s for s, k in mine.items() if k != "activity"),
                    "theory_subjects": sorted(s for s, k in mine.items() if k != "lab"), "lab_subjects": sorted(s for s, k in mine.items() if k == "lab"),
                    "theory": given["theory"], "lab": given["lab"], "total": given["theory"] + given["lab"],
                    "week": max((book["week"].get(str(y), 0) for _, y, _ in places), default=0)})
    return sorted(out, key=lambda p: (-p["total"], p["id"]))


def others(book, scope, grid, rooms=()):
    """What the branches and years outside `scope` use: {"weeks": {section: week}, "types": {subject: kind}, "load": {faculty ID:
    {"theory", "lab"}}, "days": [(faculty ID, day, periods, is a lab)], "teachers", "rooms": {(who, day, period number of `grid`)}}.
    `grid`: the scope's year's time rows. `rooms`: the scope's room names, so "A 101" there is "A101" here."""
    spelled, groups = {room_key(r): str(r) for r in rooms}, {f for f, p in book["people"].items() if p["group"]}
    own = [(b["day"], b["periods"][0], b["start"], b["end"]) for b in period_blocks(grid, 1)]
    out = {"weeks": {}, "types": {}, "days": set(), "teachers": set(), "rooms": set()}
    for code, section in book["sections"].items():
        if _mine(section, scope):
            continue
        name = lambda sid: f"{section['programme']} {section['year']}:{sid}"  # noqa: E731  never the same as a subject of the scope's
        classes = [{**c, "subjectId": name(c["subjectId"]), "rooms": [] if c["type"] == "activity" else [
            {**r, "roomId": spelled.get(room_key(r["roomId"]), str(r["roomId"]))} for r in c["rooms"]]} for c in section["classes"]]
        out["weeks"][code] = {"classes": classes, "teaching": [{**t, "subjectId": name(t["subjectId"])} for t in section["teaching"]
                                                              if str(t["facultyId"]) not in groups]}
        for c in classes:
            out["types"][c["subjectId"]] = c["type"]
            at = [(c["day"], n) for day, n, start, end in own if day == c["day"] and start < c["end"] and c["start"] < end]
            out["rooms"] |= {(r["roomId"], *slot) for r in c["rooms"] for slot in at}
            out["teachers"] |= {(str(t["facultyId"]), *slot) for t in out["weeks"][code]["teaching"] if t["subjectId"] == c["subjectId"]
                                and (not t.get("batch") or not c.get("batch") or t["batch"] == c["batch"]) for slot in at}
        out["days"] |= {(fid, c["day"], c["start"], len(c["periods"]), c["type"] == "lab") for fid, c in _teaches(section) if c["type"] != "activity"}
    out["days"] = [(fid, day, n, lab) for fid, day, _, n, lab in sorted(out["days"])]
    out["load"] = {fid: v for fid, v in _load(s for s in book["sections"].values() if not _mine(s, scope)).items()}
    return out


def match(rows, book, scope):
    """({row's ID: the ID it should have}, [(row, [IDs it may mean])]): each row of a faculty list against the term's people.

    The same name is the same person and takes their ID. Two people with that name, another department given, or only a close
    spelling is for the coordinator to say. An ID that is someone else's in the term is changed to a free one. A row marked
    `new_person` (the coordinator said so) is never matched by name; one marked `linked` was found or agreed before."""
    known = {fid: p for fid, p in book["people"].items() if not p["group"]}
    teaching = [{str(t["facultyId"]) for s in book["sections"].values() if _mine(s, scope) == mine for t in s["teaching"]} for mine in (True, False)]
    elsewhere = set(book["people"]) - (teaching[0] - teaching[1])  # everyone but who teaches only in the timetable being made again
    names = {}
    for fid, p in known.items():
        names.setdefault(plain(p["name"]), []).append(fid)
    ids = {str(r.get("faculty_id")) for r in rows}
    taken, new, unsure = ids | set(book["people"]), {}, []
    agreed = lambda r, fid: not r.get("new_person") and (r.get("linked") or not _other_department(r, known[fid]))  # noqa: E731
    settled = {fid for r in rows for fid in [str(r.get("faculty_id"))] if fid in known and plain(known[fid]["name"]) == plain(r.get("name")) and agreed(r, fid)}
    claimed, rest = set(settled), []  # the saved people that rows of this list are
    for r in rows:
        fid, name = str(r.get("faculty_id")), plain(r.get("name"))
        if fid in settled or not name:
            continue
        same = [] if r.get("new_person") else [f for f in names.get(name, []) if f not in claimed]
        if len(same) == 1 and agreed(r, same[0]):
            new[fid] = same[0]
            claimed.add(same[0])
        else:
            rest.append((r, fid, name, same))
    for r, fid, name, same in rest:
        if not same and not r.get("new_person") and name not in names:
            same = [f for n in difflib.get_close_matches(name, names, 3, 0.88) for f in names[n] if f not in claimed]
        if same:
            unsure.append((r, same))
        if fid in elsewhere or fid in claimed:  # someone else's ID
            number = max((int(m[1]) for t in taken if (m := re.fullmatch(r"T(\d+)", t))), default=0) + 1
            new[fid] = f"T{number:03d}"
            taken.add(new[fid])
    return new, unsure


def _other_department(row, person):
    """Whether the list gives a department that is not the saved one. The form on the panel fills in the branch by itself, so that
    one says nothing."""
    typed = "" if (row.get("source") or {}).get("file") == "step 6" else plain(row.get("department"))
    return bool(typed and plain(person["department"]) and typed != plain(person["department"]))


def free_rooms(book, day, start, end, kind=""):
    """(free rooms, rooms in use) between two times: names in order. `kind`: "lab" or "classroom" only."""
    day = next((d for d in _DAYS if d.casefold() == str(day).strip()[:3].casefold()), "")
    used = {room_key(r["roomId"]) for s in book["sections"].values() for c in s["classes"] if c["type"] != "activity" and c["day"] == day
            and c["start"] < end and start < c["end"] for r in c["rooms"]}
    names = sorted(r for r, doc in book["rooms"].items() if not kind or ("lab" in str(doc.get("type")).lower()) == (kind == "lab"))
    return [r for r in names if room_key(r) not in used], [r for r in names if room_key(r) in used]
