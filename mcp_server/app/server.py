"""ExamMitra read-only MCP server (Streamable HTTP, stateless, JSON) at /mcp.

Every tool: ToolAnnotations(read_only_hint=True); compact JSON; last_updated in
every result; no-match → {found: false, suggestions, reason} — never an error."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount

from .data import CACHE, parse_date, today_ist
from .resolve import norm, resolve, resolve_branch, semantic_search

RO = ToolAnnotations(read_only_hint=True, open_world_hint=False)

mcp = MCPServer("ExamMitra")


def ok(**payload):
    payload.setdefault("found", True)
    payload["last_updated"] = CACHE.last_updated()
    return payload


def miss(reason, suggestions=None):
    return {"found": False, "reason": reason, "suggestions": suggestions or [],
            "last_updated": CACHE.last_updated()}


def _papers(semester=None, branch=None, date=None):
    out = []
    for pid, p in CACHE.get("exam_papers").items():
        if semester and p["semester"] != int(semester):
            continue
        if branch and branch != "ALL" and branch not in p["branches"]:
            continue
        if date and p["date"] != date:
            continue
        out.append({k: p[k] for k in ("semester", "branch_group", "branches", "date", "day",
                                      "start_time", "end_time", "mode", "slot_info",
                                      "course_codes", "course_name", "note")})
    return sorted(out, key=lambda p: (p["date"], p["start_time"], p["branch_group"]))


# ------------------------------------------------------------- timetable
@mcp.tool(title="Get exam timetable", annotations=RO)
def get_exam_timetable(semester: int, branch: str, date: str = "") -> dict:
    """IA2 timetable for a semester + branch (CSE/AIML/ADS/DAS/ECE/EEE, aliases ok).
    Optional date (YYYY-MM-DD / today / tomorrow)."""
    br = resolve_branch(branch)
    if not br:
        return miss(f"Unknown branch {branch!r}", ["CSE", "AIML", "ADS", "DAS", "ECE", "EEE"])
    d = None
    if date:
        d = parse_date(date)
        if not d:  # don't silently ignore a bad date (QA minor #1)
            return miss(f"Could not parse date {date!r}", ["YYYY-MM-DD", "today", "tomorrow"])
    papers = _papers(semester, br, d)
    if not papers:
        return miss(f"No sem-{semester} {br} exams" + (f" on {d}" if d else ""),
                    [p["date"] for p in _papers(semester, br)][:5])
    return ok(semester=semester, branch=br, papers=papers)


@mcp.tool(title="Exams on a date", annotations=RO)
def get_exams_on_date(date: str, semester: int = 0, branch: str = "") -> dict:
    """All exams on a date (YYYY-MM-DD / today / tomorrow); optional semester/branch filter."""
    d = parse_date(date)
    if not d:
        return miss(f"Could not parse date {date!r}", ["2026-12-07 … 2026-12-15"])
    br = resolve_branch(branch) if branch else None
    papers = _papers(semester or None, br, d)
    if not papers:
        return miss(f"No exams on {d}", sorted({p["date"] for p in _papers()})[:6])
    return ok(date=d, papers=papers)


# ------------------------------------------------------------- seating
def _section_payload(code):
    s = CACHE.get("sections")[code]
    return {"section": code, "semester": s["semester"], "session": s["session"],
            "time": f"{s['start_time']}-{s['end_time']}",
            "rooms": [{"room": r["room"], "block": r["block"], "floor": r["floor"],
                       "students": r["students"]} for r in s["rooms"]],
            "total_students": s["total_students"]}


@mcp.tool(title="Exam rooms for a section", annotations=RO)
def find_exam_rooms_for_section(section: str) -> dict:
    """Room allocation for a 3rd/5th-sem section like 3CSE05 (typos/spacing ok)."""
    key, sugg = resolve("section", section)
    if not key:
        return miss(f"No section matching {section!r}", sugg)
    return ok(**_section_payload(key))


@mcp.tool(title="Exam rooms for a group", annotations=RO)
def find_exam_rooms_for_group(semester: int, branch_group: str) -> dict:
    """Morning-session room allocation for a seating group (e.g. 1st sem AIML,
    3rd sem ECE). Returns the block/floor summary plus the full room list."""
    key, sugg = resolve("seating_group", f"{semester} {branch_group}")
    if not key:
        key, sugg = resolve("seating_group", branch_group)
    if not key:
        return miss(f"No seating group for sem {semester} {branch_group!r}", sugg)
    g = CACHE.get("seating_groups")[key]
    return ok(group=g["display"], semester=g["semester"], session=g["session"],
              time=f"{g['start_time']}-{g['end_time']}",
              summary=g["block_floor_summary"],
              rooms=[{"room": r["room"], "block": r["block"], "floor": r["floor"],
                      "students": r["students"]} for r in g["rooms"]],
              total_students=g["total_students"])


@mcp.tool(title="My exam (paper + rooms)", annotations=RO)
def my_exam(semester: int, branch: str, section: str = "", date: str = "") -> dict:
    """The paper(s) a student writes that day plus their rooms. Flags online tests
    and exams with no seating data. date defaults to today (Asia/Kolkata)."""
    br = resolve_branch(branch)
    if not br:
        return miss(f"Unknown branch {branch!r}", ["CSE", "AIML", "ADS", "DAS", "ECE", "EEE"])
    d = parse_date(date) if date else today_ist().isoformat()
    papers = _papers(semester, br, d)
    if not papers:
        return miss(f"No sem-{semester} {br} exam on {d}",
                    [p["date"] for p in _papers(semester, br)][:5])
    flags, seating = [], None
    for p in papers:
        if p["mode"] == "online":
            flags.append(f"{p['course_name']} is an ONLINE test ({p['slot_info'] or 'slots TBA'}); "
                         "slot allocation and venue are not published yet.")
        if "no seating data" in (p["note"] or ""):
            flags.append(f"No seating data exists for {p['course_name']} on {d}.")
    if section:
        key, sugg = resolve("section", section)
        if key:
            seating = _section_payload(key)
        else:
            flags.append(f"Section {section!r} not found; closest: {', '.join(sugg) or 'none'}.")
    if seating is None and br:
        key, _ = resolve("seating_group", f"{semester} {br}")
        if key:
            g = CACHE.get("seating_groups")[key]
            seating = {"group": g["display"], "summary": g["block_floor_summary"],
                       "rooms_count": len(g["rooms"]), "session": g["session"],
                       "time": f"{g['start_time']}-{g['end_time']}"}
    return ok(date=d, papers=papers, seating=seating, flags=flags)


@mcp.tool(title="Room info", annotations=RO)
def get_room_info(room: str) -> dict:
    """Block, floor and who sits in a room (e.g. B1016) in each session."""
    rid = str(room or "").strip().upper().replace(" ", "")
    rooms = CACHE.get("rooms")
    if rid not in rooms:
        from rapidfuzz import process, fuzz
        best = process.extract(rid, list(rooms), scorer=fuzz.ratio, limit=5, score_cutoff=60)
        return miss(f"No room {room!r}", [b[0] for b in best])
    r = rooms[rid]
    return ok(room=rid, block=r["block"], floor=r["floor"],
              floor_inferred=r.get("floor_inferred", True),
              is_buffer=r.get("is_buffer", False), occupants=r["occupants"])


@mcp.tool(title="List sections", annotations=RO)
def list_sections(semester: int = 0, branch: str = "") -> dict:
    """List known 3rd/5th-sem sections, optionally filtered."""
    br = resolve_branch(branch) if branch else None
    secs = sorted(code for code, s in CACHE.get("sections").items()
                  if (not semester or s["semester"] == int(semester))
                  and (not br or s["dept_code"] == br))
    if not secs:
        return miss("No sections match", [])
    return ok(count=len(secs), sections=secs)


# ------------------------------------------------------------- faculty
@mcp.tool(title="Search faculty", annotations=RO)
def search_faculty(name: str = "", department: str = "", designation: str = "") -> dict:
    """Find faculty by (partial) name, department or designation. Never returns
    contact details — the directory stores none."""
    from rapidfuzz import fuzz
    fac = CACHE.get("faculty").values()
    out = []
    for f in fac:
        if department and norm(department) not in norm(f["department"]) \
                and resolve_branch(department) != f["department"]:
            continue
        if designation and norm(designation) not in norm(f["designation"]):
            continue
        score = fuzz.partial_ratio(norm(name), f["name_normalized"]) if name else 100
        if score >= 75:
            out.append((score, {"name": f["name"], "designation": f["designation"],
                                "department": f["department"]}))
    out.sort(key=lambda x: (-x[0], x[1]["name"]))
    if not out:
        return miss("No faculty matched", [])
    return ok(count=len(out), faculty=[f for _, f in out[:25]],
              note="Contact details are not stored. Visit the department office.")


@mcp.tool(title="Department heads", annotations=RO)
def get_department_heads(department: str = "") -> dict:
    """HODs / directors, optionally for one department."""
    fac = CACHE.get("faculty").values()
    heads = [{"name": f["name"], "designation": f["designation"], "department": f["department"]}
             for f in fac if f.get("is_hod") or f.get("is_director")]
    if department:
        dn = norm(department)
        br = resolve_branch(department)
        heads = [h for h in heads if dn in norm(h["department"]) or br == h["department"]]
    if not heads:
        return miss("No HOD/director records matched", [])
    return ok(count=len(heads), heads=sorted(heads, key=lambda h: h["department"]))


# ------------------------------------------------------- not-yet-available
@mcp.tool(title="Seat by roll number", annotations=RO)
def find_seat_by_roll_number(roll_no: str) -> dict:
    """Roll-number seating (not yet published)."""
    return {"found": False, "available": False,
            "reason": "Roll-number-level seating has not been published. "
                      "Please ask the student for their SECTION (e.g. 3CSE05) instead.",
            "suggestions": ["find_exam_rooms_for_section"],
            "last_updated": CACHE.last_updated()}


@mcp.tool(title="Invigilators", annotations=RO)
def get_invigilators(date: str = "", session: str = "", room: str = "") -> dict:
    """Invigilation duties (not yet published)."""
    return {"found": False, "available": False,
            "reason": "Invigilation duty data has not been provided yet.",
            "suggestions": [], "last_updated": CACHE.last_updated()}


@mcp.tool(title="Exam proctors", annotations=RO)
def get_exam_proctors(date: str = "", session: str = "", block: str = "") -> dict:
    """Exam proctors / flying squad (not yet published)."""
    return {"found": False, "available": False,
            "reason": "Proctor / flying-squad data has not been provided yet.",
            "suggestions": [], "last_updated": CACHE.last_updated()}


# ------------------------------------------------------------- search/meta
@mcp.tool(title="Search ExamMitra knowledge", annotations=RO)
def search_exammitra_knowledge(query: str, top_k: int = 6) -> dict:
    """Semantic + keyword search over all exam knowledge (timetable, seating,
    rooms, faculty lists, data gaps)."""
    hits = semantic_search(query, max(1, min(int(top_k or 6), 10)))
    if not hits:
        return miss("Nothing relevant found", [])
    return ok(count=len(hits), results=hits)


@mcp.tool(title="Data status", annotations=RO)
def data_status() -> dict:
    """Last load per dataset plus the known data gaps."""
    CACHE.ensure_fresh()
    status = {k: {"last_updated": str(v.get("last_updated")), "rows": v.get("rows")}
              for k, v in CACHE.status.items() if isinstance(v, dict)}
    gaps = [g["description"] for g in CACHE.get("data_gaps").values()]
    return ok(datasets=status, data_gaps=gaps)


# ------------------------------------------------------------- app
@mcp.custom_route("/healthz", methods=["GET"])
async def health(request: Request):
    return JSONResponse({"status": "ok"})


@asynccontextmanager
async def lifespan(app):
    CACHE.ensure_fresh()  # warm the cache at startup
    async with mcp.session_manager.run():
        yield


from mcp.server.transport_security import TransportSecuritySettings
from starlette.routing import Route


async def _health(request: Request):
    return JSONResponse({"status": "ok"})


# Cloud Run sits behind Google's frontend with its own *.run.app hostnames, so the
# SDK's DNS-rebinding Host check must allow them (it rejects with 421 otherwise).
_security = TransportSecuritySettings(
    enable_dns_rebinding_protection=False,  # IAM (run.invoker) is the access control
)

app = Starlette(
    routes=[
        Route("/healthz", _health, methods=["GET"]),
        Mount("/", app=mcp.streamable_http_app(
            streamable_http_path="/mcp", stateless_http=True, json_response=True,
            transport_security=_security)),
    ],
    lifespan=lifespan,
)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
