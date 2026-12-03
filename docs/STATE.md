---
ticket: TICKET-001
feature: timetable-mcp-deploy
branch: feature/timetable-mcp-deploy
developer: Purna Chandra Rao
timestamp: 2026-12-03
status: IN_PROGRESS
last_action: Firestore loaded+published; private Cloud Run revision 00003-gdc live (AUTH_MODE=none + secret path, GE invoker only). 39 passed.
next_action: Purna: in console check MCP org policy, add custom MCP data store, test Agent Designer (spike). Then OAuth client (Task 9).
files_in_progress: []
blockers: ["Org policy discoveryengine.managed.disableCustomMcpServerConnector enforced; needs Tilicho org-policy admin override on ge-standard-trail"]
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
