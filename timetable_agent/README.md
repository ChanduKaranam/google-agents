# Timetable Builder

A Gemini Enterprise agent that guides a university timetable coordinator through building a timetable in six steps, with
a side panel beside the chat (A2UI): 1 academic details, 2 time slots, 3 the empty timetable, 4 subjects, 5 rooms,
6 teachers. The AI only talks; every read, check and placement is a program, so the same input always gives the same result.

## Layout

```
timetable_builder/            the package
  engine/                     the program: plain Python, no ADK, no AI of its own
    reading/                  turn any file (our template, other layouts, text, pictures, PDFs) into our rows
    data/                     our data format, merging inputs, checks and doubts, the review file, the setup
    scheduling/               the week, rules.py (the university's rules), placing subjects, teachers, moves, rooms
    reports/                  a section's grid and the Excel timetables
    session.py                the coordinator's session as plain functions on a JSON state
  ui/                         the side-panel screens (A2UI v0.9 messages)
  agent/                      the ADK agent
    agent.py                  the model, its tools and callbacks put together (root_agent)
    instructions.md           what the model is told — edit the words here
    tools.py, callbacks.py    what the model may call; what runs before and after each turn
    steps/                    one module per step of the guided flow
deploy/                       the Cloud Run server, Dockerfile and deploy script (see deploy/README.md)
tests/                        mirrors the package: tests/engine/..., tests/ui, tests/agent (+ agent/flow for the steps)
RULES.md                      the university's rules, and which ones the program checks
```

`agent.py`, `__init__.py`, `requirements.txt` and `mcp_server/` at this level are an older placeholder agent and are not
part of the Timetable Builder.

## Tests

From this folder, with ADK on the path:

```bash
PYTHONPATH=../.venv/lib/python3.11/site-packages mcp_server/.venv/bin/python -m pytest -c tests/pytest.ini tests -q
```

Tests use made-up data only. Real university files are never kept in this repository.

## Rules

Only the university's own rules are used: see [RULES.md](RULES.md). They live in code in
`timetable_builder/engine/scheduling/rules.py`.
