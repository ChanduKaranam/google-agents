---
ticket: TICKET-001
feature: timetable-mcp-deploy
branch: feature/timetable-mcp-deploy
developer: Purna Chandra Rao
timestamp: 2026-12-03
status: IN_PROGRESS
last_action: Task 2 done (unregistered users). Baseline 20 passed; now 21.
next_action: Task 3 (loader split). Task 1 spike waits on gcloud login.
files_in_progress: []
blockers: []
---

# Active Session State

> Maintained by `/handoff` and `/resume-session`. Don't edit manually.

## What I just did

Scaffolded TICKET-001 (deploy the timetable MCP server: private Cloud Run, Firestore, Google sign-in, GE custom MCP connector, all in ge-standard-trail / asia-south1).

## What's next

`/groom-ticket TICKET-001`. Open question: where the student email → section/batch roster comes from.

## Notes for the next dev

Branch is cut from `origin/feature/timetable-agent` (not pre-dev) because the MCP server lives there. See `docs/PLAYBOOK.md` for the full workflow.

## Environment Notes

gcloud runs in WSL (`wsl -e bash -lc "..."`) and needs a fresh `gcloud auth login` before any GCP step.
