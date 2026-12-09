# Timetable builder: data format (TB-01)

What the agent collects before it builds a timetable. Draft of 8 Dec 2026. Examples are made up.

The coordinator may upload their own files or type the details. The agent converts them to this format, shows what it understood and asks about gaps.

## General rules
- Every teacher has one ID, used everywhere. Two people with the same name get different IDs.
- Unknown values stay blank. The agent asks; it does not guess.
- Values are kept as given. Doubtful ones are marked for confirmation.

"Needed" below: **Yes** means the agent cannot build without it.

## 1. Faculty
| Column | Needed | Example |
|--------|--------|---------|
| Faculty ID | Yes | T001 |
| Name | Yes | Dr. A. Example |
| Department | Yes | Mathematics |
| Designation | Yes | Assistant Professor |
| Theory subjects (codes) | Yes | MAT |
| Lab subjects (codes) | Yes, if any | MATL |
| Theory hours a week (the teacher's limit) | Yes | 9 |
| Lab hours a week (the teacher's limit) | Yes | 6 |
| Group inside a department, such as KANNADA | No | KANNADA |
| Total hours in the file (kept so theory + lab can be checked) | No | 15 |
| Hours written in brackets after each theory subject cell, as a list | No | 3, 6, 4 |
| Hours written in brackets after each lab subject cell, as a list | No | 2, 2 |
| Maximum hours a day | No (not in the files received) | 4 |
| Unavailable day and time | No | Fri after 1:45 |

Teaching limits are per teacher: the weekly theory and lab hours in the faculty file.

## 2. Sections
| Column | Needed | Example |
|--------|--------|---------|
| Section | Yes | 1CSE01 |
| Programme | Yes | CSE |
| Year and semester | Yes | 1, 1 |
| Cycle (1st year) | Yes | Physics |
| Number of students | Yes | 60 |
| Lab batches | Yes | B1, B2 |

If sections are not decided, the agent takes the student count and section size, suggests sections, and the coordinator confirms.

## 3. Subjects
| Column | Needed | Example |
|--------|--------|---------|
| Programme, cycle, semester | Yes | CSE, Physics, 1 |
| Subject code | Yes | (university code) |
| Short name | Yes | MAT |
| Name | Yes | Mathematics I |
| Type: theory, lab or activity | Yes | theory |
| Credits | No | 4 |
| Periods a week | Yes | 3 |
| Periods in one block | Yes | 1 (lab: 2) |

Library, Sports and class advisor meeting are listed as activities.

## 4. Rooms
| Column | Needed | Example |
|--------|--------|---------|
| Room | Yes | A101 |
| Type: class or lab | Yes | Class |
| Department | Yes | CSE |
| Seats | Yes | 60 |

## 5. Labs
| Column | Needed | Example |
|--------|--------|---------|
| Lab name and short name | Yes | Mathematics lab, MATL |
| Programme and cycle | Yes | CSE, Physics |
| Rooms that can be used | Yes | A201, A202/A203 |
| Batch limit (students) | Yes (**to be asked**) | 30 |

A pair such as A202/A203 means two batches use both rooms together.

## 6. Time grid
| Column | Needed | Example |
|--------|--------|---------|
| Year | Yes | 1 |
| Working days | Yes | Mon to Fri |
| Period or break | Yes | Period 1 |
| Start and end | Yes | 08:30, 09:30 |

Each year has its own timings. The existing grids can be reused after the coordinator confirms them.

## 7. Rules
Rule, meaning, and must or preferred. Starting list: TT-01 to TT-21 in [timetable-agent-plan.md](timetable-agent-plan.md).

## 8. Teacher allotment (made by the agent)
The agent assigns teachers to sections for theory and labs (one teacher for each lab batch), only from those who teach the subject, and the coordinator approves. If the coordinator already fixed some, they give these rows and the agent keeps them.

| Column | Example |
|--------|---------|
| Section | 1CSE01 |
| Subject | MATL |
| Lab batch | B1 |
| Faculty ID | T001 |

## Checks the agent runs
- Every section has subjects, and every subject has at least one teacher.
- Teacher hours cover the hours needed for each subject.
- Rooms and labs named elsewhere exist in the room list.
- Hour totals add up; repeated or damaged names are reported.

## Open points
- What is the batch limit (students) for each lab?
- Does 2nd year have electives or combined classes?
