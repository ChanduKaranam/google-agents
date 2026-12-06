# ExamMitra — Complete Project Documentation (from scratch to live)

**Status: LIVE and verified end-to-end** — students ask the ExamMitra agent in
Gemini Enterprise and get answers from our database.
Built 2026-12-02 → 2026-12-03 · Project `ge-standard-trail` · Region `asia-south1`.

---

## 1. What this system is

The **ExamMitra no-code agent** (built in the Gemini Enterprise UI) is the exam
help desk for Sapthagiri NPS University SoET — IA2 exams, 7–15 Dec 2026,
semesters 1/3/5. On its own, a no-code agent can only talk. We built the
**backend that makes it accurate**:

```
Student ──► ExamMitra agent (GE, no-code; root + 3 subagents)
                 │  calls tools via the "exammitra-mcp" Custom MCP data store
                 ▼
          MCP server (Cloud Run, private, 14 read-only tools at /mcp)
                 │  reads via IAM (viewer-only identity)
                 ▼
          Firestore DB "exammitra"  ◄── ingest pipeline ◄── Excel/PDF files
                                           ▲ auto-reload ≤5 min (bucket upload)
```

## 2. Everything we used

| Layer | Technology | Purpose |
|---|---|---|
| Agent | Gemini Enterprise **low-code agent** (ExamMitra: `root_agent` + timetable/seating/faculty subagents, model gemini-3.8-flash) | The conversational front end (pre-existing, user-built) |
| Agent↔server protocol | **MCP** via GE "Custom MCP Server" data store (`custom_mcp` connector) | Lets the agent call our tools |
| Server | Python 3.12 · **MCP Python SDK 2.3.0** (`MCPServer`) · Starlette · uvicorn | The 14 tools, Streamable HTTP at `/mcp`, stateless JSON |
| Server logic | rapidfuzz (typo tolerance) · in-memory cache · Vertex `text-embedding-005` + Firestore `find_nearest` (semantic search) | Fast, forgiving, grounded answers |
| Hosting | **Cloud Run** `exammitra-mcp` — private, min 0/max 3, 512Mi · Cloud Build · Artifact Registry | Serves the MCP endpoint; IAM is the gate |
| Database | **Cloud Firestore**, named DB `exammitra` (Native, asia-south1) + 768-dim vector index | The knowledge base (~1,100 docs, 11 collections) |
| Ingest | Python/uv `ingest/` · openpyxl (`data_only=True`) · pdftoppm | Excel/PDF → validated, idempotent loads |
| Refresh | GCS bucket `ge-standard-trail-exammitra` (raw/, reports/) · Cloud Run **Job** · Cloud **Scheduler** */5 min with GCS-generation fingerprint skip | Upload a file → live ≤5 min, ~zero idle cost |
| Identities | `exammitra-mcp@…` (datastore.viewer + aiplatform.user) · `exammitra-ingest@…` (datastore.user + bucket + aiplatform) · GE service agent (`run.invoker` only) | Least-privilege, no keys/passwords anywhere |

## 3. Step-by-step: what we did, in order

### Phase 0 — Groundwork
1. Created the private workspace `~/Documents/exammitra/` (own git; `data/` ignored — exam/faculty files never in a public repo).
2. Verified **current** docs live (MCP SDK API, GE custom-MCP rules, Firestore named-DB commands) before writing code.
3. Wrote `CLAUDE.md` recording decisions, data facts and GE rules.

### Phase 1 — Database
4. Created Firestore **named DB `exammitra`** (Native, asia-south1) — isolated from the live `(default)` production DB.
5. Designed denormalized collections (one read answers one question): `exams, exam_papers, sections, seating_groups, rooms, faculty, departments, aliases, data_gaps, knowledge_chunks, meta, load_runs`.
6. Confirmed the project has **no Firebase client surface** → client access denied by construction; IAM-only.

### Phase 2 — Data in
7. Rendered the 3-page timetable **PDF → images (pdftoppm) → hand-transcribed CSV** (73 rows, every exception encoded: 1st-sem online slots, the two ECE/EEE afternoon exams, the 14-Dec DAS split, 3 online tests).
8. Wrote parsers: seating Excel (merged section cells forward-filled; formula cells via `data_only=True`; B1216=Buffer), faculty Excel (header@7, PG block; **mobile numbers dropped at parse**), timetable CSV.
9. Validation: room `^[AB]\d{3,4}$`, section `^[35](CSE|AIML|ADS|DAS)\d{2}$`, counts>0, dates 7–15 Dec, start<end; rejects → report, never dropped.
10. Loaded with deterministic IDs (idempotent) + stale-delete + per-doc source lineage. Result: **114 sections / 12 groups / 178 rooms / 73 papers / 503 faculty — 0 rejects**.
11. Built **404 plain-language chunks** (aliases baked in), embedded with Vertex (768-dim, hash-gated re-embeds), created the vector index (READY).
12. Generated **7 Excel templates** for future datasets (roll-no seating, invigilators, proctors, …).

### Phase 3 — MCP server
13. Wrote the server: `MCPServer("ExamMitra")`, 14 tools all `ToolAnnotations(read_only_hint=True)`, `/healthz`, Streamable HTTP at `/mcp` (`stateless_http=True, json_response=True`).
14. Data layer: whole dataset cached in memory; refresh only when `meta/status` changes (checked ≤5 min). Fuzzy resolve via aliases+rapidfuzz; hybrid vector+keyword search; "today/tomorrow" in Asia/Kolkata; misses return `{found:false, reason, suggestions}` — never an error.
15. Local verification with a real Streamable-HTTP MCP client: **17/17 golden checks** (3CSE05→A313/A319/A325; typo "3 cse 5"; 1-AIML 29 rooms B615–B1016 floors 6–10; B1016 both sessions; both timetable goldens; injection-safe; no 10-digit numbers; readOnlyHint on all).

### Phase 4 — Deploy (after the cost gate: ≈ ₹20–140/month approved)
16. Enabled APIs; created the two least-privilege service accounts; created the bucket.
17. Deployed to **Cloud Run, private** (`--no-allow-unauthenticated`); granted `roles/run.invoker` to GE's service agent `service-318133471646@gcp-sa-discoveryengine…`.
18. Wire-verified the DEPLOYED server: initialize ✓, tools/list (14, all readOnlyHint) ✓, golden tools/call ✓; anonymous POST → 403 ✓; zero `allUsers` ✓; temp test access revoked.
19. Deployed the ingest **Job** + **Scheduler** (*/5 min) with the **fingerprint skip** (GCS blob generations vs `meta/ingest_fingerprint`) — unchanged polls exit in seconds; changed uploads go live ≤5 min. Proved end-to-end (upload → job → report → `embedded: 0` on unchanged content).

### Phase 5 — Docs
20. Wrote the doc set (see §6).

### Phase 6 — Independent QA
21. A separate QA agent (didn't write the code) audited everything: **0 CRITICAL / 0 MAJOR** — 20/20 random source rows match Firestore; 55/55 adversarial tool calls graceful; **15/15** semantic-relevance; security clean (private, viewer-only SA, no PII, no secrets).
22. Fixed its 2 minors (bad-date → `found:false`; repo committed) and re-verified live.

### Phase 7 — Connecting the no-code agent (the final mile)
23. User created the **Custom MCP Server data store** in GE (No authentication, our URL) — GE discovered all **14 dynamicTools** ✓ — and enabled all actions.
24. **Issue found via API:** three MCP data stores existed from multiple attempts, and the app had the *wrong one* attached (`TimeTable_agent_mcp`, pointing to a different server). Our healthy `exammitra-mcp` store wasn't linked.
25. **Fix via API:** PATCHed the engine's `dataStoreIds` to attach `exammitra-mcp_1796282004422_mcp_data` to the TL-GE-Standard app.
26. User enabled one tool on the root agent in the editor → we read back GE's storage format: low-code agents bind MCP per-node via **`llmAgentNode.dataStoreSpecs`** (store-level, not per-tool).
27. **Final wiring via API:** PATCHed the agent — attached the data store to **all 4 nodes** (root + 3 subagents), in **both draft `nodes` and live `deployedNodes`**, and appended per-agent tool-steering paragraphs to each instruction (which tools each subagent should use).
28. **Live test passed** — the agent answers from the database.

## 4. How it works at runtime (per question)

1. Student asks in GE chat → the low-code agent (or routed subagent) picks a tool from its attached `exammitra-mcp` data store.
2. GE POSTs `/mcp` on Cloud Run with its Google-signed ID token → Cloud Run admits only GE's service agent (`run.invoker`); everyone else gets 403 before our code runs.
3. The MCP server resolves typos (aliases/rapidfuzz), answers from the in-memory cache (refreshed from Firestore when `meta/status` changes), or runs vector search for open questions.
4. Compact JSON (with `last_updated`) returns → the agent phrases the answer.

## 5. Operations runbook

| Task | How |
|---|---|
| Update data | Fill template → upload to `gs://ge-standard-trail-exammitra/raw/` (keep filenames) → live ≤5 min → check `reports/` |
| Force immediate reload | `gcloud run jobs execute exammitra-ingest --project ge-standard-trail --region asia-south1 --args=--force` |
| See the data | Console → Firestore → database **exammitra** |
| Server logs | `gcloud run services logs read exammitra-mcp --region asia-south1 --project ge-standard-trail` |
| After changing server tools | Redeploy → data store **Actions → Reload custom actions** in GE |
| Add future datasets | Fill the matching template; loader + `available:false` tools are already in place |

## 6. Document index

| Doc | Contents |
|---|---|
| `PROJECT_DOCUMENTATION.md` | **This file** — the end-to-end story |
| `STEP_BY_STEP.md` | Plain walkthrough: what was created at each of the 28 steps |
| `MCP_SERVER_GUIDE.md` | How to create/build/deploy an MCP server (reusable playbook + 7 gotchas) |
| `MCP_BUILD_REFERENCE.md` | All-tables reference: stack, files, tools, build log, problems fixed |
| `MCP_QA_AND_STATUS.md` | Q&A, done/remaining, connection-establishment tables |
| `GE_CONNECT_STEPS.md` | Console click-by-click + troubleshooting |
| `AGENT_TOOL_MAP.md` | Which tools per agent + instruction paragraphs (now applied) |
| `HOW_TO_UPDATE_DATA.md` | The exam cell's update workflow |
| `QA_REPORT.md` | The independent audit, in full |
| `../CLAUDE.md` | Decisions, data facts, GE rules, deployment state |

## 7. Key facts card

| Item | Value |
|---|---|
| Agent | ExamMitra (low-code) `…/agents/10846025169564278355`, TL-GE-Standard app |
| MCP endpoint | `https://exammitra-mcp-gkbrnu6o5a-el.a.run.app/mcp` |
| Data store | `exammitra-mcp_1796282004422` (custom_mcp, 14 tools) — attached to the app + all 4 agent nodes |
| Database | Firestore `exammitra`, asia-south1, ~1,100 docs, vector index READY |
| Bucket | `gs://ge-standard-trail-exammitra` |
| Cost | ≈ ₹20–140/month |
| Open data gaps (exam cell) | roll-no seating · invigilators · proctors · online-slot allocation · online venue · ECE/EEE afternoon seating · CSE-P/E/Non-IBM meanings · daily seating validity |
