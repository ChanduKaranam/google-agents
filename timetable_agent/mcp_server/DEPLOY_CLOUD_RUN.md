# Cloud Run deployment (pilot, no sign-in)

| | |
|---|---|
| Project | `ge-standard-trail` |
| Region | `asia-south1` (Mumbai) |
| Service | `saptagiri-timetable-mcp` |
| Base URL | `https://saptagiri-timetable-mcp-318133471646.asia-south1.run.app` |
| MCP address | Base URL + `/mcp/` + the key in `data/access_key.txt` |
| Size | 1 CPU, 512 MiB, 0 to 1 instance, billed per request |
| First deployed | 2 December 2026 |

**The full MCP address is the password.** Do not put it in git, documents or chat
groups. It also appears in the request logs, and the key and data are inside the
container image, so people with read access to the project can get them.
The service is public: anyone using the agent, or holding the address, can see
any first-year section or faculty timetable.

Other services in this project are not ours. Always name the service in commands.

## Redeploy (after code, timetable or key changes)

Run from `timetable_agent/mcp_server`. Rebuild data first if the timetable changed:

```bash
.venv/bin/python -m saptagiri_mcp.loader "/path/to/SOET TT(EC &PC) as on 7 _10_26.xlsx"
```

To change the key (then update the address in Gemini Enterprise):

```bash
python3 -c "import secrets;print(secrets.token_urlsafe(24))" > data/access_key.txt
```

```bash
.venv/bin/python -m pytest -q
```

```bash
gcloud run deploy saptagiri-timetable-mcp --source . --project ge-standard-trail --region asia-south1 --allow-unauthenticated --min-instances 0 --max-instances 1 --cpu 1 --memory 512Mi --cpu-throttling
```

`data/timetable.db` and `data/access_key.txt` are uploaded although git ignores them.
Deploying from a fresh clone needs both created first.

## Check

Without the key this must print 404:

```bash
curl -s -o /dev/null -w "%{http_code}\n" -X POST https://saptagiri-timetable-mcp-318133471646.asia-south1.run.app/mcp
```

Logs:

```bash
gcloud run services logs read saptagiri-timetable-mcp --project ge-standard-trail --region asia-south1 --limit 50
```

## Connect Gemini Enterprise

1. Admin: override the organisation policy that blocks custom MCP data stores and
   allow `saptagiri-timetable-mcp-318133471646.asia-south1.run.app`.
2. In the app, under connected data stores, add a **Custom MCP server**. Choose
   **No authentication** and enter the full MCP address.
3. **Actions → Reload custom actions**, select the six tools, **Enable actions**.
4. Edit the chat agent: under **Data and tools** add the data store, and add the
   instructions from `../MCP_USAGE.md`.

Reference: https://docs.cloud.google.com/gemini/enterprise/docs/connectors/custom-mcp-server/set-up-custom-mcp-server

Not yet proven: that Gemini Enterprise connects to this service.

## Cost

Free allowance (request-based billing): 2 million requests, 180,000 vCPU-seconds,
360,000 GiB-seconds a month; usage beyond it, image storage, builds and outbound
data can be charged. The allowance is shared with other services on the billing account.

## Stop or remove

Stop public access:

```bash
gcloud run services remove-iam-policy-binding saptagiri-timetable-mcp --project ge-standard-trail --region asia-south1 --member=allUsers --role=roles/run.invoker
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
