# Certification Agent — context

Why this agent exists, who it is for, what we learned about Google Skills data, and the
decisions that shape the design. For what is built and what is next, see
[`progress.md`](progress.md). For code, see [`certification_agent/README.md`](../../certification_agent/README.md).

Sources: a design chat (shared claude.ai conversation, early Dec 2026), the product
answers given on 2026-12-11, and checks against live Skills pages on 2026-12-11.

---

## 1. The problem

A college (Sapthagiri) is putting about **8,000 students** through Google Skills
certifications and has bought a Gemini Enterprise licence for each of them. Tilicho builds
the agent. Two groups need help:

- **Faculty / coordinators** need to know who hasn't started or is falling behind, follow
  up with them, and produce reports.
- **Students** need help while they work, and some certifications have no final exam, so
  the college wants its own quiz that counts toward **internal marks**.

## 2. People

| Who | Role |
|---|---|
| Dr Madhu | College side. Decides marks weight for quizzes and whether ranking/leaderboards are allowed |
| Nigath | Google contact. Data export/API questions, permission to read public profiles |
| Tilicho | Builds and runs the agent (`ge-standard-trail` GCP project) |
| Faculty / coordinators | Use the faculty side |
| Students | Use the student side |

## 3. Use cases

### Faculty
1. See every student's status on a certification: not started, in progress, complete.
2. A "who is behind" list to follow up on.
3. Reports by certification, section or student.
4. Build a question bank, open supervised graded quizzes, export marks for review.

### Students
1. **Lab help.** Summarise or explain lab steps. The model can't see inside a lab (it runs in
   a temporary cloud environment), so the student pastes the step or error; the agent
   explains *why* and what went wrong, and does not hand over full solutions to graded
   challenge labs. Labs change often, so answers can be stale.
2. **Own progress** on each certification.
3. **Quizzes** for certifications without a final exam, linked to internal marks.

## 4. What Google Skills data we can actually get

This was the central question. Findings:

| Source | What it gives | Limits |
|---|---|---|
| **Admin portal** (Skills for Organizations) | Points by badge type; assigned courses | **No export, no per-learner progress view** found (checked in the portal), no documented API. Only sees learners inside the org account |
| **Public profile** `skills.google/public_profiles/<uuid>` | Display name, "Member since", league, **points**, each **badge title with "Earned <date> EST/EDT"** | No email, no in-progress courses, no percentages. Private by default; the student must make it public |
| **Learning path page** `skills.google/paths/<id>` | The path's courses, with course ids | Visible list loads by script, but the page's **schema.org JSON-LD** has the full course list — readable with a plain request |
| **Course page** `skills.google/course_templates/<id>` | Description, topics, `teaches` (learning objectives) | Description is truncated |
| **Credly** | Some skill badges | Not all content gets a Credly badge |

Checked live on 2026-12-11:
- Public pages need **no login**, but Skills returns **403** to requests without a browser
  User-Agent.
- Generative AI Leader is **path 1951** with 5 courses:
  1268 Gen AI: Beyond the Chatbot · 1265 Gen AI: Unlock Foundational Concepts ·
  1261 Gen AI: Navigate the Landscape · 1266 Gen AI Apps: Transform Your Work ·
  1267 Gen AI Agents: Transform Your Organization.
- Course badges on profiles carry **exactly the course titles**. Of 7 pilot profiles, 2
  have all 5 Gen AI Leader badges.

### Ideas that were ruled out
- **"Sign students in through Gemini Enterprise to read their Skills data."** Signing in to
  GE proves who they are to our agent; it gives no access to their Skills account. Only an
  official Google consent flow, API or export could.
- **Scraping behind a login.** Needs student credentials (never), probably breaks Google's
  terms, breaks silently when pages change, and wrong numbers are worse than none.

### How progress is derived
- **Course done** = the profile has a badge whose title matches the course name.
- **Not started vs in progress inside a course** is invisible on one snapshot. Points are
  account-wide, so comparing two snapshots shows whether a student is *active at all*, not
  whether they started *this* certification.
- **Badge dates** are printed as a US Eastern date with no time. "Dec 8 EST" could be Dec 8
  or Dec 9 in India, so it is stored as the IST date the badge was *certainly* earned by.
- **Identity is weak.** A profile has only a display name; a student could submit a friend's
  link. A loose name-vs-roster check catches the easy case; real proof needs Google's data.
- **Renamed courses** break title matching; re-read paths regularly.

### Trust levels (planned)
| Source | Trust | Label |
|---|---|---|
| Google feed / API (if Google provides one) | High | Verified |
| Admin portal copied to a sheet by a person | High | Verified (manual) |
| Public profile badges | Medium | Badge-confirmed |
| Student's own word + quiz | Low | Self-reported |

Only the public-profile source is built so far.

## 5. Quiz design (agreed)

- **"Linked to academics" = internal marks.**
- **Question bank** generated two ways:
  - from the certification/course **name** — the model writes from memory (fast, may be stale);
  - from a **link or document** — the model reads the source first (more reliable). Links
    behind a Skills login can't be read; faculty can upload or paste instead.
- Every question records its **source** and a **status**: draft → approved → retired.
- **Practice** may use drafts. **Anything that counts for marks uses approved questions only.**
- **Grading happens on the server**, never in the model, so a student can't talk the model
  into revealing answers.
- **Supervision:** unlimited unsupervised practice + **one supervised graded attempt per
  course**, inside a time window faculty opens.
- **Marks:** the agent produces a list for the coordinator to review; faculty enter marks.
  The agent never writes into the college's marks system.
- Tables: question, quiz (window), quiz attempt.

## 6. Product decisions (2026-12-11)

| # | Question | Answer |
|---|---|---|
| 1 | How do we know faculty vs student? | From the **signed-in email**, looked up in the college roster |
| 2 | Licences for all students? | **Yes**, the college bought 8,000 |
| 3 | UI? | **A2UI cards inside the Gemini Enterprise app** |
| 4 | Roster source? | From the college; not received yet, sample data meanwhile |
| 5 | Graded quiz supervision? | Practice unsupervised + one supervised graded attempt |
| 6 | First certification? | **Generative AI Leader**. Marks weight to confirm with Dr Madhu |
| 7 | Automated profile reading? | Pilot with **10–20** profiles; confirm with Nigath |
| 8 | WhatsApp nudges? | **Out** of the first version |
| 9 | Quota increase (90 req/min/region)? | Yes, request before a pilot |
| 10 | Storage / project? | **Firestore**, everything in **`ge-standard-trail`** (not snpsu) |

Also decided: a **code-built (ADK) agent**, not Agent Designer.

## 7. Technical constraints that shaped the build

- **A2UI only renders on the A2A path** (self-hosted, Cloud Run). An agent on Agent Engine
  shows plain text only. So the agent is served over A2A.
- **Gemini Enterprise renders A2UI v0.8 only**, mime `application/json+a2ui` (verified live
  2026-07-28 with `ambassador_agent`). A separate session produced a v0.9 "Canvas" sample;
  it was never tested against GE and was **not** used.
- **GE sent no end-user identity to an A2A agent** when measured in July 2026 — only its own
  service account. That conflicts with "role from signed-in email" (decision 1) and is
  **set aside, unresolved** (see progress.md).
- Only `Button` sends an action back in A2UI v0.8; there is no Table or ProgressBar.
- `gemini-3.5-flash` is served only from the `global` location.
- Quota is 90 model requests/minute/region in the project.

## 8. Scope of the first version

**In:** progress from public profiles, who-is-behind, cohort counts, question bank, practice
and graded quizzes, marks CSV, lab help, A2UI cards, Generative AI Leader.

**Out for now:** WhatsApp nudges, leaderboards/ranking (pending Dr Madhu), Google data feed
(pending Google), admin-sheet import, Sheets/PDF reports, more certifications beyond what
faculty add by link.
