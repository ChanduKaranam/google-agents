---
name: ge-deploy
description: Deploy and register a Google ADK agent into the team's Gemini Enterprise apps (TL-GE-Standard-Aug-2026 trial or LMS-GE-Agents) in the ge-standard-trail GCP project. Covers IAM access, adk deploy, GE registration, and making the agent visible. Trigger /ge-deploy.
---

# Deploy an agent to the team's Gemini Enterprise apps

Use this when deploying an ADK agent into Gemini Enterprise in the `ge-standard-trail`
GCP project. Full generic runbook: `DEPLOYING_ADK_AGENTS.md` in the repo root.

> **A skill cannot grant you access.** Access is Google IAM. If `gcloud` commands below
> return `PERMISSION_DENIED`, you have not been granted roles yet — see **Access** first.

## Fixed coordinates (verified live 2026-11-26)

| Thing | Value |
|---|---|
| GCP project | `ge-standard-trail` (project number `318133471646`) |
| Runtime region | `us-central1` |
| Runtime service account | `318133471646-compute@developer.gserviceaccount.com` (needs `aiplatform.user` + `datastore.user` + `editor`) |
| **GE app — trial** | `tl-ge-standard-aug-2026_1786977983132` (TL-GE-Standard-Aug-2026), location `global` |
| **GE app — LMS** | `lms-ge-agents_1791277945891` (LMS-GE-Agents), location `global` |

Pick the app that fits: learning/education agents generally belong in **LMS-GE-Agents**;
use the trial app for experiments. The engine id you choose is `APP_ID` below.

## Access (one-time per person — done by the project owner)

A skill file can't give access. The project owner (`tilak@tilicho.in`, holds `iam.admin`
on `ge-standard-trail`) grants each peer, per their Google account email:

```bash
for ROLE in aiplatform.admin run.admin discoveryengine.agentspaceAdmin iam.serviceAccountUser; do
  gcloud projects add-iam-policy-binding ge-standard-trail \
    --member="user:PEER@EMAIL" --role="roles/$ROLE"
done
```

Then each peer, on their own machine:

```bash
gcloud auth login
gcloud config set project ge-standard-trail
gcloud auth list          # your account should show with a *
```

One-time per project (already done, safe to re-run):

```bash
gcloud services enable aiplatform.googleapis.com discoveryengine.googleapis.com \
  run.googleapis.com storage.googleapis.com --project=ge-standard-trail
```

## 1. Deploy the agent

⚠️ Use the repo's venv `adk` — the system `adk` runs Python 3.10 and **fails** deploy
(`Plain typing.TypeAlias is not valid as type argument`).

**Plain / Agent Engine agent** (plain text, e.g. `doubt_solver`):

```bash
.venv/bin/adk deploy agent_engine --project=ge-standard-trail \
  --region=us-central1 --display_name="My Agent" \
  --description="One line the GE router uses to decide when to call this agent." \
  my_agent
# prints: projects/ge-standard-trail/locations/us-central1/reasoningEngines/ENGINE_ID  — SAVE IT
```

**A2UI / rich-card agent** (tappable cards, e.g. `medsight`, `scratch_win`): these are
Cloud Run services, not Agent Engine. Build from the agent's Dockerfile. `--source`
respects `.gitignore`, so `.env` is ignored — pass config via `--set-env-vars`:

```bash
gcloud run deploy my-agent-a2ui --source . --region=us-central1 --project=ge-standard-trail \
  --set-env-vars=GOOGLE_GENAI_USE_VERTEXAI=1,GOOGLE_CLOUD_PROJECT=ge-standard-trail,GOOGLE_CLOUD_LOCATION=us-central1
# use the canonical status.url (…-gkbrnu6o5a-uc.a.run.app) as A2A_PUBLIC_URL, not the projectnumber URL
```

## 2. Register it in a GE app

```bash
APP_ID=lms-ge-agents_1791277945891   # or tl-ge-standard-aug-2026_1786977983132
TOKEN=$(gcloud auth print-access-token)
curl -s -X POST -H "Authorization: Bearer $TOKEN" \
  -H "X-Goog-User-Project: ge-standard-trail" -H "Content-Type: application/json" \
  "https://discoveryengine.googleapis.com/v1alpha/projects/ge-standard-trail/locations/global/collections/default_collection/engines/$APP_ID/assistants/default_assistant/agents" \
  -d '{
    "displayName": "My Agent",
    "description": "Description the GE router uses to decide whether to invoke this agent.",
    "adkAgentDefinition": {
      "provisionedReasoningEngine": {
        "reasoningEngine": "projects/ge-standard-trail/locations/us-central1/reasoningEngines/ENGINE_ID"
      }
    }
  }'
# -> returns the new GE agent, including its AGENT_ID. Save it.
```

For an A2UI / Cloud Run agent, register with `a2aAgentDefinition.jsonAgentCard` (the full
agent-card JSON serialized as a string) instead of `adkAgentDefinition` — see
`medsight/a2a_server.py` for the card and `DEPLOYING_ADK_AGENTS.md`.

⚠️ Call only `discoveryengine.googleapis.com` (not the `global-` host too) — each host
creates a **separate** agent, giving you duplicates.

## 3. Make it visible (REQUIRED — registered ≠ visible)

A registered agent shows `ENABLED` but is invisible in the chat/gallery until it has a
`sharingConfig`. This is **not** console-only — PATCH it:

```bash
curl -s -X PATCH -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "X-Goog-User-Project: ge-standard-trail" -H "Content-Type: application/json" \
  "https://discoveryengine.googleapis.com/v1alpha/projects/ge-standard-trail/locations/global/collections/default_collection/engines/$APP_ID/assistants/default_assistant/agents/AGENT_ID?updateMask=sharingConfig" \
  -d '{"sharingConfig":{"scope":"ALL_USERS"}}'
# starter prompts: same call with ?updateMask=starterPrompts
```

## 4. Verify — DEPLOYED, not just local

`adk web` uses a different code path than GE; file upload, memory, and blank-reply bugs
only show up once deployed. Open the GE chat yourself and run one real task end to end
before letting users in.

## Gotchas that cost real time

- Use `.venv/bin/adk` (system Python 3.10 fails deploy).
- **Quota is 90 requests/min/region** — an orchestrator that fans out to sub-agents burns
  several per turn, so real capacity is well under 90 users. Request an increase BEFORE a pilot.
- **A2UI cards render only on the Cloud Run / A2A path**, never on the Agent Engine path.
- A **Gemini built-in tool** (`google_search`, `url_context`, `code_execution`) **cannot
  share an agent with custom function tools** — give each built-in its own leaf agent and
  reach it via `AgentTool`. ADK does not warn you; it fails at the Gemini API.
- Uploaded files arrive as **artifacts, not text** — give the root the `load_artifacts`
  tool or it will see a filename with no content and may hallucinate it.
- Deployed agents count against a **100-per-project** cap; delete throwaway ones with
  `DELETE …/reasoningEngines/ID?force=true`.

## List / clean up

```bash
# list deployed reasoning engines
gcloud beta ai reasoning-engines list --region=us-central1 --project=ge-standard-trail
# list GE apps (to confirm APP_IDs)
curl -s -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "X-Goog-User-Project: ge-standard-trail" \
  "https://discoveryengine.googleapis.com/v1alpha/projects/ge-standard-trail/locations/global/collections/default_collection/engines" | python3 -m json.tool
```
