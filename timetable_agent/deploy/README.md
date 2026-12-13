# Deploying the Timetable Builder

The agent runs on Cloud Run as an A2A server (`timetable-builder-a2a`, project `ge-standard-trail`, `us-central1`), and is
registered in Gemini Enterprise as an A2A agent. Chat progress is kept in the sessions of an existing Agent Runtime
(`ENGINE_ID` in `deploy.sh`).

| File | What it is |
|------|------------|
| `main.py` | The server: wraps `timetable_builder.agent.agent.root_agent` with `to_a2a`, announces the A2UI extension |
| `Dockerfile` | The image: Python 3.11, these files and the `timetable_builder` package |
| `requirements.txt` | Pinned packages for the server |
| `deploy.sh` | Redeploys the existing service from a clean staging folder (only the package and these files are uploaded) |

```bash
bash deploy/deploy.sh
```

Redeploying replaces the running version in place; it creates no new service, role or registration.

Check it locally first (no cloud calls; sessions in memory):

```bash
SESSIONS=memory GOOGLE_CLOUD_PROJECT=x ENGINE_ID=1 SERVICE_URL=http://localhost:8080/ PYTHONPATH=. uvicorn --app-dir deploy main:app --port 8080
```

## Name and suggestions on the start page
`start_page.json` holds the agent's name, description and the suggestions people click in Gemini Enterprise. The deploy script
does not send it: PATCH the registered agent with it (updateMask=displayName,description,starterPrompts) after changing it.
`tests/agent/flow/test_home.py` clicks each suggestion as it is written there.
