# ExamMitra — Q&A, Status, and the Agent↔MCP↔Firestore Connection

## Part 1 — Questions & Answers

### Q1. What is MCP's role here?
MCP (Model Context Protocol) is the standard language between an AI agent and
external code. It gives the no-code GE agent **tools** — real functions it can
call. When a student asks "where does 3CSE05 sit?", the agent doesn't guess from
training data; it calls our tool, which answers from the database. MCP turns the
chatbot into a system that answers accurately from **our** data.

### Q2. How did we create and deploy the MCP server?
**Create:** a Python app on the official MCP SDK — 14 functions declared as
read-only tools, wrapped in a web app serving the protocol at `/mcp`; tested
locally with a real MCP client (17/17 checks).
**Deploy:** Dockerfile → `gcloud run deploy --source .` → Cloud Build builds the
image → Artifact Registry stores it → **Cloud Run** runs it as a **private**
service; one IAM grant (`run.invoker`) lets only Gemini Enterprise call it.

### Q3. Which technologies build the MCP server?
Python 3.12 · **MCP Python SDK** (`mcp` 2.3.0) · Starlette/uvicorn (web layer) ·
google-cloud-firestore (DB reads + vector search) · Vertex AI
`text-embedding-005` (query embeddings) · rapidfuzz (typo tolerance) ·
Docker + Cloud Build + Artifact Registry + Cloud Run (build & hosting).

### Q4. How does the MCP server connect to Firestore?
Via the Firestore client library with a **service-account identity** — no
passwords/connection strings. The service runs as `exammitra-mcp@…` which holds
`datastore.viewer` (read-only, cannot write). Code:
`firestore.Client(project="ge-standard-trail", database="exammitra")` — IAM
authenticates automatically. The server loads the whole dataset (~1,100 docs)
into memory at startup and re-reads Firestore only when `meta/status` shows the
data changed (checked ≤ every 5 min) → instant answers, ~zero read cost.

### Q5. What role does Cloud Run play?
The **host and the security gate**: provides the `*.run.app` HTTPS URL GE
requires; rejects every caller without `run.invoker` **before our code runs**;
scales 0→3 instances (idle = ₹0); runs the container under the read-only
service account.

### Q6. What are "MCP Python SDK" and "MCP CLI"? Why a version number?
The SDK is a normal **Python library** (PyPI package `mcp`; we pinned v2.3.0 in
the lockfile — libraries are versioned software). It implements the whole
protocol: we write plain functions with `@mcp.tool(...)`; it handles tools/list,
JSON-RPC, the Streamable-HTTP transport and the initialize handshake. The
`[cli]` extra adds a **dev-only** command-line tool for local testing — it never
ships to production (the container runs `python -m app.server`).

### Q7. Is the official SDK the best way, or are there alternatives?
All options speak the same wire protocol — GE can't tell them apart. The menu:
official SDKs (Python/TS/Java/Go/…) for real logic; **FastMCP 2.x** for extra
middleware/composition; **OpenAPI→MCP generators / API gateways** when a REST
API already exists; **Google's MCP Toolbox for Databases** (YAML-declared query
tools, no code) for plain database queries; prebuilt servers for common
products. We chose the official Python SDK because our tools carry real domain
logic (typo-tolerant aliasing, in-memory cache, IST date handling, vector
search, graceful `found:false` misses) that config-driven generators can't
express — and the reference SDK guarantees GE's strict requirements
(Streamable HTTP, `readOnlyHint`).
**Rule of thumb:** existing API → generate; plain DB queries → Toolbox;
real logic → SDK.

---

## Part 2 — What's DONE vs what's REMAINING

| # | Item | Status | Detail |
|---|---|---|---|
| 1 | Firestore DB `exammitra` (Native, asia-south1) | ✅ DONE | 11 collections, ~1,100 docs, vector index READY |
| 2 | Data loaded & validated | ✅ DONE | 114 sections · 12 groups · 178 rooms · 73 papers · 503 faculty · 404 embedded chunks · 0 rejects |
| 3 | Timetable PDF → clean CSV | ✅ DONE | 73 rows incl. every exception |
| 4 | Ingest pipeline (idempotent, reject reports, no phone numbers) | ✅ DONE | `ingest/` |
| 5 | Excel templates for future data | ✅ DONE | 7 templates in `templates/` |
| 6 | MCP server — 14 read-only tools | ✅ DONE | local suite 17/17 |
| 7 | Deployed on Cloud Run (private) + GE invoker grant | ✅ DONE | `https://exammitra-mcp-gkbrnu6o5a-el.a.run.app/mcp` |
| 8 | Security verification | ✅ DONE | anon 403 · no allUsers · read-only SA · no PII |
| 9 | Auto data-refresh (Scheduler 5-min + fingerprint skip) | ✅ DONE | changed upload live ≤5 min |
| 10 | Independent QA + fixes | ✅ DONE | 0 critical / 0 major; 15/15 relevance; minors fixed |
| 11 | Documentation (6 docs) + git | ✅ DONE | `docs/` |
| 12 | **Connect MCP data store in GE console** | ⬜ **REMAINING (user)** | ~5 min; steps in `GE_CONNECT_STEPS.md` |
| 13 | **Attach tools to the ExamMitra agent(s)** + instruction paragraphs | ⬜ **REMAINING (user)** | per `AGENT_TOOL_MAP.md` |
| 14 | End-to-end test from the GE chat as a student | ⬜ REMAINING | after #12–13 |
| 15 | Future data (roll-no seating, invigilators, proctors…) | ⬜ WHEN EXAM CELL PROVIDES | fill template → upload to `raw/` → live ≤5 min |

---

## Part 3 — Connection establishment: No-code Agent ↔ MCP Server ↔ Firestore

### The three links and how each is established

| Link | How the connection is established | Credential used | Status |
|---|---|---|---|
| **No-code Agent → MCP server** | In GE console: add a **Custom MCP Server data store** with URL `https://exammitra-mcp-gkbrnu6o5a-el.a.run.app/mcp`, auth = "No authentication" (GE brings its own token); Reload custom actions; attach the data store to the agent | GE's **Google-signed ID token** sent in `X-Serverless-Authorization`; Cloud Run accepts it because GE's service agent (`service-318133471646@gcp-sa-discoveryengine…`) holds `roles/run.invoker` | Server side ✅ done · console clicks ⬜ user |
| **MCP server → Firestore** | Code: `firestore.Client(project, database="exammitra")`; the Cloud Run service runs AS the service account `exammitra-mcp@…` | IAM: `roles/datastore.viewer` (read-only by construction) | ✅ done & verified |
| **Data updates → Firestore** | Upload file to `gs://…-exammitra/raw/` → Scheduler (every 5 min) runs the ingest job → loads only if the bucket fingerprint changed | IAM: ingest SA with `datastore.user` + bucket access | ✅ done & verified |

### Runtime flow (what happens per question)

```
Student question in GE chat
        │
        ▼
[1] No-code ExamMitra agent — picks a tool from the attached MCP data store
        │   HTTPS POST /mcp + GE's signed ID token
        ▼
[2] Cloud Run gate — token valid & caller has run.invoker?  no → 403 (code never runs)
        │   yes
        ▼
[3] MCP server — resolves typos via aliases/fuzzy → answers from in-memory cache
        │   (cache refreshed from Firestore via IAM when meta/status changes)
        ▼
[4] Firestore `exammitra` — sections / rooms / exam_papers / faculty / chunks
        │
        ▼
[5] Compact JSON back up the chain → agent phrases the answer to the student
```

**Key property:** every link is authenticated by Google IAM identities — there
are no API keys, passwords, or public endpoints anywhere in the chain.
