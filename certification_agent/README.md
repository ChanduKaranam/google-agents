# Certification Agent

A Google ADK agent for a college running **Google Skills** certifications. It is used by
two roles through the **Gemini Enterprise** chat:

- **Faculty / coordinators:** see who is behind, cohort counts, build and approve a quiz
  question bank, open supervised graded quizzes, export marks for review.
- **Students:** see their own progress, register their Skills profile, get lab help,
  take practice and graded quizzes.

It answers with **A2UI v0.8 cards** (progress, cohort, behind list, tap-to-answer quiz),
so it is served over **A2A from Cloud Run**, not Agent Engine.

> Background and decisions: [`docs/certification-agent/context.md`](../docs/certification-agent/context.md).
> What's done, next steps and open items: [`docs/certification-agent/progress.md`](../docs/certification-agent/progress.md).

---

## Features

| Who | Feature | Tool (`tools.py`) |
|---|---|---|
| Faculty | Who is behind on a certification (neediest first, max 25 shown, optional section) | `behind_list` |
| Faculty | Cohort counts: complete / in progress / not started / no data yet | `cohort_overview` |
| Faculty | One student, course by course | `student_detail` |
| Faculty | Read every registered profile now (pilot scale, ≤ 50) | `refresh_progress` |
| Faculty | Track a new certification from its `skills.google/paths/<id>` link | `add_certification` |
| Faculty | Read a course's public objectives, to write questions from | `course_outline` |
| Faculty | Save model-written questions as drafts (validated server-side) | `save_draft_questions` |
| Faculty | Review / approve / retire questions | `list_questions`, `approve_questions`, `retire_questions` |
| Faculty | Open a supervised, timed graded-quiz window | `open_graded_quiz` |
| Faculty | Export graded scores as CSV (the agent never writes marks anywhere) | `export_marks` |
| Student | Register Skills public profile link (validated, read once, name-checked) | `register_profile` |
| Student | Own progress per certification | `show_my_progress` |
| Student | Practice quiz (drafts allowed, unlimited) / graded quiz (approved only, 1 attempt, window only) | `start_quiz`, `answer_quiz_question`, `submit_quiz` |
| Student | Lab help — paste the step or error; explains why, no full challenge-lab solutions | model only |
| Everyone | List tracked certifications and their courses | `list_certifications` |

Role is enforced **inside every tool** (server side), not only by the prompt.

## How it works

```
Gemini Enterprise ──A2A──▶ Cloud Run: main_a2a.py (to_a2a + agent card)
                                   │
                         agent.py  root_agent (gemini-3.5-flash-lite via `global`)
                          ├─ before_agent: handle_click — button clicks routed WITHOUT the model
                          ├─ tools.py  — role check → store / quiz / progress
                          └─ after_agent: render_surface — draws the card a tool picked + chips
                                   │
                    store.py ──▶ Firestore (people, snapshots, paths, questions, attempts, windows)
                                   ▲
           collector.py (scheduled) ── skills.py ── public skills.google pages
```

**Where progress comes from.** Google publishes no API or export for Skills progress.
The agent reads public pages:
- `skills.google/paths/<id>` — the path's courses, from the page's schema.org **JSON-LD**
  (steadier than the visible layout, which loads by script).
- `skills.google/course_templates/<id>` — description, topics and `teaches` objectives.
- `skills.google/public_profiles/<uuid>` — display name, points, and each badge with its
  "Earned <date> EST|EDT".

A course is **done** when the profile has a badge with the same title. Points are
account-wide, so they only drive `activity` (active / inactive over 14 days), never the
status. Skills returns **403** without a browser User-Agent; `skills.py` sends one.

## Layout

| File | Purpose |
|---|---|
| `agent.py` | `root_agent`, instruction, click routing (`handle_action`), card rendering callbacks, `GlobalGemini` |
| `tools.py` | All function tools; role checks; errors returned as `{"error", "say"}` |
| `identity.py` | Caller → roster row. Uses the user id if it is an email; dev override `CERT_DEV_ACT_AS` |
| `skills.py` | Fetch + parse path, course and profile pages; IST date logic; URL validation |
| `progress.py` | Per-student status, activity, staleness, cohort counts, behind ordering |
| `quiz.py` | Question validation, practice/graded rules, windows, server-side grading, marks export |
| `store.py` | `MemoryStore` (tests/local) and `FirestoreStore` (deploy), same methods; `get_store()` |
| `collector.py` | Scheduled profile + path refresh (`python -m certification_agent.collector`) |
| `surfaces.py` | A2UI v0.8 cards and role-specific shortcut chips |
| `a2ui.py` | A2UI v0.8 message helpers — **copied** from `ambassador_agent/a2ui.py` (fix both) |
| `card.py`, `agent_card.json` | A2A agent card (A2UI v0.8 extension); refuses a localhost card on Cloud Run |
| `runtime.py` | Runner with Vertex AI sessions; refuses to start without persistent storage |
| `main_a2a.py` | The ASGI app Cloud Run serves |
| `sample_data.py` | Placeholder roster + Generative AI Leader path (id `1951`) |
| `Dockerfile`, `requirements.txt` | Cloud Run image (build context = this folder) |

## Run the tests

All offline — no network, no model calls:

```bash
for t in agent skills progress store quiz tools surfaces serving; do .venv/bin/python test_certification_$t.py; done
```

The venv is uv-managed (no pip). Install deps with:

```bash
uv pip install --python .venv/bin/python -r certification_agent/requirements.txt
```

## Run locally

In-memory store seeded from `sample_data.py`; real model in `ge-standard-trail`
(needs `gcloud auth application-default login`):

```bash
GOOGLE_CLOUD_PROJECT=ge-standard-trail GOOGLE_CLOUD_LOCATION=us-central1 AGENT_ENGINE_ID=7835514859084054528 CERT_DEV_ACT_AS=bhanuprakash@tilicho.in PUBLIC_HOST=localhost:8089 PROTOCOL=http .venv/bin/uvicorn certification_agent.main_a2a:app --port 8089
```

Then `curl localhost:8089/.well-known/agent-card.json`, or send an A2A `message/send`.
Set `CERT_DEV_ACT_AS` to a student email (e.g. `pilot4@example.edu`) to try the student side.

## Configuration

| Env var | Meaning |
|---|---|
| `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` | Project/region for sessions (`ge-standard-trail`, `us-central1`) |
| `AGENT_ENGINE_ID` | Agent Engine instance that stores sessions (`7835514859084054528`) |
| `CERT_FIRESTORE_PROJECT` | Use Firestore in this project. Unset = in-memory sample data (refused on Cloud Run) |
| `CERT_FIRESTORE_DATABASE` | Firestore database id (default `(default)`) |
| `PUBLIC_HOST`, `PROTOCOL` | Host the agent card advertises (required on Cloud Run) |
| `CERT_DEV_ACT_AS` | **Dev only.** Roster email used for every caller who arrives without an email |

## Deploy (not done yet — see handoff doc for blockers)

All work goes to **`ge-standard-trail`**, app **LMS-GE-Agents**.

1. Create Firestore (Native) and load the roster:
   ```bash
   gcloud firestore databases create --location=nam5 --project=ge-standard-trail
   ```
   then seed with `sample_data.seed(FirestoreStore("ge-standard-trail"))` (or the college roster).
2. Deploy (run twice: the second time with the real `PUBLIC_HOST`):
   ```bash
   gcloud run deploy certification-agent --source certification_agent --region=us-central1 --project=ge-standard-trail --set-env-vars=GOOGLE_CLOUD_PROJECT=ge-standard-trail,GOOGLE_CLOUD_LOCATION=us-central1,AGENT_ENGINE_ID=7835514859084054528,CERT_FIRESTORE_PROJECT=ge-standard-trail,CERT_DEV_ACT_AS=bhanuprakash@tilicho.in,PUBLIC_HOST=<service-host>
   ```
   The runtime service account needs `roles/aiplatform.user` and `roles/datastore.user`.
3. Register in GE as an **A2A agent** (`a2aAgentDefinition.jsonAgentCard`, the card JSON as a
   string), not "Custom agent via Agent Runtime". See `.claude/skills/ge-deploy/SKILL.md`.
4. Make it visible: PATCH `sharingConfig` to `ALL_USERS`.
5. Collector: a Cloud Run Job on the same image with
   `--command python --args=-m,certification_agent.collector`, triggered by Cloud Scheduler
   about twice a week.

## Gotchas

- **A2UI v0.8 only** in Gemini Enterprise, mime `application/json+a2ui`. v0.9 / `application/a2ui+json` does not render.
- **`a2a-sdk` pinned to 0.3.26.** 1.x changed `AgentCard` and breaks the card.
- **`gemini-3.5-flash` and `-flash-lite` are served only from `global`** — hence `GlobalGemini` in `agent.py`.
- **Never put a Gemini built-in tool** (`google_search`, `url_context`) on this agent next to its function tools.
- **Badge dates have no time.** "Dec 8 EST" is stored as the IST date it was *certainly* earned by (Dec 9). Real pages pad single-digit days: `Dec  8`.
- **A failed read writes nothing.** No snapshot is better than a wrong one ("no badges" would put a student on the behind list).
