# Certification Agent — progress

What is built, what is deployed, what is next, and what is still open. For the why
behind the design, see [`context.md`](context.md). For code and how to run it, see
[`certification_agent/README.md`](../../certification_agent/README.md).

**Branch:** `feature/certification-agent` · **PR:** [ChanduKaranam/google-agents#7](https://github.com/ChanduKaranam/google-agents/pull/7) → `pre-dev` (open, not merged)
**Last updated:** 2026-12-17

---

## 1. Status at a glance

| Area | State |
|---|---|
| Agent code (tools, quiz, progress, Skills reader, A2UI cards, A2A server) | ✅ Built and pushed (`54461ea`) |
| Offline tests | ✅ 79 passing in 8 suites (`test_certification_*.py`) |
| Local run with the real model and real Skills pages | ✅ Verified 2026-12-11 |
| Local A2A server (agent card, cards on the wire, button clicks) | ✅ Verified 2026-12-11 |
| Full agent deployed to Cloud Run | ❌ Blocked on IAM (§5) |
| Tried inside the Gemini Enterprise app | ❌ Not yet |
| Real college roster | ❌ Not received — `sample_data.py` placeholder |
| Scheduled collector job | ❌ Not set up |
| User identity from Gemini Enterprise | ❓ Unresolved (§6.1) |

## 2. Done so far

### 2.1 Placeholder agent (2026-12-02)
- One-agent placeholder that tells users it is under development.
- Deployed to Agent Engine and registered in Gemini Enterprise in two projects (§3).
- Model moved to **`gemini-3.5-flash`** through the `global` endpoint (`GlobalGemini`),
  because 3.5 Flash is not served from `us-central1`.
- `ge-deploy` skill and a GE licensing reference added; PR #7 opened.

### 2.2 Full agent (2026-12-11), all in `certification_agent/`

**Faculty features**
- [x] Who is behind — neediest first, up to 25, optional section filter
- [x] Cohort counts — complete / in progress / not started / no data yet, with a stale-data warning
- [x] One student's course-by-course detail with badge dates
- [x] On-demand profile refresh (pilot scale, ≤ 50)
- [x] Track a new certification from its learning-path link
- [x] Question bank — write from a course name or from the course page's real objectives;
      validated on the server; draft → approved → retired
- [x] Open a supervised, timed graded-quiz window
- [x] Marks export as CSV for coordinator review

**Student features**
- [x] Register a public Skills profile link (validated, read once, name-checked)
- [x] Own progress per certification
- [x] Practice quiz — any time, drafts allowed
- [x] Graded quiz — approved only, one attempt, window only, resumes instead of redrawing
- [x] Lab help — explains the step or error the student pastes

**Shared / under the hood**
- [x] Role checked inside every tool (server side), not only in the prompt
- [x] Skills reader: path courses from JSON-LD, course objectives, profile badges and points;
      fails loudly on a page change; a failed read writes nothing
- [x] Progress logic: title matching, activity from points, staleness, IST badge dates
- [x] Server-side grading; the answer key never reaches the model or a card before submit
- [x] Storage: Firestore for deploy, in-memory for tests and local runs
- [x] A2UI v0.8 cards (progress, cohort, behind list, quiz question, quiz result,
      certifications) and role-specific shortcut buttons; clicks handled without the model
- [x] A2A server for Cloud Run: agent card, persistent sessions, Dockerfile; refuses to
      start with a localhost card or without Firestore on Cloud Run
- [x] Collector for scheduled refresh (`python -m certification_agent.collector`)
- [x] Sample data: Generative AI Leader (path 1951), one faculty, 8 pilot students

**Bugs found by real runs and fixed**
- Real profile pages pad single-digit days (`Dec  8`) — the parser missed them.
- The model invented a wrong course URL as a question's source — the server now sets it.
- Students with a link but no data yet were told "no profile link" — now "no data yet",
  plus a faculty refresh tool.
- A student could start a graded quiz, look, abandon it and redraw — now it resumes.

### 2.3 Docs (2026-12-15 / 17)
- `certification_agent/README.md`, `docs/STATE.md`, and these two files.

## 3. What is deployed today

Only the **old placeholder** is live. The full agent above is not deployed yet.

| Project | Agent Engine | GE app | GE agent id | Sharing |
|---|---|---|---|---|
| `ge-standard-trail` | `7835514859084054528` | LMS-GE-Agents (`lms-ge-agents_1791277945891`) | `6850520608253824718` | All users |
| `gemini-enterprise-snpsu` | `1797172921198706688` | Sapthagiri NPS University (`sapthagiri-nps-university_1793160359960`) | `3945272483896158513` | All users |

- **All future dev and deploys go to `ge-standard-trail`** (decided 2026-12-11).
- Engine `7835514859084054528` is reused by the new code as its **session store**.
- When the full agent is registered (as an A2A agent), the placeholder registrations should
  be removed so users don't see two Certification Agents.

## 4. Next steps, in order

1. **Get deploy roles** on `ge-standard-trail` (§5).
2. **Create Firestore** and seed `sample_data` (or the real roster).
3. **Deploy to Cloud Run** and register as an **A2A agent** in LMS-GE-Agents; share with
   all users. Exact commands: README "Deploy" section.
4. **Try it in Gemini Enterprise** as faculty and as a student (`CERT_DEV_ACT_AS`). Check
   cards render and buttons work. **Log the request headers** while there — that answers §6.1.
5. **Decide identity** (§6.1) and remove the `CERT_DEV_ACT_AS` dev shortcut.
6. **Remove the placeholder** registrations (§3).
7. **Collector job**: Cloud Run Job on the same image + Cloud Scheduler, about twice a week.
8. **Load the real roster**, request the quota increase, run the 10–20 profile pilot.
9. **Restore the A2UI guide** on the branch before PR #7 is merged (§7).

## 5. Blockers

`bhanuprakash@tilicho.in` on `ge-standard-trail` can create Cloud Run services and jobs,
but **cannot build or push images or use Firestore**. A project owner should run:

```bash
for ROLE in cloudbuild.builds.editor artifactregistry.admin datastore.owner cloudscheduler.admin; do gcloud projects add-iam-policy-binding ge-standard-trail --member="user:bhanuprakash@tilicho.in" --role="roles/$ROLE"; done
```

The needed APIs (Firestore, Run, Cloud Build, Artifact Registry, Scheduler, Vertex AI)
are already enabled.

## 6. Open questions

| # | Question | Owner | Why it matters |
|---|---|---|---|
| 1 | **Does Gemini Enterprise send the user's email to an A2A agent?** In July 2026 it sent none. | Us — test after deploy (step 4) | Role comes from the email. If GE sends nothing: an in-agent Google sign-in step, or Agent Engine (identity but no cards) |
| 2 | Marks weight of the graded quiz; are leaderboards allowed? | Dr Madhu | Marks export format; ranking feature |
| 3 | May we read public profiles automatically? Is there a per-learner export or API? | Nigath / Google | Data source at 8,000 scale; a feed would replace scraping |
| 4 | Roster format and delivery (email, name, section, role, assigned certifications) | College | Real data replaces `sample_data.py` |
| 5 | Quota above 90 requests/min/region | Project owner | Needed before the pilot |
| 6 | Do students make their Skills profile public? | College / faculty | No public profile = no progress data |

## 7. Things to watch

- **PR #7 deletes the A2UI guide** (`.claude/skills/gemini-enterprise-agents/SKILL.md`
  A2UI section and `references/a2ui.md`) — the verified guidance this agent relies on.
  Restore before merging: `git checkout d02a5d0 -- .claude/skills/gemini-enterprise-agents/`
- The two deploy skills disagree on sharing: `gemini-enterprise-agents` says console only;
  `ge-deploy` uses the `sharingConfig` PATCH, which worked on 2026-12-02.
- The repo's `/new-feature` ticket process was skipped on request; `docs/TEAM.md` lists no devs.
- `test_agent.py` (Job Helper) fails on a missing `docx` package — unrelated; installing
  Job Helper's requirements would pin ADK 2.4.0 over 2.6.0.

## 8. Known limits of the current build

- Progress *inside* a course is invisible — public profiles show only finished badges.
- A renamed course breaks the title match until the path is re-read.
- The name check catches a friend's link, not deliberate impersonation.
- In-chat refresh is pilot scale only; 8,000 students need the scheduled collector.
- Reports are cards and CSV text — no Sheets or PDF.
- Only one certification (Generative AI Leader) is seeded; faculty can add more by link.

## 9. Timeline

| Date | What |
|---|---|
| 2026-12-02 | Placeholder deployed to both projects; model → `gemini-3.5-flash`; PR #7 opened |
| 2026-12-11 | Requirements agreed; full agent built test-first; verified locally |
| 2026-12-15 | README and handoff written; code pushed |
| 2026-12-17 | Docs split into `context.md` and `progress.md` |
