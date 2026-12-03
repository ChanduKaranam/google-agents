# Building an MCP Server for Gemini Enterprise — the ExamMitra playbook

How we created, built, and deployed the ExamMitra MCP server, written so you can
repeat it for any future agent. Every command here was actually run; the gotchas
at the end each cost us real debugging time.

---

## 0. What an MCP server is (30 seconds)

MCP (Model Context Protocol) is how an AI agent calls your code. Your server
exposes **tools** (plain functions with typed parameters) over one HTTP endpoint.
Gemini Enterprise (GE) connects to it as a "Custom MCP Server" data store, then
your no-code agent can call the tools like built-in abilities.

GE's hard rules:
- **Streamable HTTP transport only** (SSE is not supported), endpoint at `/mcp`.
- Hosted on **Cloud Run with the default `*.run.app` URL** — a custom domain or
  load balancer drops GE's ID token and you get 401/403.
- The service is **private**; GE authenticates with a Google-signed ID token
  (`X-Serverless-Authorization`). You grant `roles/run.invoker` to GE's service
  agent and pick **"No authentication"** in the GE console.
- Every tool should carry `readOnlyHint: true`, or GE asks the user to confirm
  every call. Keep fewer than 20 tools with short descriptions.

---

## 1. CREATE — project and server code

### 1.1 Project skeleton (uv)

```bash
mkdir mcp_server && cd mcp_server
uv init --name exammitra-mcp --python 3.12
uv add "mcp[cli]" google-cloud-firestore google-cloud-aiplatform rapidfuzz uvicorn
```

Layout we used:

```
mcp_server/
  app/
    server.py    # MCPServer + the tools + the ASGI app
    data.py      # Firestore client + in-memory cache
    resolve.py   # fuzzy matching + semantic search
  tests/client_test.py   # real MCP client test over Streamable HTTP
  Dockerfile
  .gcloudignore           # .venv/ __pycache__/ tests/
```

### 1.2 The server core (`app/server.py`)

```python
from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from starlette.applications import Starlette
from starlette.routing import Mount, Route
from mcp.server.transport_security import TransportSecuritySettings
from contextlib import asynccontextmanager

RO = ToolAnnotations(read_only_hint=True, open_world_hint=False)
mcp = MCPServer("ExamMitra")

@mcp.tool(title="Exam rooms for a section", annotations=RO)
def find_exam_rooms_for_section(section: str) -> dict:
    """Room allocation for a section like 3CSE05 (typos ok)."""
    ...  # read from the in-memory cache, never raise:
    # miss -> {"found": False, "reason": ..., "suggestions": [...]}

@asynccontextmanager
async def lifespan(app):
    CACHE.ensure_fresh()                  # warm the cache before serving
    async with mcp.session_manager.run(): # REQUIRED when mounted (see gotchas)
        yield

app = Starlette(
    routes=[
        Route("/healthz", health, methods=["GET"]),
        Mount("/", app=mcp.streamable_http_app(
            streamable_http_path="/mcp",
            stateless_http=True,          # GE needs stateless
            json_response=True,           # plain JSON, no SSE frames
            transport_security=TransportSecuritySettings(
                enable_dns_rebinding_protection=False),  # see gotcha #4
        )),
    ],
    lifespan=lifespan,
)
```

Run locally: `PORT=8787 uv run python -m app.server`, then test with a real MCP
client (`tests/client_test.py`): initialize → tools/list → tools/call.

### 1.3 Design rules that made the tools agent-friendly

| Rule | Why |
|---|---|
| Never raise — return `{"found": false, "reason", "suggestions"}` | An exception becomes a useless error bubble in GE; suggestions let the agent self-correct |
| `last_updated` in every result | The agent can tell students how fresh the data is |
| Inputs case/space/hyphen-insensitive; alias table + rapidfuzz | Students type "3 cse 5", "cse-ds" |
| "today"/"tomorrow" resolved in Asia/Kolkata | The model shouldn't do date math |
| Whole dataset cached in memory; refresh only when `meta/status` changes (poll ≤5 min) | Instant answers, near-zero Firestore reads |
| Compact JSON, <20 tools, one-line docstrings | GE routes better and renders faster |

---

## 2. BUILD — container

`Dockerfile`:

```dockerfile
FROM python:3.12-slim
WORKDIR /srv
COPY pyproject.toml uv.lock* ./
RUN pip install --no-cache-dir uv && \
    uv export --no-dev --no-emit-project --no-hashes -o req.txt && \
    pip install --no-cache-dir -r req.txt
COPY app ./app
ENV PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python", "-m", "app.server"]      # app reads $PORT (Cloud Run sets it)
```

`.gcloudignore` (without it the local `.venv` gets uploaded and breaks the build):

```
.venv/
__pycache__/
tests/
*.pyc
```

You don't call docker yourself — `gcloud run deploy --source .` sends the folder
to **Cloud Build**, which builds this Dockerfile and pushes the image to
**Artifact Registry** (repo `cloud-run-source-deploy` in the deploy region).

---

## 3. DEPLOY — Cloud Run + security wiring

```bash
PROJECT=ge-standard-trail
REGION=asia-south1
NUMBER=318133471646   # project number

# 3.1 read-only runtime identity
gcloud iam service-accounts create exammitra-mcp --project $PROJECT
gcloud projects add-iam-policy-binding $PROJECT \
  --member="serviceAccount:exammitra-mcp@$PROJECT.iam.gserviceaccount.com" \
  --role=roles/datastore.viewer          # read-only DB access
gcloud projects add-iam-policy-binding $PROJECT \
  --member="serviceAccount:exammitra-mcp@$PROJECT.iam.gserviceaccount.com" \
  --role=roles/aiplatform.user           # query embeddings only

# 3.2 deploy — PRIVATE, scale-to-zero
gcloud run deploy exammitra-mcp --source . --project $PROJECT --region $REGION \
  --no-allow-unauthenticated \
  --service-account exammitra-mcp@$PROJECT.iam.gserviceaccount.com \
  --min-instances 0 --max-instances 3 --memory 512Mi \
  --set-env-vars GOOGLE_CLOUD_PROJECT=$PROJECT,EXAMMITRA_DB=exammitra

# 3.3 let ONLY Gemini Enterprise call it
gcloud run services add-iam-policy-binding exammitra-mcp \
  --project $PROJECT --region $REGION \
  --member="serviceAccount:service-$NUMBER@gcp-sa-discoveryengine.iam.gserviceaccount.com" \
  --role=roles/run.invoker
```

### 3.4 Verify the deployment (do all four)

```bash
URL=$(gcloud run services describe exammitra-mcp --region $REGION \
      --project $PROJECT --format='value(status.url)')

# (a) anonymous access must FAIL
curl -s -o /dev/null -w "%{http_code}\n" -X POST $URL/mcp -d '{}'   # expect 403

# (b) with a temporary invoker grant for yourself: full MCP handshake
TOK=$(gcloud auth print-identity-token)
curl -s -X POST $URL/mcp -H "Authorization: Bearer $TOK" \
  -H "Content-Type: application/json" -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"t","version":"1"}}}'
# then tools/list (check every tool has readOnlyHint) and a tools/call
# ...and REMOVE your temporary invoker binding afterwards.

# (c) no public bindings anywhere
gcloud run services get-iam-policy exammitra-mcp --region $REGION --project $PROJECT \
  | grep allUsers   # expect no output
```

### 3.5 Attach in Gemini Enterprise (console, ~5 min)
App → Connected data stores → New data store → **Custom MCP Server** →
**No authentication** → paste `https://…run.app/mcp` → Create → wait **Active** →
Actions → **Reload custom actions** → enable the tools → add the data store to
your agent. (Full click-by-click + troubleshooting: `GE_CONNECT_STEPS.md`.)

---

## 4. Gotchas that cost us real time (read before your next server)

1. **SDK API moved**: in `mcp` v2.x the class is `MCPServer` (not FastMCP) and
   `stateless_http` / `json_response` / `streamable_http_path` are arguments of
   **`streamable_http_app()`**, not the constructor.
2. **Mounted lifespan is dead code**: when you `Mount()` the MCP app inside
   Starlette, its internal lifespan never runs — you must wrap
   `mcp.session_manager.run()` in the OUTER app's lifespan or every request 500s.
3. **Cloud Build failures**: add `.gcloudignore` (the uploaded `.venv` broke the
   build) and use `uv export --no-emit-project --no-hashes` (the project itself
   is not pip-installable from a requirements file with hashes).
4. **HTTP 421 "Invalid Host header"**: the SDK's DNS-rebinding protection rejects
   Cloud Run's `*.run.app` hostnames. Disable it
   (`TransportSecuritySettings(enable_dns_rebinding_protection=False)`) — IAM
   (`run.invoker`) is the real access control on a private service.
5. **IAM grants can silently fail / lag**: after creating service accounts,
   VERIFY the bindings exist before deploying (our first container crashed with
   403 because the viewer role never landed), and expect a few minutes of
   propagation for brand-new roles.
6. **GET /healthz returns Google's 404 page externally** on a private service —
   Google's frontend behavior, harmless: GE only POSTs `/mcp`, and Cloud Run
   probes the port directly.
7. **Eventarc → Cloud Run *Job* destinations weren't supported** in this
   project's API. The working auto-reload pattern: Cloud Scheduler every 5 min →
   job compares GCS blob *generations* against a stored fingerprint → exits in
   seconds if nothing changed, reloads if it did.

---

## 5. The result (reference deployment)

| Item | Value |
|---|---|
| Endpoint | `https://exammitra-mcp-gkbrnu6o5a-el.a.run.app/mcp` |
| Service | Cloud Run `exammitra-mcp`, asia-south1, private, min 0 / max 3, 512Mi |
| Identity | `exammitra-mcp@…` — datastore.viewer + aiplatform.user only |
| Database | Firestore named DB `exammitra` (Native, asia-south1), vector index on `knowledge_chunks.embedding` |
| Tools | 14, all `readOnlyHint: true` |
| QA | 0 critical / 0 major; 15/15 semantic relevance; no public access; ~₹20–140/month |
