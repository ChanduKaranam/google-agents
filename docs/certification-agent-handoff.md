# Certification Agent — handoff

**Branch:** `feature/certification-agent` · **PR:** [ChanduKaranam/google-agents#7](https://github.com/ChanduKaranam/google-agents/pull/7) → `pre-dev`
**Last updated:** 2026-12-15 · **Owner so far:** Bhanu Prakash
**Code + how to run:** [`certification_agent/README.md`](../certification_agent/README.md)

## 1. Goal

One code-built agent in Gemini Enterprise for about **8,000 students** of a college doing
Google Skills certifications (licences bought for all of them).

- **Faculty / coordinators:** categorise students by progress, find who is behind, generate
  reports, run quizzes that feed **internal marks**.
- **Students:** help at any time (lab steps), track own progress, practice and graded quizzes.

First certification in scope: **Generative AI Leader** (`skills.google/paths/1951`, 5 courses).

## 2. Status at a glance

| Area | State |
|---|---|
| Agent code (tools, quiz, progress, Skills reader, A2UI cards, A2A server) | **Built**, uncommitted work now committed on this branch |
| Offline tests | **79 passing** in 8 suites (`test_certification_*.py`) |
| Local run with real model + real Skills pages | **Verified** 2026-12-11 |
| Local A2A server (card + cards on the wire + clicks) | **Verified** 2026-12-11 |
| Deploy of the full agent to Cloud Run | **Not done — blocked on IAM** (see §6) |
| Tried inside the Gemini Enterprise app | **Not done** |
| Real college roster | **Not received** — `sample_data.py` placeholder |
| Scheduled collector job | **Not set up** |

## 3. What is deployed today (the old placeholder, not this code)

The first version on this branch was a one-agent placeholder ("under development"). It is
still live; the full agent replaces it once deployed.

| Project | Engine (Agent Engine) | GE app | GE agent id |
|---|---|---|---|
| `ge-standard-trail` | `7835514859084054528` | LMS-GE-Agents `lms-ge-agents_1791277945891` | `6850520608253824718` |
| `gemini-enterprise-snpsu` | `1797172921198706688` | Sapthagiri NPS University `sapthagiri-nps-university_1793160359960` | `3945272483896158513` |

Engine `7835514859084054528` is also reused by the new code as its **session store**
(`AGENT_ENGINE_ID`). **All future dev and deploys go to `ge-standard-trail`, not snpsu**
(decided 2026-12-11). The snpsu deploy was a one-off on request.

## 4. Decisions made (and why)

| Decision | Why / source |
|---|---|
| Role = signed-in email looked up in the college roster | Product decision 2026-12-11 |
| UI = A2UI cards inside Gemini Enterprise | Product decision. Forces A2A on **Cloud Run**, not Agent Engine |
| A2UI **v0.8** (`application/json+a2ui`), not v0.9 / "Canvas" | GE renders v0.8 only — verified live 2026-07-28 with `ambassador_agent`. A v0.9 Canvas sample from another session was untested and is **not** used |
| Storage = **Firestore** in `ge-standard-trail` | Product decision; session state can't hold 8,000 students |
| Progress from **public profile badges** + path course lists | Google has no Skills API/export (checked portal + docs). Profiles are public, need no login |
| Parse path/course pages from schema.org **JSON-LD** | Course list is in it; visible layout loads by script. Steadier, no headless browser |
| Course done = badge with the **same title** | Badges carry no course id. Verified on 7 real profiles (2 show 5/5 Gen AI Leader) |
| Points → `activity` only, never status | Points are account-wide, not per path |
| Badge date stored as IST date "certainly earned by" (US date + 1) | Profiles print only "Dec 8 EST", no time |
| Graded quiz: approved questions, 1 attempt/course, faculty-opened window, supervised | 2026-12-11: unlimited unsupervised practice + one supervised graded attempt |
| Unfinished graded attempt **resumes**, never redraws | Otherwise peek-and-restart is possible |
| Grading on the server; key never reaches model or card before submit | A model holding the key can be talked into revealing it |
| Questions from course **name** (model memory) or **link** (`course_outline` objectives); source recorded; link URL set by server | Product decision; the model was measured inventing a wrong course URL |
| Agent never writes marks; CSV export for review | Coordinator approves before faculty enter marks |
| Model `gemini-3.5-flash` via `global` endpoint (`GlobalGemini`) | 3.5 Flash 404s in `us-central1`; ADK's documented override |
| `a2a-sdk==0.3.26` | 1.x breaks `AgentCard`; 0.3.26 is what GE A2UI was verified on |
| WhatsApp nudges out of v1 | Product decision |
| Pilot 10–20 profiles; automated reading to be cleared with Google (Nigath) | Terms not yet confirmed |

## 5. Open questions (owner in brackets)

1. **Does GE pass the user's email to an A2A agent?** In July 2026 it sent **no identity**
   (only GE's own service account), so ADK's user id is `A2A_USER_<conversation>`. Until
   re-tested, the dev deploy uses `CERT_DEV_ACT_AS` (one roster email for every caller —
   **dev only**, `identity.py`). If GE still sends nothing, options: an in-agent Google
   sign-in step, or the Agent Engine path (identity, but no cards). *(set aside by Bhanu,
   2026-12-11 — needs a decision before a real pilot)*
2. Marks weight of the graded quiz. *(Dr Madhu)*
3. Permission to read public profiles automatically; any per-learner export/API. *(Nigath / Google)*
4. Roster format and delivery: email, name, section, role, assigned certifications. *(college)*
5. Quota: 90 requests/min/region — request an increase before a pilot. *(project owner)*

## 6. Blockers to deploy

`bhanuprakash@tilicho.in` on `ge-standard-trail` can create Cloud Run services/jobs but
**cannot build or push images, or use Firestore**. A project owner should run:

```bash
for ROLE in cloudbuild.builds.editor artifactregistry.admin datastore.owner; do gcloud projects add-iam-policy-binding ge-standard-trail --member="user:<deployer-email>" --role="roles/$ROLE"; done
```

Cloud Scheduler create is also missing (`roles/cloudscheduler.admin`) for the collector
schedule. APIs (Firestore, Run, Cloud Build, Artifact Registry, Scheduler, Vertex AI) are
already enabled.

## 7. Next steps, in order

1. Get the roles in §6.
2. Create Firestore, seed `sample_data` (or the real roster). Deploy to Cloud Run and
   register as an **A2A** agent in LMS-GE-Agents — steps in the README "Deploy" section.
3. In GE: send one message as faculty and one as student (`CERT_DEV_ACT_AS`). Check the
   cards render and button clicks work. **While there, log the request headers** to settle
   open question 1.
4. Decide identity (§5.1) and remove `CERT_DEV_ACT_AS`.
5. Collector as a Cloud Run Job + Cloud Scheduler (~twice a week).
6. Load the real roster; request the quota increase; pilot with 10–20 profiles.

## 8. Known limits

- "In progress inside a course" is invisible — a public profile shows only finished badges.
- A renamed course breaks the title match until the path is re-read (`refresh_paths`).
- Name check (`collector.names_match`) catches a friend's link, not determined impersonation.
- `refresh_progress` runs inside a chat turn: pilot scale only (≤ 50). 8,000 needs the scheduled job.
- `sample_data.py` emails are made up; profile links are the 7 real pilot links.
- No Cloud Scheduler, no Sheets/PDF report — reports are cards + CSV text.

## 9. Things to watch on PR #7

- PR #7 **deletes** the A2UI section of `.claude/skills/gemini-enterprise-agents/SKILL.md`
  and `references/a2ui.md`. That is the verified A2UI guidance this agent depends on.
  **Restore both before merging:** `git checkout d02a5d0 -- .claude/skills/gemini-enterprise-agents/`
  (deleted in `a8357d6`).
- `gemini-enterprise-agents` says sharing is console-only; `ge-deploy` shares via the
  `sharingConfig` PATCH, which worked on 2026-12-02. The skills disagree.
- `docs/TEAM.md` lists no devs; the repo's `/new-feature` gate was skipped on request.
- `test_agent.py` (Job Helper) fails on a missing `docx` package — unrelated to this work.
  Installing Job Helper's requirements would pin ADK 2.4.0 over 2.6.0.

## 10. Timeline

| Date | What |
|---|---|
| 2026-12-02 | Placeholder deployed to `ge-standard-trail` (LMS-GE-Agents) and `gemini-enterprise-snpsu` (NPS University); model moved to `gemini-3.5-flash` via `global`; PR #7 opened |
| 2026-12-11 | Requirements agreed; design context from a shared Claude chat (progress data, quiz rules); full agent built test-first; verified locally |
| 2026-12-15 | README + this handoff written; pushed |
