---
ticket: TICKET-001
feature: timetable-mcp-deploy
branch: feature/timetable-mcp-deploy
status: APPROVED   # TODO | GROOMED | CHANGES_REQUESTED | APPROVED | IN_PROGRESS | BLOCKED | READY_FOR_REVIEW | COMPLETED
co_claimants:
  agent: ""
estimated_sessions: "3–4"
estimated_hours: "—"
started_at: "2026-12-03"
target_end_date: ""
actual_end_date: ""
groomed_by: ""
groomed_at: ""
grooming_round: 1
approved_by: "Purna Chandra Rao"
approved_at: "2026-12-03"
last_feedback_by: ""
last_feedback_at: ""
review_notes: "Lead-created via /new-feature: auto-approved. Still needs /groom-ticket for the design and Implementation Plan."
claimed_by: "Purna Chandra Rao"
claimed_at: "2026-12-03"
---

# TICKET-001 — Deploy the timetable MCP server for Gemini Enterprise

**Depends on:** `feature/timetable-agent` (holds `timetable_agent/mcp_server`; not yet in `pre-dev`). This branch is cut from `origin/feature/timetable-agent`, which already contains `pre-dev`. Merge `feature/timetable-agent` into `pre-dev` first, or merge this branch after it.

---

## Goal

Students and faculty should get exact timetable answers from Gemini Enterprise. Answers come from low-code (Agent Designer) agents now, and later from high-code ADK agents, all reading one read-only MCP server.

Today the server runs as an insecure pilot:
- It is public Cloud Run, protected only by a secret key in the URL.
- SQLite and the key are baked into the image.
- It is not connected to Gemini Enterprise.

This ticket makes it the real thing:
- **Hosting:** private Cloud Run in `ge-standard-trail`.
- **Data:** a Firestore database our team fills from the timetable workbook. A future builder agent can write to it without a redeploy.
- **Sign-in:** each user's Google sign-in decides what they may see.
- **Connector:** a custom MCP data store in the Gemini Enterprise app that low-code agents use.
- **Cost:** everything stays inside the free tiers.

---

## Reference

- Code: `timetable_agent/mcp_server/` (`README.md`, `DEPLOY_CLOUD_RUN.md`, `../MCP_USAGE.md`)
- Repository interface: `saptagiri_mcp/repository/base.py` (`TimetableRepository`, 7 read-only methods). Data contract: `saptagiri_mcp/schema.sql` (draft/published versions).
- Sign-in already written: `AUTH_MODE=google` in `server.py` and the token check in `auth.py`. So far it is tested only against a simulated Google reply.
- Google docs, read 2026-12-03:
  - https://docs.cloud.google.com/gemini/enterprise/docs/connectors/custom-mcp-server/set-up-custom-mcp-server
  - https://docs.cloud.google.com/gemini/enterprise/docs/connectors/custom-mcp-server/override-constraint-for-custom-mcp-data-stores
- Skills: `gemini-enterprise-agents`, `testing-patterns`
- Deviation from the process: the branch base is `feature/timetable-agent`, not `pre-dev`, because the server isn't merged yet.

### Decisions from the /new-feature interview (2026-12-03)

| Topic | Decision |
|---|---|
| Project / region | `ge-standard-trail` (318133471646, Tilicho org), `asia-south1` for Cloud Run and Firestore |
| Proof first | Task 1 is a no-code spike against the existing pilot. If an Agent Designer agent cannot use the custom MCP data store, stop and rethink before building anything. |
| Database | Firestore (Native). New adapter implements `TimetableRepository`; tools and role rules unchanged. Draft/published contract kept. |
| Data entry | Our team runs the loader (workbook/CSV to Firestore). No editing UI. |
| Hosting | Cloud Run without `allUsers`. Grant `roles/run.invoker` to `service-318133471646@gcp-sa-discoveryengine.iam.gserviceaccount.com`. Remove the URL key. |
| Sign-in | Google OAuth in the GE connector: External consent screen, scopes `openid email`, redirect `https://vertexaisearch.cloud.google.com/oauth-redirect`. Server runs `AUTH_MODE=google`. |
| Visibility | `STUDENT_SCOPE=own`, `FACULTY_SCOPE=own` (students: own section; faculty: own timetable and sections taught; coordinators: everything). |
| Unknown user | Signed in but not in the roster: the agent asks for their section and batch. They can see any section timetable but no faculty timetables. Every call is logged under their email. |
| Roster source | Undecided. Settle it in `/groom-ticket`. |
| Org policy | Purna (Tilicho org-policy admin) unenforces "Disable custom MCP server connector for Gemini Enterprise" and allowlists the Cloud Run host in the data-connector egress policy. |
| Scope | One ticket for all of it |

---

## Agent Walkthrough

> _Filled by `/groom-ticket`._ No ADK specialist changes here. This ticket covers the MCP server, its deployment, the GE connector, and a low-code agent configured in Agent Designer (instructions start from `../MCP_USAGE.md`).

---

## Session-State Contract

> _Filled by `/groom-ticket`._ Expected: N/A. The MCP server is stateless (`stateless_http`, `json_response`) and holds no ADK session state.

---

## Tool Contracts

> _Filled by `/groom-ticket`._ The six tools in `server.py` keep their signatures. The new contract is the Firestore adapter implementing `TimetableRepository`, plus the loader's Firestore writer.

---

## Test Scenarios

> _Filled by `/groom-ticket`._

---

## Test Plan

> _Filled by `/groom-ticket`._ Test command: `.venv/bin/python -m pytest -q` in `timetable_agent/mcp_server`.

---

## Risks, Dependencies, Rollback

> _Expanded by `/groom-ticket`._ Known at scaffold time:

- **Low-code support unproven.** No Google page says an Agent Designer agent can attach a custom MCP data store. Task 1 exists to prove it before anything else is built.
- **Org policy.** The custom MCP connector is blocked by a managed constraint until it is overridden at org or project level.
- **Firestore free tier is one database per project.** Other teams use `ge-standard-trail`. If `(default)` already exists, ours shares or loses the free quota. Check before creating anything.
- **OAuth audience.** SNPSU accounts are outside the Tilicho org, so the consent screen must be External. With only openid and email scopes it can be published without Google verification. Confirm this before rollout.
- **Roster.** Per-user rules need an email to section/batch roster (about 6,900 students); the source is unknown. Until it exists, everyone falls into the unknown-user path.
- **Real people.** The timetable holds real faculty names. Keep them out of git, the container image, and logs beyond what is necessary.
- **Rollback.** Keep the pilot service until GE works against the new service, then delete the pilot. Re-binding `allUsers` restores the old access path.

---

## Implementation Plan

> _Filled by `/groom-ticket` via the `superpowers:writing-plans` skill. Executed by `/build-ticket`._
>
> **No placeholders.** Task 1 must be the no-code spike from the Decisions table.

---

## Acceptance Criteria

- [ ] Spike: an Agent Designer agent in a `ge-standard-trail` GE app answers a timetable question through a custom MCP data store. Prove it by reading Cloud Run request logs alongside the answer.
- [ ] The server reads from Firestore in `asia-south1`; the loader fills it from the SOET workbook; `pytest -q` passes, including tests for the Firestore adapter.
- [ ] The Cloud Run service has no `allUsers` binding; an unauthenticated `curl` gets 403, while Gemini Enterprise calls succeed.
- [ ] A signed-in student in the roster gets only their own section; a signed-in unknown user is asked for their section and cannot see faculty timetables.
- [ ] Neither the image nor git contains timetable data, faculty names, keys or secrets.
- [ ] The pilot secret-URL service is deleted once the new path works.
- [ ] After one week of use, billing shows no Cloud Run, Firestore or build charges beyond the free tiers.

---

## Out of Scope

- The high-code builder agent that creates timetables and writes drafts (future ticket). This ticket only keeps the draft/published contract it will need.
- Connecting the server to the SNPSU Gemini Enterprise app (different org: needs cross-org invoker or a copy in `gemini-enterprise-snpsu`).
- An editing UI for university staff.
- Write tools on the MCP server. It stays read-only.

---

## Lead Feedback

> _Appended by `/review-ticket` only when a lead requests changes._

---

## Documentation

- **ADRs:** n/a
- **Parent ticket:** none
- **Follow-up tickets:** builder agent; SNPSU GE connection

---

## Automation Tests

| Layer | Path | Suites | Status |
|-------|------|--------|--------|
| — | — | — | — |

---

## Change Log

| Date | Change | Driver | Migration / Commit |
|------|--------|--------|--------------------|
| 2026-12-03 | Ticket scaffolded via /new-feature | Purna | — |

---

## Delays & Blockers

**Active blockers:** none

---

## Verification Log

Filled by `/build-ticket` (done gate) and `/complete-feature` (pre-merge gate), both via the `superpowers:verification-before-completion` skill. Do not edit manually. Every row is a command that was actually run, with its actual output. An unrun row is an empty row, not a ticked one.

| Surface | Bullet | Verified by | Date | Pass |
|---------|--------|-------------|------|------|
| —       | —      | —           | —    | —    |

---

## Token Ledger

Filled by SessionEnd hook — do not edit manually.

**Estimate:** 3–4 sessions · ~—h
**Sessions:** 0 · **Total tokens:** 0 in / 0 out / 0 cache

| session_id | dev | started | duration | input | output | cache_read | cost_usd |
|------------|-----|---------|----------|-------|--------|------------|---------|
