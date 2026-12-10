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
| TB-04 | File reader and converter | Turns any input (Excel, PDF, typed text, image) into our data format; see the sub-tickets below | Sample files give the expected rows; nothing is accepted without the checks and the coordinator's confirmation | Done |
| TB-05 | Data check and doubts | Lists gaps, hour shortages, same-name teachers, and asks | Catches the known errors in the sample data | Done |

#### TB-04 sub-tickets
Every input ends in our data format. The program checks every route's output, and the coordinator confirms. The AI proposes and never grades its own work. Conversion happens once per term, so spending tokens there is fine; chat and approvals stay cheap.

How the agent decides the route:
- File matches our template or a known layout: the program reads it, with no AI.
- New or messy Excel layout, PDF, typed text or image: the AI converts it, citing the source cell for each value; the program checks the cited cell, row counts, formats and totals.
- A program route that leaves problems sends only those rows to the AI.
- Every route ends in the same checks and the coordinator's confirmation. If the checks fail badly, the agent asks for a better file (last resort).

| Sub-ticket | File (in `timetable_agent/builder/`) | What it builds | Model needed |
|------------|------|----------------|--------------|
| TB-04a | `data_format.py` | Our format as code: row shapes for Faculty, Sections, Subjects, Rooms and Labs, with the "needed" columns | No |
| TB-04b | `row_verifier.py` | Checks any route's output: number formats, subject-code shape, theory plus lab equals total, duplicate IDs; the problems list (sheet, row, reason) | No |
| TB-04c | `file_profiler.py`, `cell_dump.py` | Describes a file (type, match with the template and known layouts); dumps every cell with its address | No |
| TB-04d | `converted_file_writer.py` | Writes the converted Excel in our format, doubtful cells coloured, with a note column | No |
| TB-04e | `template_reader.py`, `known_layout_reader.py` | Program-only reading of our template and today's faculty, subject, room and lab sheets (`9hours`, `-`, codes with `/`, group rows) | No |
| TB-04f | `correction_loop.py` | Applies the coordinator's corrections, re-checks only the changed rows, accepts a re-uploaded converted file | No |
| TB-04k | `combine_inputs.py` | Combines the results of many files: one file may hold several kinds of data and several files may hold one kind, and they can arrive in any order and on different days. Every row keeps its source (file, sheet, row). The same item in two files with different values is a conflict the coordinator settles (never silent). Keeps a checklist of what is still missing, for example "Faculty and subjects received; rooms and labs missing". | No |
| TB-04g | `ai_conversion.py` | AI conversion with cited source cells, chunking for long sheets, grounding checks, a second pass only for failed rows | Yes |
| TB-04h | `input_router.py` | The routing rules above, including escalation | Yes (agent) |
| TB-04i | `text_input_reader.py` | PDF with text, and typed text | Yes |
| TB-04j | `image_reader.py` | Images and scans: the AI marks unsure cells; the program checks totals and counts; shown beside the picture | Yes |

Order: 04a to 04f and 04k first (no AI, no cloud), then 04g to 04j (model, wired into the agent in TB-10), then a final check on the real files: 134 faculty rows, 72 subjects, 102 classrooms, 22 labs, and the 10 yellow faculty rows flagged. Tests use made-up files only.

**TB-04 result on the real files (read with no AI call):** 135 faculty rows (134 plus the duplicate teacher that TB-05 finds), 72 subjects, 102 rooms (65 class rooms and 37 lab-only rooms) and 22 labs. The faculty file gives 23 problems, 7 of them the Physics hour mismatches.

**TB-04 known limits** (the first four move to later tickets):
- The Civil sheet gives hours in brackets after each subject code, and 3 teachers' bracket hours do not add up to their theory hours. The reader drops the brackets, so this is not caught yet. TB-05.
- A very long sheet goes to the AI in one prompt (no chunking). TB-10.
- The three AI readers (`ai_conversion.py`, `text_input_reader.py`, `image_reader.py`) have only run against a pretend model. The prompts need a first run on real Gemini. TB-10.
- None of the functions is a tool the agent can call yet. TB-10.
- PDFs are read by the picture reader, not as text, because the text library is not in the requirements.
- A lab's days and times are not kept: its rooms are treated as allowed at any time, and `A922/A905` is read as two rooms.
- The 37 lab-only rooms are in the labs' room lists but have no `rooms` row (no department or seats).
- Blank because the files never give them: subject semester, short name and block size; lab batch limit; programme of the 4 P-cycle labs. They are asked, or filled with `defaults`.

#### TB-05 sub-tickets
The program finds the doubts and the agent asks them. No model or cloud is needed. One doubt covers many rows with the same trouble (for example "72 subjects have no semester"), so the coordinator answers one question per topic.

| Sub-ticket | File (in `timetable_agent/builder/`) | What it builds |
|------------|------|----------------|
| TB-05a | `known_layout_reader.py`, `row_verifier.py` and friends | Lab rooms named only in the lab grid become `rooms` rows (type lab); the hours in brackets after each subject cell are kept and checked against the weekly hours |
| TB-05b | `data_check.py` | `check(data)` lists the doubts, most serious first: blanks by column, bad numbers, odd codes, hours that do not add up, same teacher twice, same name in two departments, unknown subject codes, subjects with no teacher, lab rooms and programmes that do not exist, sections with no subjects, teacher hours that cannot cover the periods |
| TB-05c | `doubts.py` | `answer` turns a reply into a change (fill a column, set cells, remove, merge two teachers, add rows) or an "ignore, with a reason" that is remembered; `open_doubts`, `summary` and `next_questions` for the agent |

**TB-05 result on the real files:** 34 doubts (11 block the build, 23 to ask). They include the duplicate teacher, the 10 hour mismatches (7 Physics and 3 Civil), the stray `RES` code, 7 teacher subject codes that are not in the subject list, 42 subjects with no teacher listed, and 3 labs for AIML while the subjects call that programme AML.

**TB-05 known limits:**
- The hours check compares the sections' needs with the teachers' total hours. A teacher's hours are not split by subject, so a shortage in one subject is not found unless that subject has no teacher.
- Names match only after dropping titles and dots, and a shorter name matches only when it has two or more words. "A Example" and "Abhi Example" are not matched.
- Checks 5 and 8 (sections) have only run on made-up sections, because no sections file has arrived.

### Phase 3: Scheduling
| Ticket | Task | What it does | Done when | Status |
|--------|------|--------------|-----------|--------|
| TB-06 | Lab placement | Places 2-hour labs with batches and lab rooms | One programme, no clashes | Done |

#### TB-06 sub-tickets

| Ticket | File | What it does |
|--------|------|--------------|
| TB-06a | `lab_model.py` | `build_groups` turns the data into lab sessions (section, subject, batches, block size, rooms, eligible teachers); anything that cannot be matched comes back as a problem |
| TB-06b | `lab_placer.py` | `place_labs(data, sections, fixed, windows)` picks a block, a room and a teacher for each batch; batches run together when rooms and teachers allow, else one after another; a batch keeps one teacher all week; sessions of a section go on different days when possible |
| TB-06c | `lab_placer.py` | Each unplaced batch has a reason code, a reason and counts of what blocked it; `fixed` classes are kept and count as busy and towards teacher limits; the clash checker runs over the result |

**TB-06 result on the real labs and rooms (made-up sections and teachers):** 48 sections placed in 0.02 s with 0 clashes; 28 batches unplaced, all for "no room free" (CAEGL needs 48 slots, the rooms give 45).

**TB-06 known limits:**
- One greedy pass in section order. Hardest-first ordering and retries gave no better result on 540 made-up cases, so they were left out.
- Lab time windows are passed in by the caller; the three windows from the lab sheet are not stored in the data yet.
- Lab subjects are tied to labs by short name, so blank subject short names must be filled in first.
- Rooms shared by two labs are not yet understood; the reason for some unplaced batches was not checked.
- Only the clash checker rules (TT-01 to TT-12) are applied; preferred rules wait for TB-07 to TB-09.
| TB-07 | Theory placement | Fills theory around labs, teachers free and within limits | One programme, all hours placed | Done |

#### TB-07 sub-tickets

| Ticket | File | What it does |
|--------|------|--------------|
| TB-07a | `theory_model.py` | `build_theory_groups` makes one group for each theory or activity subject of a section: sessions, block size, eligible teachers and their weekly and daily limits; unmatched subjects come back as problems |
| TB-07b | `theory_placer.py` | `place_theory(data, sections, fixed)` gives each subject one teacher for the week (most spare hours first) and a block for every session, on different days when possible; English-type blocks are consecutive periods with no break |
| TB-07c | `theory_placer.py` | A subject is placed whole or not at all; each unplaced subject has a reason code (no teacher, teacher limit, no space, teacher busy, teacher over daily limit), a reason and counts; the labs from TB-06 are passed as `fixed` and the clash checker runs over the result |

**TB-07 result on the real labs (made-up theory subjects and teachers, 48 sections):** with 12 teachers for each subject, 1 of about 290 subjects was left unplaced (all teachers busy at the section's few free periods); with 8 or fewer teachers the weekly hours run out first, which the reasons show. 0 clashes, 0.05 s.

**TB-07 known limits:**
- One greedy pass; no repair that moves placed classes. The one leftover above would probably be fixed by a move, so the repair pass is first in line if real data leaves subjects unplaced.
- Rooms are left empty (TB-08). Activities are not pushed late in the day (TB-09).
- The `unavailable` column is ignored; only weekly theory hours and the daily limit limit a teacher.
- One teacher for a section's subject all week; two teachers sharing a subject in one section is not supported.
| TB-08 | Teachers and rooms | Shows teachers and gives rooms | No must rule broken | Done |

#### TB-08 sub-tickets

| Ticket | File | What it does |
|--------|------|--------------|
| TB-08a | `room_model.py` | `home_rooms` gives each section a home classroom: not a lab room, with seats for the section; own department first, then rooms with no department, then other departments; smallest room that fits; no two sections share a home |
| TB-08b | `room_placer.py` | `place_rooms(data, timetable, sections)` gives each theory class its home room, or another free classroom with enough seats when the home is busy or the section has none; a class with no room is reported; labs and activities are left alone; the clash checker runs over the result |
| TB-08c | `teacher_report.py` | `teacher_report` shows each teacher's theory and lab hours against their limits, what they teach, busiest day and flags (over the weekly or daily limit), plus teachers with no classes and classes with no teacher |

**TB-08 result on the real rooms (made-up sections, subjects and teachers, 48 sections):** all 48 sections got a home among the 65 real classrooms, nothing unplaced, 0 clashes, 0.02 s. All real classrooms have 60 seats, so the seat rules have only run on made-up rooms.

**TB-08 known limits:**
- A class with no free room is only reported; other classes are not moved to make space (TB-09).
- Floors are ignored because the data has no floor column (TT-20).
- Library, sports and the class advisor meeting get no room.
- The department match needs room departments spelled like the programmes (the real rooms use AIDS, AIML, CSE, DAS, ECE, EEE).
- A room with blank seats is taken to fit, and a note is raised.
| TB-09 | Fix suggestions | Offers ranked options when something cannot be placed | A "teacher at daily limit, others busy" case gives valid options | Done |

#### TB-09 sub-tickets

| Ticket | File | What it does |
|--------|------|--------------|
| TB-09a | `fix_moves.py` | Candidates that move things: place the stuck subject first and re-place another subject around it (with or without changing its teacher), or move one class to a time when a room is free |
| TB-09b | `fix_limits.py` | The smallest raise of a daily or weekly limit that makes the subject fit, as an exact number; and the "what is missing" statement when nothing works |
| TB-09c | `fix_options.py` | `suggest` checks every candidate on a copy (clash checker and limits), marks whether it asks first (changes a teacher, raises a limit, touches an approved section), ranks and keeps up to 3; `apply_option` and `auto_fix` (only options that ask nothing) |

**TB-09 result on the real labs (made-up theory subjects and teachers, 48 sections):** the one leftover with 12 teachers a subject got 3 valid moves that ask nothing, and `auto_fix` fixed it; with 8 teachers a subject the options are mostly limit raises, which ask first; with 30 classrooms for 48 sections, 9 of the first 10 room problems got options.

**TB-09 known limits:**
- Labs are not moved; an unplaced lab only gets a statement of what it needs.
- The room fix moves the class to another time; swapping rooms between two classes is not built.
- Slow with many problems: about 0.4 s a problem when teachers are plenty, about 2 s when they are short.
- A moved class may get a different room from the section's usual one.
- One move or swap at most; longer chains are not tried.

### Phase 4: The agent
| Ticket | Task | What it does | Done when | Status |
|--------|------|--------------|-----------|--------|
| TB-10 | Builder agent | Guides stages 0 to 4 and saves progress | A full run works locally | Done |

#### TB-10 sub-tickets

| Ticket | File | What it does |
|--------|------|--------------|
| TB-10a | `builder/builder_tools.py` | The session and its 17 steps as plain functions on a JSON state: `status`, `read_file`, `show_data`, `resolve_conflict`, `answer_doubt`, `approve_stage`, `go_back`, `place_labs`, `place_theory`, `assign_rooms`, `teacher_table`, `list_problems`, `suggest_fixes`, `apply_fix`, `auto_fix_all`, `finish`, `save_progress`/`load_progress`. A step out of order or not allowed returns `{"ok": false, "error": ...}` and nothing changes |
| TB-10b | `builder_agent/agent.py` | The ADK agent: one thin tool for each step, a short instruction, `gemini-3.8-flash` with low thinking. Uploaded files come in as artifacts; a local path is read only with `TIMETABLE_ALLOW_LOCAL_PATHS=1`. All progress lives in the session state |

Rules the tools enforce: a stage opens only after `approve_stage`; stage 0 cannot be approved while a kind of data is missing, files conflict or a blocking doubt is open; theory needs the labs first; stage 3 cannot be approved while anything is unplaced or over a limit; a fix that asks first is not applied without `confirmed`; `go_back` clears what was built after the stage.

**TB-10 result:** a full run works locally on made-up data, from an uploaded file to stage 4, with no AI call and no cloud call. On the real sample files stage 0 gives the same result as before (72 subjects, 102 rooms, 22 labs, 135 faculty, 34 doubts) and correctly refuses approval while the sections and time grid are missing.

**Fixed on the way (found by the full run):**
- Lab rooms in our own file layout were read back as one text, not a list, so labs could not find their rooms. They are lists now.
- A subject of type activity (library, sports) was reported as "no teacher". It no longer is.
- The lab placer ignored each teacher's daily limit. It now keeps within it, with a `teacher_day` reason.

**TB-10 known limits:**
- Never run against real Gemini: the instruction and the model's choice of tools are untested. This needs your OK and is the first thing to try.
- Run locally only; nothing is deployed. The student-facing agent in `agent.py` is untouched.
- Approving a stage approves all sections; approving single sections comes with the grid (TB-11). Who may use the agent is not checked yet (TB-13).
- `finish` says reports and publishing are not built (TB-12, TB-13).
- Going back to stage 2 or 3 drops fixes applied in stage 3.
- ADK is not in the test environment's own packages, so the agent tests are skipped there; run them with the repo `.venv` packages on `PYTHONPATH`.

| Ticket | Task | What it does | Done when | Status |
|--------|------|--------------|-----------|--------|
| TB-11 | Grid and approvals | Coloured grid; approve, change, redo affected sections | Next stage opens only after approval | Done, except the screen method (TB-03) |

#### TB-11 sub-tickets

| Ticket | File | What it does |
|--------|------|--------------|
| TB-11a | `grid_view.py` | `section_grid` gives one section's week as data (days across, periods down, a coloured cell for lab, theory, activity, clash or free, with teachers, rooms and batches; unplaced items listed beside it); `grid_text` gives the same as a text table for the chat |
| TB-11b | `builder_tools.py` | `approve_sections` and `unapprove_sections` (stage 3 only; a section with something unplaced, a clash or a teacher over a limit is refused with the reason); stage 3 cannot be approved until every section is approved; going back below stage 3 clears the approvals |
| TB-11c | `section_edit.py`, `builder_tools.py` | `move_class` moves one class to another block (theory gets a room again, a lab keeps its rooms), and `redo_sections` places named sections again with the others kept; both are checked, refused when they would clash or break a limit, and ask first on an approved section, which then needs approving again; `affected_sections` names the sections that share a teacher |

**TB-11 result:** the whole flow works on made-up data through the tools and the agent: show a section's grid, approve sections one by one, move a class, redo a section, then approve stage 3.

**TB-11 known limits:**
- The screen method for the coloured grid is not decided (TB-03 was skipped). The grid is plain data with colours plus a markdown text table, so any method can show it.
- Move and redo work in stage 3 only. Fixes applied there are lost if the coordinator goes back to stage 2 or earlier.
- A moved lab keeps its rooms and teachers; only a clash or limit break stops it, so moving a lab into a time when its room is busy is refused rather than re-roomed.

| Ticket | Task | What it does | Done when | Status |
|--------|------|--------------|-----------|--------|
| TB-12 | Reports | Section, faculty, department and master timetables | Match the university's format | Done |

#### TB-12 sub-tickets

| Ticket | File | What it does |
|--------|------|--------------|
| TB-12a | `reports.py` | `class_sheet`: one section in the university's class layout: header (school, department, academic year, semester, class advisor, section, semester dates), days down with a room row over a subject row, short and lunch breaks as merged columns, two-period classes merged, the Course Allocation table with teachers, footnotes for activities, and the signature line |
| TB-12b | `reports.py` | `master_sheet`: one programme and year, a block for each day with a row for each section, and a Room column at the start and after each break (the class room is shown before a lab room); `faculty_sheet`: one teacher's week with theory, practical and total workload |
| TB-12c | `reports.py`, `builder_tools.py`, `builder_agent/agent.py` | `write_reports` writes one sheet per section, programme or teacher (all when none named); the `make_reports` tool writes the Excel file, says which sections are not approved yet, and the agent hands it to the coordinator as a download |

**TB-12 result:** the three layouts follow the university's files (`2026 Batch I semester class timetable`, `Master TT_*`, `Individual Faculty TT_Format`). Period times come from the time grid, so the 1st year (8:30 start) and the 2nd year (9:00 start) both come out right.

**TB-12 known limits:**
- Header details we do not hold (school, class advisor, semester dates) are given when the report is made and are blank otherwise.
- The master shows one room for each half of the day, from the first class in that half.
- The layout was compared with the samples by eye, not cell by cell, and has not been opened in Excel itself.
- No PDF print version is made.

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
- Report downloads from Gemini Enterprise: built (TB-12) but not tested there.
- Clashes with 3rd and 4th year classes are not covered yet.

## Where we stand
- **Builder agent (high-code, for coordinators)** in `builder_agent/`, with its programs in `builder/`: TB-01, TB-02 and TB-04 to TB-12 are done. A full run works locally on made-up data: read files, check data and ask doubts, place labs and theory, give rooms, fix problems, review sections on a grid, approve them, and make the class, master and faculty timetables as Excel. All tests pass.
- Not yet tried: real Gemini (needs approval), the real sections file (waiting on the university), and the screen inside Gemini Enterprise (TB-03).
- Not yet built: publishing and access (TB-13). Nothing of the builder is deployed.
- **Student and faculty chat agent:** the no-code agent in Gemini Enterprise answers from the MCP server, which reads the published timetable in Firestore. The high-code placeholder in `timetable_agent/agent.py` is unchanged.
