---
ticket: none
feature: certification-agent
branch: feature/certification-agent
developer: Bhanu Prakash
timestamp: 2026-12-15
status: PAUSED_AWAITING_DEPLOY_PERMISSIONS
last_action: Built the full certification agent (79 offline tests passing, verified locally with the real model); wrote README and handoff.
next_action: Get Cloud Build / Artifact Registry / Firestore roles on ge-standard-trail, then deploy to Cloud Run and register as an A2A agent in LMS-GE-Agents.
files_in_progress: []
blockers:
  - IAM on ge-standard-trail (cloudbuild.builds.editor, artifactregistry.admin, datastore.owner)
  - GE end-user identity for A2A agents is unconfirmed; dev uses CERT_DEV_ACT_AS
---

# Active Session State

> Maintained by `/handoff` and `/resume-session`.

## What I just did

Built the Certification Agent (`certification_agent/`): faculty and student tools with
server-side role checks, Google Skills public-page reader, progress logic, quiz engine
with server-side grading, Firestore/in-memory store, A2UI v0.8 cards, A2A server for
Cloud Run. No `/new-feature` ticket — the gate was skipped on request.

## What's next

See `docs/certification-agent/progress.md` §4.

## Notes for the next dev

Start with `docs/certification-agent/context.md` (why), then `docs/certification-agent/progress.md`
(done / next / open), then `certification_agent/README.md` (code).

## Environment Notes

The venv is uv-managed: `uv pip install --python .venv/bin/python -r certification_agent/requirements.txt`.
