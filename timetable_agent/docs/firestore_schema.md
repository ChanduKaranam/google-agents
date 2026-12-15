# Timetable database schema (version 2)

**Status:** draft for review. Nothing in this document has been loaded or coded yet.

| | |
|---|---|
| Project | `ge-standard-trail` |
| Database | `timetable-agent` (Firestore, Native mode) |
| Region | `asia-south1` |
| Protection | Deletion protection and point-in-time recovery are on |

All names, IDs and rooms in the examples are made up.

## 1. Main ideas

- Data is kept by **term**, one for each semester start, such as September 2026. A term covers all years and semesters.
- Each term has numbered **versions**. A version is a complete timetable, not a set of changes.
- **Only one version of one term is published at a time.** All others are drafts or archived.
- **Master data** (faculty, rooms, subjects) is shared by all terms. Each version keeps its own copy of what it used.
- Differences between versions are worked out by comparing them. They are not stored.

## 2. Layout

```
meta/published                              which version is live

faculty/{facultyId}                         shared master data
rooms/{roomId}
subjects/{subjectId}

terms/{termId}                              for example 2026-09
  sections/{sectionCode}                    inputs for this term
  facultyLoad/{facultyId}
  periodGrids/{gridId}
  rules/{ruleId}

  versions/{versionNo}                      one complete timetable
    sections/{sectionCode}                  the timetable itself
    faculty/{facultyId}                     copies of what this version used
    rooms/{roomId}
    subjects/{subjectId}
    periodGrids/{gridId}
    rules/{ruleId}
    issues/{issueId}                        problems and questions found

publishLog/{logId}                          history of publishing and rollback
```

## 3. Conventions

| Item | Format | Example |
|---|---|---|
| Term ID | `YYYY-MM` of the semester start | `2026-09` |
| Version ID | Number, starting at 1 in each term | `3` |
| Section code | As printed on the timetable, no spaces | `1CSE01` |
| Room ID | Upper case, no spaces or hyphens | `A901` |
| Day | `MON` to `SAT` | `MON` |
| Time of day | 24-hour text | `13:45` |
| Date | Text | `2026-09-07` |
| Date and time | Firestore timestamp | |
| Lab batch | `B1`, `B2`, `B3`, or empty for the whole section | `B1` |

## 4. Shared master data

### `faculty/{facultyId}`

The ID is the `faculty_id` from the faculty list.

| Field | Type | Required | Notes |
|---|---|---|---|
| `fullName` | text | yes | Official name |
| `department` | text | yes | |
| `aliases` | list of text | no | Other spellings, added only after the coordinator confirms |
| `kind` | `person` or `group` | yes | `group` covers entries such as an outside training team. Groups are left out of clash checks |
| `employment` | `full_time`, `part_time`, `visiting` | yes | |
| `maxHoursPerWeek` | number | no | Only if different from the general rule |
| `theoryHours`, `labHours` | number | no | The most hours a week, written only when the coordinator gave them. They count over all branches and years |
| `email` | text | no | Needed later if faculty sign in |
| `active` | true/false | yes | People who leave are made inactive, not deleted |

```json
{"fullName": "Dr. Sample Teacher", "department": "CSE", "aliases": ["Sample Teacher"],
 "kind": "person", "employment": "full_time", "active": true}
```

### `rooms/{roomId}`

| Field | Type | Required | Notes |
|---|---|---|---|
| `block` | text | no | |
| `floor` | text | no | Text, so `G` works |
| `capacity` | number | no | |
| `type` | `classroom` or `lab` | yes | |
| `labSubjects` | list of subject IDs | no | Learned from timetables and confirmed by the coordinator |
| `active` | true/false | yes | |

### `subjects/{subjectId}`

The ID is the short code printed on the timetable, such as `MAT` or `MATL`. A theory subject and its lab can share a course code, so the course code is not used as the ID.

| Field | Type | Required | Notes |
|---|---|---|---|
| `name` | text | yes | |
| `courseCode` | text | no | |
| `type` | `theory`, `lab`, `activity` | yes | `activity` covers library, sports and class advisor meeting |
| `credits` | number | no | |
| `hoursPerWeek` | number | no | Needed for generation |

## 5. Term and its inputs

### `terms/{termId}`

| Field | Type | Notes |
|---|---|---|
| `label` | text | "September 2026" |
| `academicYear` | text | "2026-27" |
| `startDate`, `endDate` | date | Semester dates |
| `lastVersionNo` | number | Used to number the next version |

### `terms/{termId}/sections/{sectionCode}`

| Field | Type | Required | Notes |
|---|---|---|---|
| `programme` | text | yes | `CSE`, `ECE`, `AIML` and so on. Short forms in section codes (`AML`, `ADS`) map to one programme name |
| `year`, `semester` | number | yes | |
| `strength` | number | no | Count only. No student names or emails |
| `roomId` | room ID | no | Allotted classroom |
| `cycle` | `physics`, `electronics` or empty | no | |
| `batches` | list | no | `["B1", "B2"]` |
| `classAdvisorId` | faculty ID | no | |
| `periodGridId` | grid ID | yes | |

### `terms/{termId}/facultyLoad/{facultyId}`

Who can teach what in this term.

| Field | Type | Notes |
|---|---|---|
| `subjects` | list of `{subjectId, hoursPerWeek}` | The subjects this person is eligible for |
| `availability` | list of `{day, start, end}` | Only for part-time or visiting faculty. Empty means always available |

### `terms/{termId}/periodGrids/{gridId}`

Year groups can have different timings.

| Field | Type | Notes |
|---|---|---|
| `years` | list of numbers | `[1]` |
| `days` | list | `["MON", "TUE", "WED", "THU", "FRI"]` |
| `periods` | list of `{no, start, end}` | |
| `breaks` | list of `{name, start, end}` | Tea and lunch |

First year, taken from the timetables:

| Period | 1 | 2 | Tea | 3 | 4 | Lunch | 5 | 6 | 7 |
|---|---|---|---|---|---|---|---|---|---|
| Start | 08:30 | 09:30 | 10:30 | 10:45 | 11:45 | 12:45 | 13:45 | 14:40 | 15:35 |
| End | 09:30 | 10:30 | 10:45 | 11:45 | 12:45 | 13:45 | 14:40 | 15:35 | 16:30 |

### `terms/{termId}/rules/{ruleId}`

| Field | Type | Notes |
|---|---|---|
| `text` | text | The rule in plain words |
| `level` | `mandatory` or `preference` | |
| `params` | map | For example `{"maxHoursPerDay": 6}` |
| `enabled` | true/false | |

A new term starts with a copy of the previous term's period grids and rules.

## 6. Versions

### `terms/{termId}/versions/{versionNo}`

| Field | Type | Notes |
|---|---|---|
| `status` | `draft`, `published`, `archived` | |
| `source` | `import`, `generate`, `edit` | How the draft was made |
| `basedOn` | `{termId, versionNo}` or empty | Version the draft was copied from |
| `note` | text | What changed and why |
| `sourceFiles` | list of text | Names of uploaded files |
| `effectiveFrom` | date | |
| `createdBy`, `createdAt` | text, timestamp | |
| `approvedBy`, `approvedAt` | text, timestamp | Empty for drafts |
| `counts` | map | Sections, classes, open issues |

### `.../versions/{versionNo}/sections/{sectionCode}`

One document holds a section's details and its whole week.

| Field | Type | Notes |
|---|---|---|
| `programme`, `year`, `semester`, `cycle`, `strength`, `batches`, `classAdvisorId`, `periodGridId` | as above | Copied from the term inputs |
| `teaching` | list of `{subjectId, batch, facultyId}` | One teacher for a section's subject all week; one for each lab batch |
| `classes` | list, see below | |

Each entry in `classes`:

| Field | Type | Notes |
|---|---|---|
| `day` | text | |
| `periods` | list of numbers | A lab block is one entry with two periods |
| `start`, `end` | time | |
| `subjectId` | subject ID | |
| `batch` | text, optional | Set only when one batch alone attends this class, such as when batches have different labs |
| `rooms` | list of `{batch, roomId}` | One entry for the whole section, or one for each batch |

```json
{
  "programme": "CSE", "year": 1, "semester": 1, "cycle": "physics",
  "batches": ["B1", "B2"], "periodGridId": "first-year",
  "teaching": [
    {"subjectId": "MAT", "batch": "", "facultyId": "F001"},
    {"subjectId": "PSCL", "batch": "B1", "facultyId": "F002"},
    {"subjectId": "PSCL", "batch": "B2", "facultyId": "F003"}
  ],
  "classes": [
    {"day": "MON", "periods": [1, 2], "start": "08:30", "end": "10:30", "subjectId": "PSCL",
     "rooms": [{"batch": "B1", "roomId": "A922"}, {"batch": "B2", "roomId": "A905"}]},
    {"day": "MON", "periods": [3], "start": "10:45", "end": "11:45", "subjectId": "MAT",
     "rooms": [{"batch": "", "roomId": "A901"}]}
  ]
}
```

- A subject with no teacher in `teaching` shows as "not assigned". A teacher is never guessed and presented as fact.
- A faculty timetable is found by searching the sections of the published version. It is not stored separately.

### Copies inside a version

`faculty`, `rooms`, `subjects`, `periodGrids` and `rules` under a version have the same fields as above. They keep old versions unchanged when master data is edited.

### `.../versions/{versionNo}/issues/{issueId}`

| Field | Type | Notes |
|---|---|---|
| `severity` | `blocking` or `warning` | |
| `type` | text | `clash`, `missing_room`, `source_conflict`, `unknown_faculty` and so on |
| `sectionCode`, `day`, `periods` | | Where it is, if it applies |
| `detail` | text | |
| `source` | map | File, sheet and cell |
| `status` | `open`, `resolved`, `accepted` | `accepted` is only for warnings |
| `answer`, `answeredBy` | text | The coordinator's decision |

## 7. Publishing

### `meta/published`

| Field | Type |
|---|---|
| `termId`, `versionNo` | which version is live |
| `publishedAt`, `publishedBy` | timestamp, text |

This document decides what is live. The `status` field on versions is changed in the same transaction, so the two always agree.

### `publishLog/{logId}`

| Field | Notes |
|---|---|
| `action` | `publish` or `rollback` |
| `from`, `to` | `{termId, versionNo}` |
| `by`, `at` | Who and when |

### Life of a version

```
draft ── approve and publish ──> published ── another version is published ──> archived
                                     ^                                           |
                                     └──────────────── rollback ─────────────────┘
```

### Rules

1. Only a draft can be edited. Published and archived versions never change.
2. A draft can be published only with no open blocking issues.
3. The coordinator sees the differences from the live version before approving.
4. **Outdated drafts are blocked.** If the live version belongs to the same term and is not the one the draft was based on, the draft must be redone on the live version.
5. **Rollback** publishes an archived version again, after showing the differences and getting approval.
6. Publishing changes `meta/published`, both versions' status and the log in one transaction.

Firestore does not enforce these rules itself. The builder's code must, and tests must prove it.

## 8. Checks before publishing

| Check | Severity |
|---|---|
| A faculty member, section, room or lab is booked twice at overlapping times | blocking |
| Unknown faculty, room, subject or section | blocking |
| Two source files disagree | blocking until the coordinator answers |
| A lab block is not two periods without a break | blocking |
| A subject does not get its weekly hours | blocking |
| A teacher is not eligible, is over a work limit, or is outside their availability | blocking |
| A class has no room | warning |
| A subject has no teacher assigned | warning for imported timetables, blocking for generated ones |
| Scheduling preferences are not met | warning |

## 9. How the MCP server will use this

The MCP only reads:

1. `meta/published`
2. the sections of that version
3. the faculty, subject and room copies inside that version

It never reads drafts, term inputs or shared master data. User accounts for sign-in are not designed yet, because the pilot has no sign-in.

## 10. Please review

| # | Question | Assumed for now |
|---|---|---|
| 1 | Is the short code (`MAT`) unique across all years and syllabus schemes? | Yes. If not, the ID needs the scheme or semester added |
| 2 | Will the faculty list always give a stable `faculty_id`? | Yes |
| 3 | General workload limits: 6 hours a day? A weekly limit? | 6 a day, no general weekly limit |
| 4 | "At most 2 labs a day": mandatory or preference? | Not decided |
| 5 | Is any teaching on Saturday? | No |
| 6 | Should a version be able to start on a future date, switching automatically? | No. It goes live when published |
| 7 | Should the checks in section 8 have these severities? | As listed |

## 11. Left for later

- Which subjects each department and semester studies. Needed for generation.
- Period timings for higher semesters, which start at 9:00.
- Access for the MCP server and the builder to this database.
- Storing the uploaded files themselves.
- User accounts and sign-in.
