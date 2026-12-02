"""Streamable-HTTP MCP client test: initialize, tools/list (readOnlyHint on every
tool), and the golden tools/call checks against live data."""

import asyncio
import json
import re
import sys

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

URL = "http://127.0.0.1:8787/mcp"
FAIL = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAIL.append(name)


def body(result):
    return json.loads(result.content[0].text)


async def main():
    async with streamable_http_client(URL) as (r, w):
        async with ClientSession(r, w) as s:
            init = await s.initialize()
            check("initialize", init.server_info.name == "ExamMitra", str(init.server_info))

            tools = (await s.list_tools()).tools
            check("tool count < 20", 0 < len(tools) < 20, str(len(tools)))
            check("all readOnlyHint", all(t.annotations and t.annotations.read_only_hint
                                          for t in tools),
                  str([t.name for t in tools if not (t.annotations and t.annotations.read_only_hint)]))

            d = body(await s.call_tool("find_exam_rooms_for_section", {"section": "3CSE05"}))
            rooms = [r["room"] for r in d.get("rooms", [])]
            check("3CSE05 -> A313,A319,A325", rooms == ["A313", "A319", "A325"], str(rooms))

            d = body(await s.call_tool("find_exam_rooms_for_section", {"section": "3 cse 5"}))
            check("typo '3 cse 5' resolves", d.get("found") and d.get("section") == "3CSE05", str(d)[:120])

            d = body(await s.call_tool("find_exam_rooms_for_group",
                                       {"semester": 1, "branch_group": "AIML"}))
            check("1 AIML 29 rooms", d.get("found") and len(d.get("rooms", [])) == 29,
                  str(d.get("summary")))
            check("1 AIML summary B615–B1016 floors 6–10",
                  "B615" in d.get("summary", "") and "B1016" in d.get("summary", "")
                  and "6–10" in d.get("summary", ""), d.get("summary", ""))

            d = body(await s.call_tool("get_room_info", {"room": "B1016"}))
            occ = {(o["session"], o["section_or_group"], o["students"]) for o in d.get("occupants", [])}
            check("B1016 morning 1AIML(7)+5ECE(23), afternoon 5AIML07",
                  ("Morning", "1st Sem AIML", 7) in occ and ("Morning", "5th Sem ECE", 23) in occ
                  and any(o[0] == "Afternoon" and o[1] == "5AIML07" for o in occ), str(occ))

            d = body(await s.call_tool("get_exam_timetable",
                                       {"semester": 5, "branch": "ECE", "date": "2026-12-09"}))
            p = (d.get("papers") or [{}])[0]
            check("5ECE 9Dec Microwave 10:00-11:30",
                  p.get("course_name") == "Microwave and Antenna Propagation"
                  and p.get("start_time") == "10:00" and p.get("end_time") == "11:30", str(p)[:150])

            d = body(await s.call_tool("get_exam_timetable",
                                       {"semester": 3, "branch": "cse-ds", "date": "2026-12-11"}))
            p = (d.get("papers") or [{}])[0]
            check("3 'cse-ds' 11Dec DBMS 14:00-15:30 (alias works)",
                  p.get("course_name") == "Database Management System"
                  and p.get("start_time") == "14:00", str(p)[:150])

            d = body(await s.call_tool("find_exam_rooms_for_section",
                                       {"section": "'; DROP TABLE sections;--"}))
            check("injection string -> found:false (no error)", d.get("found") is False, str(d)[:120])

            d = body(await s.call_tool("find_seat_by_roll_number", {"roll_no": "1SG23CS001"}))
            check("roll-no -> available:false + ask-for-section",
                  d.get("available") is False and "SECTION" in d.get("reason", "").upper(), str(d)[:150])

            d = body(await s.call_tool("search_faculty", {"department": "CSE", "name": "raghavendra"}))
            blob = json.dumps(d)
            check("faculty search works", d.get("found") and d.get("count", 0) >= 1, blob[:120])
            check("no 10-digit numbers in faculty output", not re.search(r"\d{10}", blob), "")

            d = body(await s.call_tool("my_exam",
                                       {"semester": 3, "branch": "CSE", "section": "3CSE05",
                                        "date": "2026-12-11"}))
            check("my_exam 3CSE05 11Dec: paper+rooms",
                  d.get("found") and d["papers"][0]["course_name"] == "Database Management System"
                  and d.get("seating", {}).get("rooms"), str(d)[:150])

            d = body(await s.call_tool("search_exammitra_knowledge",
                                       {"query": "where does 3cse05 write the exam"}))
            check("semantic search returns hits", d.get("found") and d.get("count", 0) >= 1,
                  str(d)[:120])

            d = body(await s.call_tool("data_status", {}))
            check("data_status has datasets+gaps",
                  d.get("datasets") and len(d.get("data_gaps", [])) >= 7, str(d)[:120])

    print("\n" + ("ALL PASS" if not FAIL else f"FAILURES: {FAIL}"))
    sys.exit(1 if FAIL else 0)


asyncio.run(main())
