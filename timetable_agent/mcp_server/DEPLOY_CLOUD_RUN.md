# Cloud Run deployment (pilot, no sign-in)

| | |
|---|---|
| Project | `ge-standard-trail` |
| Region | `asia-south1` (Mumbai) |
| Service | `saptagiri-timetable-mcp` |
| Base URL | `https://saptagiri-timetable-mcp-318133471646.asia-south1.run.app` |
| MCP address | Base URL + `/mcp` |
| Access | Private. Invoker on the service: the Gemini Enterprise service agent |
| Size | 1 CPU, 512 MiB, 0 to 1 instance, billed per request |
| First deployed | 2 December 2026 |
| Live version | `saptagiri-timetable-mcp-00004-65h` (3 December 2026) |

Google checks every caller before the request reaches the app (`roles/run.invoker`
is granted on the service to
`service-318133471646@gcp-sa-discoveryengine.iam.gserviceaccount.com` only; people
with a project-level role that includes invoking Cloud Run can also call it).
The app itself has no sign-in, so **never deploy with `--allow-unauthenticated`**:
that would publish the timetable. Anyone who can use the agent can see any
first-year section or faculty timetable. The data is inside the container image,
so people with read access to the project can get it.

Other services in this project are not ours. Always name the service in commands.

## Redeploy (after code or timetable changes)

Run from `timetable_agent/mcp_server`. Rebuild data first if the timetable changed:

```bash
.venv/bin/python -m saptagiri_mcp.loader "/path/to/SOET TT(EC &PC) as on 7 _10_26.xlsx"
```

```bash
.venv/bin/python -m pytest -q
```

```bash
gcloud run deploy saptagiri-timetable-mcp --source . --project ge-standard-trail --region asia-south1 --no-allow-unauthenticated --service-account timetable-mcp@ge-standard-trail.iam.gserviceaccount.com --min-instances 0 --max-instances 1 --cpu 1 --memory 512Mi --cpu-throttling
```

`data/timetable.db` is uploaded although git ignores it.
Deploying from a fresh clone needs it built first.

## Check

A call with no identity must print 403:

```bash
curl -s -o /dev/null -w "%{http_code}\n" -X POST https://saptagiri-timetable-mcp-318133471646.asia-south1.run.app/mcp
```

With your own Google identity (needs permission to invoke the service) this lists
the six tools:

```bash
curl -s -X POST -H "Authorization: Bearer $(gcloud auth print-identity-token)" -H "Content-Type: application/json" -H "Accept: application/json, text/event-stream" -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}' https://saptagiri-timetable-mcp-318133471646.asia-south1.run.app/mcp
```

## Go back to an earlier version

```bash
gcloud run revisions list --service saptagiri-timetable-mcp --project ge-standard-trail --region asia-south1
```

```bash
gcloud run services update-traffic saptagiri-timetable-mcp --project ge-standard-trail --region asia-south1 --to-revisions REVISION_NAME=100
```

Versions before `00004` answer only at an address with a key, so the current data
store would stop working. After switching back, later deploys receive no traffic
until you run `update-traffic` with `--to-latest`.

Logs:

```bash
gcloud run services logs read saptagiri-timetable-mcp --project ge-standard-trail --region asia-south1 --limit 50
```

## Connect Gemini Enterprise

Connected on 3 December 2026. Steps and agent instructions: `MCP_USAGE.md`.

If a new project blocks custom MCP data stores, an admin must first override that
organisation policy and allow `saptagiri-timetable-mcp-318133471646.asia-south1.run.app`.

Reference: https://docs.cloud.google.com/gemini/enterprise/docs/connectors/custom-mcp-server/set-up-custom-mcp-server

## Cost

Free allowance (request-based billing): 2 million requests, 180,000 vCPU-seconds,
360,000 GiB-seconds a month; usage beyond it, image storage, builds and outbound
data can be charged. The allowance is shared with other services on the billing account.

## Stop or remove

Stop Gemini Enterprise access:

```bash
gcloud run services remove-iam-policy-binding saptagiri-timetable-mcp --project ge-standard-trail --region asia-south1 --member=serviceAccount:service-318133471646@gcp-sa-discoveryengine.iam.gserviceaccount.com --role=roles/run.invoker
```

Delete the service (images stay in Artifact Registry `cloud-run-source-deploy` until removed):

```bash
gcloud run services delete saptagiri-timetable-mcp --project ge-standard-trail --region asia-south1
```

## Adding sign-in later

Set `AUTH_MODE=google`, `GOOGLE_CLIENT_ID` and `PUBLIC_URL` in the `Dockerfile` or
service settings, create an OAuth client with redirect URL
`https://vertexaisearch.cloud.google.com/oauth-redirect`, add accounts in
`data/users.csv` (`email,role,section,batch,faculty_name`), rebuild and redeploy.
