# Timetable rules

These are the university's rules, and the **only** rules the Timetable Builder uses. The code for them is in
`timetable_builder/engine/scheduling/rules.py`; change a rule there and here together.

Status: ✅ checked by the program · 🟡 partly · ⬜ not built yet

## Must (never broken)

| # | Rule | Status | Where |
|---|------|--------|-------|
| M1 | No faculty member is double-booked | ✅ | step 6, moves |
| M1 | No section is double-booked | ✅ | step 4, moves |
| M1 | No room or lab is double-booked | 🟡 each section has its own classroom; lab rooms not given yet | step 5 |
| M2 | Every subject gets its weekly periods | ✅ | step 4 |
| M2 | Only eligible faculty teach a subject (the subjects in their faculty row) | ✅ | step 6 |
| M2 | Faculty stay within their weekly hours (theory and lab hours in the faculty file) | ✅ | step 6 |
| M3 | Lab suitability, cycles, programme rules | 🟡 cycles and programmes filter the subjects; lab suitability not built | step 4 |
| M3 | Timings and breaks: no class runs across a break | ✅ | steps 2, 4 |
| M3 | Shared resources | ⬜ | |
| M4 | A lab is 2 periods in a row, with no break between | ✅ | step 4, moves |
| M5 | Independent sections are not merged | ✅ (each section has its own week) | |
| M6 | A faculty member teaches at most 6 periods a day | ✅ | step 6, moves |
| M6 | A faculty member has at most 2 labs a day | ✅ | step 6, moves |
| M7 | Part-time / visiting faculty only in their available days and times | ⬜ needs an availability column in the faculty file (for example `Mon-Wed 14:00-17:00`) | |

## Preferred (kept when the week allows; reported when not)

| # | Rule | Status |
|---|------|--------|
| P1 | No back-to-back teaching for a faculty member unless an official break separates the classes | ⬜ |
| P2 | No theory on Friday afternoon (labs are fine) — whether this is a must is still to be confirmed | ✅ |
| P3 | Library, sports and CAM in the late afternoon (the last two periods) | ✅ |
| P3a | Labs after lunch, theory in the morning (added 13 Dec 2026, asked for by the coordinator). A lab goes in the morning when no lab room is free after lunch; the afternoons are shared out between the sections | ✅ steps 4, 5, 6; the panel says how many labs are after lunch |
| P4 | One teaching-free day per faculty member; a fair share of early and late periods | ⬜ |
| P5 | Fewer room changes, same floor, faculty requests | ⬜ |

## How classes are allocated

| Rule | Status |
|------|--------|
| Order: labs, then theory, then faculty, then classrooms, then check and improve | ✅ steps 4 (labs first), 5, 6 |
| Dedicated and shared classrooms; labs serving several subjects and departments | 🟡 own classroom per section |
| Overlapping times across year grids; first year starts 8:30, higher semesters 9:00 | ✅ each year has its own times (step 2) |
| First year first | ⬜ one year at a time for now |
| Cycles are configurable | ✅ |

## Layout choices (not rules)

When several times are allowed, the program picks so the week looks even. These are choices, never reported as broken:
a subject on a different day each time, labs on different days, days kept even, each section starting on a different
day, free periods left at the end of the day.

## Removed on 11 Dec 2026

These were in the code before but are not in the university's list, so they are gone: English as one 2-period block
(a subject can still ask for it with its "Block periods" column), labs starting only at a session start, one lab a day per
section, a subject at most once a day, Friday afternoon fully free, and the coordinator's own typed rules.
