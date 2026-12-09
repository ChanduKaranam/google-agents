# Saptagiri timetable MCP server

Read-only MCP server for the student and faculty chat agent. It currently reads a
temporary SQLite database built from the SOET timetable workbook.

```
MCP client (chat agent)
      |
server.py      tools, identity, logging
service.py     role rules and answers (no SQL)
repository/    base.py = interface   sqlite.py = temporary database
```

## Run

```bash
python3.11 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements.txt
```

```bash
.venv/bin/python -m saptagiri_mcp.loader "/path/to/SOET TT(EC &PC) as on 7 _10_26.xlsx"
```

```bash
.venv/bin/python -m pytest -q
```

Local HTTP server at `http://127.0.0.1:8765/mcp`, acting as a demo student:

```bash
DEV_USER_EMAIL=student.cse@example.edu .venv/bin/python -m saptagiri_mcp.server --http
```

Without `--http` it speaks stdio, for desktop MCP clients.

## Tools

| Tool | Answers |
|---|---|
| `whoami` | Role, section, batch or faculty name |
| `get_my_timetable` | The signed-in person's own classes |
| `get_section_timetable` | One section's classes |
| `get_faculty_timetable` | One faculty member's first-year classes |
| `get_class_details` | When, where and who for a subject or lab |
| `list_sections` | Section codes |

All tools accept an optional day where it makes sense. None can change data, and
none accepts an email or role: identity comes from sign-in (off in the pilot).

## Who can see what

| Role | Default (`*_SCOPE=own`) | With `all` |
|---|---|---|
| Student | Own section only | Any section and faculty timetable |
| Faculty | Own timetable and sections they teach | Any section and faculty timetable |
| Coordinator | Everything | |
| Unknown account | Nothing | |

These defaults are assumptions until the university decides.

With `AUTH_MODE=none` (the current pilot) there are no roles: anyone who can reach
the server can see any section or faculty timetable, and the agent asks the user
who they are. The app checks nobody, so host it only as a private service.

## Demo accounts (made up)

`student.cse@example.edu` (1CSE01, B1), `student.ece@example.edu` (1ECE01, B2),
`faculty.demo@example.edu`, `coordinator.demo@example.edu`.

## Settings (environment variables)

| Name | Default |
|---|---|
| `DATA_BACKEND` | `sqlite`, or `firestore` (version 2, schema in `../docs/firestore_schema.md`; no sign-in accounts yet) |
| `FIRESTORE_PROJECT`, `FIRESTORE_DATABASE` | from the credentials, `timetable-agent` |
| `SQLITE_PATH` | `data/timetable.db` |
| `AUTH_MODE` | `dev` (loopback only), `google`, or `none` (pilot: no sign-in; use only behind a private host such as Cloud Run IAM) |
| `DEV_USER_EMAIL` | empty, so every call is refused |
| `GOOGLE_CLIENT_ID`, `PUBLIC_URL` | required for `google` |
| `STUDENT_SCOPE`, `FACULTY_SCOPE` | `own` |
| `HOST`, `PORT` | `127.0.0.1`, `8765` |

Calls are logged to `logs/queries.jsonl`, or to stderr with `LOG_PATH=-`.
HTTP replies are plain JSON with no session.

## Switching to the real database

1. Add `saptagiri_mcp/repository/<name>.py` implementing `TimetableRepository`
   (7 read-only methods, see `base.py`).
2. Register it in `repository/__init__.py` under `BACKENDS`.
3. Set `DATA_BACKEND=<name>` plus its connection settings in `config.py`.
4. Run the tests against it.

Tools, role rules and the chat agent do not change. `schema.sql` is the data
contract for the builder agent: it writes a `draft` version and publishing marks
exactly one version `published`, which is all this server reads. Give this server
a read-only database account.

## Faculty names

The workbook spells some people in more than one way, so one person's timetable
can be split. To fix:

1. `.venv/bin/python -m saptagiri_mcp.suggest_aliases`
2. A coordinator fills `agreed_name` for rows that really are the same person.
3. Save as `data/faculty_alias.csv` and run the loader again.

The suggestions include false matches. Do not merge without confirmation.

## Deployment and Gemini Enterprise

Deployed to Cloud Run as a private service and connected to Gemini Enterprise
(pilot, no sign-in). Deploying: `DEPLOY_CLOUD_RUN.md`. Agent setup: `MCP_USAGE.md`.

## Data handling

`data/` holds real faculty names. It is excluded from git; do not publish it.
