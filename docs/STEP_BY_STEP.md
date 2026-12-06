# ExamMitra — What We Created, Step by Step

A plain walkthrough of everything built, in the exact order we built it
(2026-12-02 → 2026-12-03). Each step says **what was created** and **how**.
For the dense end-to-end story see `PROJECT_DOCUMENTATION.md`.

**The goal:** the ExamMitra no-code agent in Gemini Enterprise could only
talk — we built the backend that makes it accurate for the IA2 exams
(7–15 Dec 2026, semesters 1/3/5, Sapthagiri NPS University SoET).

```
Student → ExamMitra agent (GE, no-code) → MCP server (Cloud Run, private)
        → Firestore "exammitra" ← ingest pipeline ← Excel/PDF uploads
```

---

## What is MCP, and how is an MCP server made?

### The concept

**MCP (Model Context Protocol)** is an open protocol — created by Anthropic,
now an open standard adopted across the industry (Claude, Gemini Enterprise,
OpenAI, many IDEs) — that standardizes how an AI agent talks to external
tools and data. Think of it as **"USB-C for AI"**: before MCP, every
agent↔backend integration was a custom one-off; with MCP, any
MCP-speaking agent can plug into any MCP server without either side knowing
the other in advance.

It's a **client–server** protocol over **JSON-RPC 2.0**:

- The **MCP client** lives inside the AI host — here, **Gemini Enterprise is
  the client**. It discovers what a server offers and calls it on the
  agent's behalf.
- The **MCP server** is *your* program. It exposes capabilities —
  mainly **tools** (functions the model can call, each with a name,
  description, and typed JSON input schema), plus optionally *resources*
  (readable data) and *prompts*.
- The conversation is always the same three verbs:
  `initialize` (handshake) → `tools/list` (client asks "what can you do?")
  → `tools/call` (client invokes one tool with arguments, gets JSON back).
  That `tools/list` step is why GE could auto-discover our 14 tools the
  moment we pasted the URL — we never registered them anywhere.

Two standard **transports** carry that JSON-RPC: **stdio** (the server runs
as a local subprocess — what desktop IDE integrations use) and **Streamable
HTTP** (the server is a web endpoint — what remote/cloud hosts like GE
require). We used Streamable HTTP.

### So… library or platform? How are MCP servers created?

**An MCP server is just a program you write with an SDK (library) — there is
no platform you must build it on.** The official SDKs (Python, TypeScript,
Java, C#, Kotlin…) implement all the protocol plumbing — JSON-RPC, the
handshake, schema generation, transports — so your code is basically
*decorated functions*. Where that program **runs** is a separate, free
choice: your laptop (stdio), any container host, a VM, or serverless.

| Piece | What it is | What we chose |
|---|---|---|
| Protocol | MCP (open spec, JSON-RPC 2.0) | — same for everyone |
| **Library** (how the server is *created*) | Official MCP SDK for your language | **Python SDK — `mcp>=2.3.0`** (`pip install "mcp[cli]"`) |
| Transport | stdio or Streamable HTTP | Streamable HTTP at `/mcp` (stateless, JSON) |
| **Hosting** (where it *runs* — any platform works) | laptop / container / VM / serverless | **Cloud Run** (we picked it for IAM auth + scale-to-zero; it's a hosting choice, not an MCP requirement) |
| Client (consumes it) | Any MCP host | Gemini Enterprise's Custom-MCP connector |

(Platforms *do* exist as shortcuts — e.g. GE's own built-in connectors, or
services that host MCP servers for you — but anything custom like ours is
written with the SDK. The server is ordinary code; you could run this exact
one on a laptop.)

### How we created ours, concretely

The entire server is **one Python app** (`mcp_server/app/`, ~4 files). The
pattern, straight from our `server.py`:

```python
from mcp.server import MCPServer
from mcp.types import ToolAnnotations

RO = ToolAnnotations(read_only_hint=True, open_world_hint=False)
mcp = MCPServer("ExamMitra")                 # 1. the server object

@mcp.tool(title="My exam (paper + rooms)", annotations=RO)   # 2. a tool = a decorated function
def my_exam(semester: int, branch: str, section: str = "", date: str = "") -> dict:
    """IA2 paper + rooms for a student. Branch aliases and 'today'/'tomorrow' work."""
    ...                                       # look up the in-memory cache, return a dict

# 3. expose it over Streamable HTTP, mounted in a Starlette web app
app = Starlette(routes=[
    Mount("/", app=mcp.streamable_http_app(
        streamable_http_path="/mcp", stateless_http=True, json_response=True)),
])
```

That's genuinely all an MCP server is. The SDK turns each decorated
function into a protocol-visible tool: the **type hints become the JSON
input schema** and the **docstring becomes the tool description** the model
reads when deciding what to call. We repeated the decorator 14 times — one
per question students ask (timetable, rooms, faculty, semantic search,
data status, …).

Our specific build choices and why:

- **`read_only_hint=True` on every tool** — tells the client no tool
  mutates anything; GE therefore runs them without asking the student to
  confirm each call.
- **`stateless_http=True, json_response=True`** — every call is a
  self-contained plain-JSON POST (no sessions, no streaming), which is what
  GE's connector expects and what lets Cloud Run scale 0→N freely.
- **DNS-rebinding Host check disabled** in the SDK's transport security —
  Cloud Run serves many `*.run.app` hostnames behind Google's frontend and
  the check would 421 them; IAM (`run.invoker`) is the real access control.
- **Business logic lives outside the tools**: `data.py` (Firestore →
  in-memory cache), `resolve.py` (alias + rapidfuzz typo resolution, Vertex
  embeddings for semantic search). Tools stay thin.
- **Packaged with a 10-line Dockerfile** (`python:3.12-slim` + deps +
  `python -m app.server` on port 8080) → built by Cloud Build → deployed to
  Cloud Run. Nothing in the image is MCP-specific — it's a normal web app.
- **Tested with a real MCP client** (the SDK's Streamable-HTTP client in
  `mcp_server/tests/client_test.py`) running the same
  initialize → tools/list → tools/call sequence GE performs — 17/17 golden
  checks before we ever touched the console.

---

## Phase 0 — Groundwork

**Step 1 — Private workspace.**
Created `~/Documents/exammitra/` with its own git repo. `data/` is
git-ignored so exam and faculty files never land in a public repo.

**Step 2 — Fresh docs, not memory.**
Pulled the *current* MCP Python SDK API, GE custom-MCP-server rules, and
Firestore named-database commands before writing any code.

**Step 3 — `CLAUDE.md`.**
Created the project memory file recording every decision, data fact, and
GE rule as we discovered them.

## Phase 1 — The database

**Step 4 — Firestore named DB `exammitra`.**
Created a *named* database (Native mode, asia-south1) so our data is fully
isolated from the project's live `(default)` production DB.

**Step 5 — Schema: 11 denormalized collections.**
`exams, exam_papers, sections, seating_groups, rooms, faculty, departments,
aliases, data_gaps, knowledge_chunks, meta` (+ `load_runs`). Design rule:
**one read answers one question** — no joins at query time.

**Step 6 — Access check.**
Confirmed the project has no Firebase client surface → the DB is reachable
by IAM only, denied to clients by construction.

## Phase 2 — Getting the data in

**Step 7 — Timetable PDF → CSV.**
Rendered the 3-page PDF to images (`pdftoppm`), hand-transcribed to a clean
**73-row CSV** encoding every exception: 1st-sem online slots, the two
ECE/EEE afternoon exams, the 14-Dec DAS split, 3 online tests.

**Step 8 — Parsers.**
Wrote the `ingest/` parsers: seating Excel (merged section cells
forward-filled, formula cells read with `data_only=True`, B1216 = Buffer),
faculty Excel (header at row 7, PG block, **mobile numbers dropped at
parse time** — no PII ever enters the DB), and the timetable CSV.

**Step 9 — Validation gates.**
Room `^[AB]\d{3,4}$`, section `^[35](CSE|AIML|ADS|DAS)\d{2}$`, counts > 0,
dates within 7–15 Dec, start < end. Bad rows go to a reject report —
never silently dropped.

**Step 10 — Idempotent load.**
Loaded with deterministic doc IDs (re-runs overwrite, never duplicate),
stale-document deletion, and per-document source lineage.
Result: **114 sections · 12 groups · 178 rooms · 73 papers · 503 faculty —
0 rejects**.

**Step 11 — Semantic layer.**
Built **404 plain-language knowledge chunks** (aliases baked in), embedded
with Vertex `text-embedding-005` (768-dim, hash-gated so unchanged text is
never re-embedded), and created the Firestore vector index (READY).

**Step 12 — Templates for the future.**
Generated **7 Excel templates** for datasets the exam cell hasn't published
yet (roll-no seating, invigilators, proctors, …).

## Phase 3 — The MCP server

**Step 13 — The server itself.**
Python 3.12 · MCP SDK 2.3.0 `MCPServer("ExamMitra")` · Starlette/uvicorn.
**14 tools**, every one marked `ToolAnnotations(read_only_hint=True)`;
Streamable HTTP at `/mcp` (`stateless_http=True, json_response=True`);
`/healthz` for probes.

**Step 14 — The data layer.**
Whole dataset cached in memory, refreshed only when `meta/status` changes
(checked ≤5 min). Typo tolerance via the `aliases` collection + rapidfuzz;
hybrid vector+keyword search for open questions; "today/tomorrow" resolved
in Asia/Kolkata; misses return `{found:false, reason, suggestions}` —
never an exception.

**Step 15 — Local verification.**
Drove the server with a real Streamable-HTTP MCP client:
**17/17 golden checks** (3CSE05 → A313/A319/A325; typo "3 cse 5";
1-AIML's 29 rooms B615–B1016 across floors 6–10; B1016 both sessions;
timetable goldens; prompt-injection-safe; no 10-digit numbers in any
output; readOnlyHint on all 14 tools).

## Phase 4 — Deploy to Google Cloud

*(after the cost gate: ≈ ₹20–140/month, approved)*

**Step 16 — Cloud plumbing.**
Enabled the APIs, created two least-privilege service accounts
(`exammitra-mcp@…` = datastore.viewer + aiplatform.user;
`exammitra-ingest@…` = datastore.user + bucket + aiplatform), created the
bucket `gs://ge-standard-trail-exammitra` (`raw/`, `reports/`).

**Step 17 — Cloud Run, private.**
Deployed `exammitra-mcp` with `--no-allow-unauthenticated`
(min 0 / max 3 / 512Mi), then granted `roles/run.invoker` to **only** GE's
service agent `service-318133471646@gcp-sa-discoveryengine…`.
Endpoint: `https://exammitra-mcp-gkbrnu6o5a-el.a.run.app/mcp`.

**Step 18 — Wire verification of the deployed server.**
initialize ✓ · tools/list = 14, all readOnlyHint ✓ · golden tools/call ✓ ·
anonymous POST → **403** ✓ · zero `allUsers` bindings ✓ · temporary test
access revoked.

**Step 19 — Auto-refresh pipeline.**
Cloud Run **Job** (ingest) + Cloud **Scheduler** every 5 min with a
**fingerprint skip**: GCS blob generations compared to
`meta/ingest_fingerprint`, so unchanged polls exit in seconds and a changed
upload goes live in ≤5 min. Proved end-to-end with a real upload.

## Phase 5 — Documentation

**Step 20 — The doc set.**
`MCP_SERVER_GUIDE.md` (reusable playbook + 7 gotchas),
`MCP_BUILD_REFERENCE.md` (all-tables reference), `GE_CONNECT_STEPS.md`
(console click-by-click), `AGENT_TOOL_MAP.md` (tools per agent +
instruction paragraphs), `HOW_TO_UPDATE_DATA.md` (exam-cell workflow),
`MCP_SERVER_DESCRIPTION.txt` (paste-into-GE description).

## Phase 6 — Independent QA

**Step 21 — Audit by a separate QA agent** (one that didn't write the code):
**0 CRITICAL / 0 MAJOR** — 20/20 random source rows match Firestore,
55/55 adversarial tool calls handled gracefully, 15/15 semantic-relevance,
security clean (private service, viewer-only SA, no PII, no secrets).
Full report: `QA_REPORT.md`.

**Step 22 — Fixes.**
Fixed its 2 minor findings (bad-date input → `found:false`; repo committed)
and re-verified against the live server.

## Phase 7 — Connecting the no-code agent (the final mile)

**Step 23 — Custom MCP data store in GE.**
Created the "Custom MCP Server" data store (URL above, auth =
*No authentication* — GE brings its own Google-signed token). GE discovered
all **14 dynamicTools**; enabled every action.

**Step 24 — Found the real blocker via the API.**
Three MCP data stores existed from earlier attempts, and the app had the
**wrong one** attached (`TimeTable_agent_mcp`, pointing at a different,
tool-less server) while our healthy `exammitra-mcp` floated unattached.

**Step 25 — Fixed via the API.**
PATCHed the engine's `dataStoreIds` to attach
`exammitra-mcp_1796282004422_mcp_data` to the TL-GE-Standard app.

**Step 26 — Learned GE's storage format.**
After enabling one tool in the editor and reading the agent back:
low-code agents bind MCP **per node** via `llmAgentNode.dataStoreSpecs`
(store-level, not per-tool).

**Step 27 — Final wiring via the API.**
PATCHed the ExamMitra agent: attached the data store to **all 4 nodes**
(root + Timetable + Seating + Faculty Directory subagents), in **both**
draft `nodes` and live `deployedNodes`, and appended a tool-steering
paragraph to each node's instruction saying which tools to use.

**Step 28 — Live end-to-end test passed.** 🎉
Students ask ExamMitra in GE chat and get answers from our database.

---

## The connection, in detail

The five links that make the whole thing work, exactly as we established them.

### A. How we connected GE to the MCP server (the data store)

In Gemini Enterprise, an external MCP server is represented as a **data
store** of type *Custom MCP Server*. We created it in the console:

1. GE → App (TL-GE-Standard-Aug-2026) → **Connected data stores → New data
   store → Custom MCP Server**.
2. URL = `https://exammitra-mcp-gkbrnu6o5a-el.a.run.app/mcp` — must be the
   **default `.run.app` URL** (a custom domain/load balancer drops GE's
   identity token → 401/403).
3. Authentication = **No authentication**. This is not "open": GE signs every
   request with its own **Google-signed ID token** (sent in
   `X-Serverless-Authorization`), and Cloud Run only admits callers holding
   `roles/run.invoker` — which we granted solely to GE's service agent
   `service-318133471646@gcp-sa-discoveryengine…`. Anyone else gets 403
   before our code even runs.
4. On creation GE called our server's `tools/list` and discovered all
   **14 dynamicTools**.

**The catch we hit:** three MCP data stores existed from earlier attempts,
and the *app* (engine) had the wrong one attached. A data store is only
usable by agents once it's in the engine's `dataStoreIds` list. We fixed it
with the Discovery Engine API — read the engine, append our store, PATCH
back:

```
PATCH https://discoveryengine.googleapis.com/v1alpha/projects/ge-standard-trail/
      locations/global/collections/default_collection/engines/
      tl-ge-standard-aug-2026_1786977983132?updateMask=dataStoreIds
body: { "dataStoreIds": [ …existing…, "exammitra-mcp_1796282004422_mcp_data" ] }
```

### B. How we enabled the tools

Tool enablement lives **on the data store, not on the agent**:
data store → **Actions** tab → **Reload custom actions** (GE re-reads
`tools/list` from the server) → all 14 tools appear OFF → select all →
**Enable actions**. Because every tool carries
`ToolAnnotations(read_only_hint=True)`, GE runs them without asking the
student to confirm each call. After any server-side tool change, the same
Reload + re-save is needed.

### C. How we integrated the MCP into the no-code orchestrator and agents

The ExamMitra low-code agent is a 4-node graph: the **root orchestrator**
(`root_agent`) plus three subagents (Timetable / Seating / Faculty
Directory). Reading the agent back from the API taught us GE's format:
each node is an `llmAgentNode`, and MCP is bound **per node, at data-store
level** via `dataStoreSpecs` — there is no per-tool selection inside the
agent (that's what the Actions enablement in §B is for).

So we PATCHed the agent (`agents/10846025169564278355`) and, on **all four
nodes**, added:

```json
"dataStoreSpecs": { "specs": [ { "dataStore":
  "projects/318133471646/locations/global/collections/default_collection/
   dataStores/exammitra-mcp_1796282004422_mcp_data" } ] }
```

…in **both** the draft graph (`nodes`) and the live one (`deployedNodes`),
so the editor and the running agent agree. Then we appended a
**tool-steering paragraph** to each node's instruction — e.g. the root is
told: *for any exam question call `my_exam` first; fall back to
`search_exammitra_knowledge` for free-form questions; if a tool returns
`found:false`, relay its reason and suggestions — never guess*. Each
subagent gets its own subset (per `AGENT_TOOL_MAP.md`): timetable tools,
seating/room tools, or faculty tools.

### D. How the data/file store is connected to the MCP server

Two layers, both keyless (IAM only):

1. **Firestore → MCP server (reads).** The Cloud Run service *runs as* the
   service account `exammitra-mcp@…`, and the code opens
   `firestore.Client(project, database="exammitra")`. That SA holds only
   `roles/datastore.viewer`, so the server is **read-only by construction**.
   On startup it loads the whole dataset into an in-memory cache and
   re-reads Firestore only when the `meta/status` document changes
   (checked at most every 5 minutes). The exact mechanism is in §D.1 below.
2. **Files → Firestore (writes).** Raw Excel/CSV files never touch the
   server. They go to the bucket `gs://ge-standard-trail-exammitra/raw/`;
   Cloud Scheduler runs the ingest **Job** every 5 minutes, which compares
   the bucket's blob generations against `meta/ingest_fingerprint` —
   unchanged → exit in seconds; changed → parse, validate, load Firestore,
   bump `meta/status`. That bump is what makes the server refresh its cache.
   So: **upload a file → live answers in ≤5 minutes.**

#### D.1 How exactly does the MCP server call Firestore? Is there an endpoint?

**There is no endpoint we built or configured.** The server talks to
Firestore through Google's official client library, and the "endpoint" is
Google's own managed Firestore API, baked into that library. From
`mcp_server/app/data.py`, the whole connection is one line:

```python
from google.cloud import firestore
db = firestore.Client(project="ge-standard-trail", database="exammitra")
```

Note what is **not** there — no URL, no connection string, no API key, no
password. Three things make it work:

1. **The endpoint is Google's, not ours.** The `google-cloud-firestore`
   library internally calls Firestore's managed API at
   `firestore.googleapis.com` (gRPC). We never see or configure it — we
   name the project and database, the library routes the calls.
2. **Authentication is implicit, via IAM.** The container runs *as* the
   service account `exammitra-mcp@…`; the library picks that identity up
   automatically (Application Default Credentials, served by Cloud Run's
   metadata server) and attaches it to every call. The SA holds only
   `roles/datastore.viewer`, so Firestore itself would reject a write —
   read-only by construction, with zero secrets in code or config.
3. **It barely calls Firestore at all.** The dataset is tiny (~1,200 docs):
   - **At startup**: stream the 8 hot collections whole into Python dicts
     (`db.collection(coll).stream()`).
   - **Per student question**: zero Firestore reads — answers come from the
     in-memory dicts.
   - **At most every 5 minutes**: read exactly *one* document,
     `meta/status`; only if its stamp changed, reload everything. (This is
     the hook the ingest pipeline uses: load new data → bump `meta/status`
     → server refreshes.)
   - **The one exception — semantic search**: `search_exammitra_knowledge`
     runs a live `find_nearest` vector query against `knowledge_chunks`,
     since vector search can't be served from a dict cache.

The full chain:

```
MCP tool function → in-memory cache (Python dicts)
                        ↑ loaded/refreshed by
                 firestore.Client(…) ──(gRPC + service-account identity)──►
                 firestore.googleapis.com ──► Firestore DB "exammitra"
```

Contrast with the *other* side of the server: GE → MCP **does** use an
endpoint we created (`…run.app/mcp`), because there we are the server.
MCP → Firestore uses no custom endpoint, because there we are just a
client of Google's managed database API.

### E. How the no-code agent actually gets an answer

What happens for one student question, end to end:

1. Student asks in GE chat → the **root orchestrator** either answers with a
   tool itself or routes to the matching subagent; the node picks a tool
   from its attached `exammitra-mcp` data store (guided by the steering
   paragraph in its instructions).
2. GE POSTs an MCP `tools/call` to `…run.app/mcp` with its Google-signed ID
   token → **Cloud Run's IAM gate** verifies the caller is GE's service
   agent; anyone else is rejected with 403 before our code runs.
3. The **MCP server** resolves typos ("3 cse 5" → 3CSE05) via the aliases
   collection + rapidfuzz, answers from the **in-memory cache** (originally
   loaded from Firestore), or runs hybrid vector+keyword search over the 404
   embedded chunks for open-ended questions. Unknowns return
   `{found:false, reason, suggestions}` — never an error, never a guess.
4. The tool returns **compact JSON** (with `last_updated`) → the agent
   phrases it in natural language back to the student.

The student never touches Firestore or Cloud Run directly — the only path
in is GE's authenticated call, and the only data path is
`bucket → ingest → Firestore → server cache → tool answer`.

---

## What exists now (inventory)

| Created artifact | Where |
|---|---|
| Firestore DB `exammitra` — 11 collections, ~1,100 docs, vector index | GCP `ge-standard-trail`, asia-south1 |
| MCP server — 14 read-only tools | Cloud Run `exammitra-mcp` (private) |
| Ingest pipeline + reject reports | `ingest/` + Cloud Run Job |
| Auto-refresh (≤5 min on upload) | Cloud Scheduler */5 + fingerprint skip |
| Data bucket | `gs://ge-standard-trail-exammitra` |
| 7 future-data Excel templates | `templates/` |
| Agent wiring — data store on all 4 nodes + instructions | GE agent `…/agents/10846025169564278355` |
| 9 docs + this file | `docs/` |

**Still pending (exam cell data):** roll-no seating · invigilators ·
proctors · online-slot allocation · online venue · ECE/EEE afternoon
seating. The tools already answer `available:false` with guidance; when the
data arrives: fill template → upload to `raw/` → live in ≤5 min.
