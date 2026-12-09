# Timetable Builder Agent (high code): plan

Living document. Last updated 8 Dec 2026.

## Purpose
Timetable coordinators now build timetables by hand. The agent creates and arranges them in clear steps, from files or typed text.

## Decisions
| # | Decision |
|---|----------|
| 1 | The agent must be highly usable and efficient: low token use and fast responses. |
| 2 | Users are timetable coordinators. Students and faculty keep using the no-code chat agent. |
| 3 | Scope now: 1st and 2nd year, starting with Semester 1. |
| 4 | The agent assigns teachers to sections, only from those who teach the subject; the coordinator approves. |
| 5 | If data is missing or in doubt, the agent asks at once. It does not guess. |
| 6 | The screen is Gemini Enterprise, with a coloured timetable grid (for example green filled, red conflict). |
| 7 | Work happens in stages: fill the blocks with subjects and labs, assign teachers, then doubts and approval. |
| 8 | A program draws the grid, not the AI. |
| 9 | After a change, redo only the affected sections. |
| 10 | Model: `gemini-3.8-flash`, short instructions, low thinking. |
| 11 | Speed and token savings must not change the core functionality. |
| 12 | Teaching limits are given at the start, with the other data. |
| 13 | A program (solver) places classes; the AI talks and explains. Publishing needs a person's approval. (From the PRD.) |

## Steps the faculty follow today
1. Collect faculty details: name, designation, theory and lab hours allotted.
2. Collect sections by year, semester, department and cycle.
3. Frame the empty timetable: sections, times, breaks.
4. List theory and lab subjects with credits and weekly hours.
5. Collect class and lab rooms from departments.
6. Allot classrooms by year and department.
7. Allot labs by class and subject, with rooms.
8. Allot theory subjects to each class.
9. Timetable ready with theory and lab.
10. Allot faculty.
11. Allot rooms for theory classes.
12. Reports: section, department, faculty and master timetable.

## Agent stages
| Stage | What the agent does | What the coordinator does |
|-------|---------------------|---------------------------|
| 0. Collect data | Reads files, shows what it understood, lists gaps | Uploads, answers doubts |
| 1. Fill blocks | Places labs, then theory, keeping teachers free | Reviews the grid |
| 2. Teachers and rooms | Adds teachers and rooms, marks clashes | Reviews |
| 3. Doubts and approval | Lists open problems and unmet preferred rules | Fixes, changes, approves |
| 4. Finish | Makes reports, publishes | Downloads, publishes |

The next stage opens only after approval. Progress is saved.

## Architecture
```
Coordinator
    |
Gemini Enterprise (chat, file upload, grid, buttons)
    |
Timetable builder agent (Google ADK, gemini-3.8-flash)
    |
Programs: read files, check data, scheduler, clash check,
          draw grid, approvals, reports, publish
    |
Firestore (master data, drafts, published, history)
    |  published only
MCP server (read only) -> no-code chat agent for students and faculty
```

- Coordinators only; each program checks who is asking.
- Every version is kept, so we can go back.
- The clash check covers the whole timetable, even when only some sections are redone.
- Build and test in the trial project first. SNPSU only with approval.

## When something cannot be placed
Programs find and clash-check the options; the agent explains them and ranks the best first.

| Situation | What the agent does |
|-----------|---------------------|
| Another free time works, while building | Fixes it itself |
| The fix moves something already approved | Asks first |
| The fix changes a teacher or breaks a limit | Asks first |
| No option works | Says why and what is needed |

It asks the coordinator, not the teachers. It can draft a message for a teacher.

## Rules (proposed split, university to confirm)
| Rule | Meaning | Type |
|------|---------|------|
| TT-01 to 03 | No teacher, section, room or lab in two places at once | Must |
| TT-04 to 06 | Weekly hours given, eligible teacher, workload limits | Must |
| TT-07 to 10 | Lab suitability, cycles, programme rules, timings, breaks, shared resources | Must |
| TT-11 | English as two consecutive hours | Must |
| TT-12 | Do not merge independent sections | Must |
| TT-13, 14 | Avoid back-to-back teaching without an official break | Preferred |
| TT-15 | No theory on Friday afternoon | Preferred |
| TT-16 | Library, sports and CAM late in the day | Preferred |
| TT-17, 18 | A teaching-free day; fair share of early and late periods | Preferred |
| TT-19, 20 | Few room changes; same floor | Preferred |
| TT-21 | Teacher requests | Preferred; must once the coordinator approves one |

## Proposed, not agreed yet
- One agent with no sub-agents. File reading is a tool that uses AI only for messy files.
- Programs read files that are in our fixed format.
- Simple actions such as "Approve" skip the AI.
- Targets:

| Action | Target |
|--------|--------|
| Normal reply | under 5 s |
| Show a section's grid | under 5 s |
| Approve or move to next stage | under 3 s |
| Build a full draft | set after measuring; show progress |
| Tokens | measure from the first version, then limit |

## Tickets
Each ticket starts with a failing test.

### Phase 1: Foundation
| Ticket | Task | What it does | Done when | Status |
|--------|------|--------------|-----------|--------|
| TB-01 | Data format | Fixes what we collect: faculty, limits, sections, subjects, hours, rooms, labs, who teaches what | Sample files fit it | Done: [data format](timetable-data-format.md) |
| TB-02 | Clash and rule checker | Finds teacher, section and room clashes, limit breaks, missing hours | Finds the known clashes in today's timetables | Done: `timetable_agent/builder/checker.py` |
| TB-03 | GE screen test | Tries the coloured grid and buttons in the trial project | We know which screen method works | To do |

### Phase 2: Data in
| Ticket | Task | What it does | Done when | Status |
|--------|------|--------------|-----------|--------|
| TB-04 | File reader | Reads Excel, PDF or typed text | Sample files are read correctly | To do |
| TB-05 | Data check and doubts | Lists gaps, hour shortages, same-name teachers, and asks | Catches the known errors in the sample data | To do |

### Phase 3: Scheduling
| Ticket | Task | What it does | Done when | Status |
|--------|------|--------------|-----------|--------|
| TB-06 | Lab placement | Places 2-hour labs with batches and lab rooms | One programme, no clashes | To do |
| TB-07 | Theory placement | Fills theory around labs, teachers free and within limits | One programme, all hours placed | To do |
| TB-08 | Teachers and rooms | Shows teachers and gives rooms | No must rule broken | To do |
| TB-09 | Fix suggestions | Offers ranked options when something cannot be placed | A "teacher at daily limit, others busy" case gives valid options | To do |

### Phase 4: The agent
| Ticket | Task | What it does | Done when | Status |
|--------|------|--------------|-----------|--------|
| TB-10 | Builder agent | Guides stages 0 to 4 and saves progress | A full run works locally | To do |
| TB-11 | Grid and approvals | Coloured grid; approve, change, redo affected sections | Next stage opens only after approval | To do |
| TB-12 | Reports | Section, faculty, department and master timetables | Match the university's format | To do |

### Phase 5: Go live
| Ticket | Task | What it does | Done when | Status |
|--------|------|--------------|-----------|--------|
| TB-13 | Publish and access | Publishes approved versions; coordinators only; roll back | The student chat agent shows the new timetable | To do |
| TB-14 | Full run and tuning | All Semester 1 sections, then 2nd year; measures time and tokens | Targets met; coordinator accepts | To do |
| TB-15 | Deploy to SNPSU | Moves from trial to the university, with approval | Coordinator uses it | To do |

Start with TB-01, TB-02 and TB-03.

## Open items
- Teaching limit values, room list, lab list and teacher IDs from the university.
- Confirmation of the must and preferred rules.
- Result of TB-03 (it affects TB-11). Rich screens may need the agent registered as "A2A".
- Time to schedule all sections: not measured.
- Report downloads from Gemini Enterprise: not tested.
- Clashes with 3rd and 4th year classes are not covered yet.

## Where we stand
- High-code agent: placeholder only, no tools.
- Timetable data: served by the MCP server from Firestore.
