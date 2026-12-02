# Attaching the ExamMitra MCP server to your existing GE agent
*(click-by-click, for a non-developer — you do these in the Google Cloud / Gemini Enterprise console)*

The MCP server URL: **`https://exammitra-mcp-gkbrnu6o5a-el.a.run.app/mcp`** (filled in at the bottom of this file after deploy;
it always ends in `.run.app/mcp`).

## One-time prerequisites
1. **Org policy** — if data-store creation fails with a policy error:
   Console → IAM & Admin → **Organization Policies** → search
   **"Disable custom mcp server connector for gemini enterprise"** → select the
   `ge-standard-trail` project scope → **Manage policy** → Override parent's policy →
   **Not enforced** → Set policy.
2. **Your role** — the account doing the clicks needs **Discovery Engine Editor**
   (`roles/discoveryengine.editor`) on `ge-standard-trail`.
   (IAM & Admin → IAM → your email → edit → add role.)
3. **Egress** — only if your org restricts outbound domains: allow `*.run.app`.
4. Server-side access is already granted: the service is **private** and
   `service-318133471646@gcp-sa-discoveryengine.iam.gserviceaccount.com`
   holds `roles/run.invoker`. GE authenticates with its own Google-signed ID token —
   that's why in GE you choose **No authentication**.

## Create the MCP data store (once)
1. Console → **Gemini Enterprise** → **Apps** → open your app (TL-GE-Standard-Aug-2026).
2. Left nav → **Connected data stores** → **New data store**.
3. Search **Custom MCP Server** → **Add MCP server**.
4. Authentication: **No authentication** → **Continue**.
5. MCP Server URL: paste **`https://exammitra-mcp-gkbrnu6o5a-el.a.run.app/mcp`** (must be the default `.run.app` URL — never a
   custom domain or load balancer, the ID token gets lost → 401/403).
6. Description: paste the text from `MCP_SERVER_DESCRIPTION.txt`.
7. Data store name: `exammitra-mcp` · location: global → **Create** → wait until **Active**.
8. Open the data store → **Actions** tab → **Reload custom actions** → you should see the
   14 ExamMitra tools, all OFF → select all → **Enable actions**.

## Attach to your EXISTING ExamMitra agent(s)
1. Gemini Enterprise → **Agents** → open **ExamMitra** (your no-code agent).
2. Edit → **Tools / Data stores** section → **Add** → pick the `exammitra-mcp` data store.
3. Enable for the agent the tools listed for it in `AGENT_TOOL_MAP.md`, and paste that
   file's instruction paragraph into the agent's instructions.
4. Repeat for each subagent (Timetable / Seating / Faculty Directory) with their tool
   subsets per `AGENT_TOOL_MAP.md`.
5. Save. Test with: "Where does 3CSE05 write the exam on 11 Dec?"

## After ANY tool change on the server
Data store → **Actions → Reload custom actions**, then re-save the agents.

## Troubleshooting
| Symptom | Cause → fix |
|---|---|
| 401/403 when creating the data store | URL is not the default `.run.app` one, or run.invoker missing for `service-318133471646@gcp-sa-discoveryengine…` → re-run `infra/deploy.sh` step 5 |
| "No tools listed" | Forgot **Reload custom actions**, or server cold-start timeout → retry once |
| GE asks the student to CONFIRM every call | A tool lost its `readOnlyHint` annotation → redeploy server, Reload custom actions |
| Timeouts | Cold start on min-instances 0; first call can take ~10 s → retry; raise min-instances to 1 during exam week if needed |
| Policy error on creation | Org policy override (prerequisite 1) not applied at the right scope |
