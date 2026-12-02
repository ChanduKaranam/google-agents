# How the timetable MCP server is used

## What it is

A read-only MCP server that gives the timetable chat agent exact answers from a
database. The agent asks for data through tools. It never queries the database.

```
SOET Excel --loader--> SQLite --> MCP server <--tool call-- chat agent <-- student / faculty
```

Code: `mcp_server/`. Setup, settings and database switching: `mcp_server/README.md`.

## Current status

| Item | Status |
|---|---|
| Server and temporary database | Working locally, 20 tests pass |
| Google sign-in check | Tested only with a simulated Google reply |
| Hosting | Deployed to Cloud Run, Mumbai, pilot without sign-in (`mcp_server/DEPLOY_CLOUD_RUN.md`) |
| Connected to Gemini Enterprise | Not done |
| `agent.py` in this folder | Unchanged; it does not use the server yet |

## What happens for one question

"What do I have on Tuesday?"

1. The agent reads the tool list and picks `get_my_timetable`.
2. It sends `{"day": "Tuesday"}`. No email or role is sent as input.
3. The server identifies the user (demo setting now, Google token later).
4. It looks up role, section and batch, and applies the access rules.
5. It reads the published timetable, logs the call and returns the rows.
6. The agent writes the answer from those rows.

## Tools

| Tool | Inputs | Example question |
|---|---|---|
| `whoami` | none | "Which section am I in?" |
| `get_my_timetable` | `day` (optional) | "What's my timetable today?" |
| `get_section_timetable` | `section`, `day`, `batch` (optional) | "Show 1CSE01 on Monday" |
| `get_faculty_timetable` | `faculty_name`, `day` (optional) | "What does this faculty member teach on Friday?" |
| `get_class_details` | `subject`, `section`, `batch` (optional) | "Where is my Physics lab?" |
| `list_sections` | `programme` (optional) | "Which ECE sections are there?" |

The agent works out "today" itself and passes a weekday name.

## Example

Call: `get_class_details` with `{"subject": "PHYL"}`, as the demo student.

Result (first row only):

```json
{
  "semester": "Semester I 2026-27",
  "effective_from": "2026-09-07",
  "section": "1CSE01",
  "classes": [
    {"section": "1CSE01", "day": "Tuesday", "start_time": "10:45", "end_time": "11:45",
     "subject": "PHYL", "subject_name": "Engineering Physics Lab", "room": "A1008",
     "faculty": [{"name": "<faculty name>", "batch": "B1"}]}
  ]
}
```

Refusal, when the same student asks for 1CSE05:

```
Students can only view their own section (1CSE01).
```

## Access rules (assumed, to confirm with the university)

| Role | Can see |
|---|---|
| Student | Own section only; no faculty timetables |
| Faculty | Own timetable and the sections they teach |
| Coordinator | Everything |
| Unknown account | Nothing |

## Use it locally

Run these from `timetable_agent/mcp_server`.

First time:

```bash
python3.11 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements-dev.txt
```

```bash
.venv/bin/python -m saptagiri_mcp.loader "/path/to/SOET TT(EC &PC) as on 7 _10_26.xlsx"
```

Test:

```bash
.venv/bin/python -m pytest -q
```

Start over HTTP as a demo student (`http://127.0.0.1:8765/mcp`):

```bash
DEV_USER_EMAIL=student.cse@example.edu .venv/bin/python -m saptagiri_mcp.server --http
```

For a desktop MCP client that uses stdio, configure it like this (use full paths):

```json
{
  "mcpServers": {
    "saptagiri-timetable": {
      "command": "/FULL/PATH/timetable_agent/mcp_server/.venv/bin/python",
      "args": ["-m", "saptagiri_mcp.server"],
      "cwd": "/FULL/PATH/timetable_agent/mcp_server",
      "env": {
        "PYTHONPATH": "/FULL/PATH/timetable_agent/mcp_server",
        "DEV_USER_EMAIL": "student.cse@example.edu"
      }
    }
  }
}
```

Demo accounts: `student.cse@example.edu`, `student.ece@example.edu`,
`faculty.demo@example.edu`, `coordinator.demo@example.edu`.

## Use it with the Gemini Enterprise chat agent (pilot, no sign-in)

1. The server is on Cloud Run (see `mcp_server/DEPLOY_CLOUD_RUN.md`).
2. An admin allows custom MCP data stores, creates one inside the app with
   **No authentication** and the secret server address, and enables the tools.
3. Add the data store to the chat agent with these instructions:

```text
- Use the timetable tools for every question about a class, faculty member,
  room or lab. Answer only from what they return.
- You do not know who the user is. For "my timetable" or "my lab", ask for their
  section (such as 1CSE01) and lab batch (B1 or B2). If they are faculty, ask
  their name. Reuse the answer for the rest of the conversation.
- Then use get_section_timetable or get_class_details with that section and
  batch, or get_faculty_timetable with that name.
- If a result is ambiguous, ask the user which one they mean.
- Never say a person or room is free; the data covers first-year classes only.
```

In this mode the access rules above do not apply: anyone using the agent can see
any section or faculty timetable. Sign-in can be turned on later.

Reference: https://docs.cloud.google.com/gemini/enterprise/docs/connectors/custom-mcp-server/set-up-custom-mcp-server

## Making changes

| Change | Edit |
|---|---|
| New tool | Add the logic and access check in `service.py`, register it in `server.py`, add a test |
| Access rules | `service.py` |
| New timetable file | Run the loader again |
| Real database | New adapter in `repository/` (see README) |
| Faculty spellings | `data/faculty_alias.csv`, then run the loader |

## Take care

- `mcp_server/data/` holds real faculty names. Git ignores it; keep it that way.
- This folder is also an ADK agent. Check what gets uploaded before deploying it,
  so that `mcp_server/data` is not included by accident.
- `AUTH_MODE=dev` trusts a setting instead of a sign-in. It runs on this machine only.
