# ExamMitra — Firestore + read-only MCP server (Gemini Enterprise)

Exam help desk backend for Sapthagiri NPS University SoET. IA2 exams **7–15 Dec 2026**,
semesters 1/3/5. Timezone **Asia/Kolkata**. The GE agent itself is NO-CODE and managed by
the user — this repo builds ONLY: Firestore DB, ingest pipeline, MCP server, deploy
scripts, GE-attach docs. **Never create/modify/call any GE agent, app, or data store.**

## Fixed decisions (do not re-litigate)
- GCP project: **ge-standard-trail** (number **318133471646**). Region **asia-south1**.
- GE service agent for run.invoker: `service-318133471646@gcp-sa-discoveryengine.iam.gserviceaccount.com`.
- Firestore: **named DB `exammitra`**, Native, asia-south1 — because `(default)` is live
  production (Assignment-agent + Scratch-Win, us-central1) and must stay untouched.
  Named DBs have NO free tier → cost itemized at the P4 gate (~₹10–50/mo).
  **CREATED 2026-12-02** (uid a974f5ca…). Vector index on knowledge_chunks.embedding
  (768-dim flat) is READY. Data loaded: 114 sections / 12 groups / 178 rooms /
  73 papers / 503 faculty / 404 embedded chunks / 204 aliases / 8 gaps, 0 rejects.
- **Client-access posture:** ge-standard-trail has NO Firebase provisioning (Firebase
  Management API never enabled) → there is no web/mobile-SDK surface to this DB at all;
  access is exclusively via IAM. This satisfies "deny ALL client access" by construction.
  Do NOT add Firebase to the project. (firebaserules API cannot mint rulesets on a
  non-Firebase project — expected, not a bug.) Verify in QA: unauthenticated Firestore
  REST calls fail.
- Budget: minimal. **WAIT gates**: (1) user reviews `data/clean/exam_timetable_IA2.csv`
  before load; (2) INR cost table + OK before paid resources/deploy.
- This dir is private (own git, no remote). `data/` is gitignored — the public
  google-agents repo must never see exam/faculty data.
- **NEVER load, store, log, or return faculty mobile numbers.** Assert no 10-digit
  numbers in any Firestore doc, chunk, or tool output.

## GE custom-MCP rules (verified against docs 2026-12-02)
- Streamable HTTP ONLY (no SSE); endpoint at `/mcp`; stateless; IPv4; compact JSON.
- Cloud Run default `*.run.app` URL only — custom domain/LB loses the Google-signed ID
  token (`X-Serverless-Authorization`) → 401/403.
- Service private (`--no-allow-unauthenticated`); grant `roles/run.invoker` to the GE
  service agent; in GE choose **No authentication**.
- Every tool: `ToolAnnotations(read_only_hint=True)` or GE prompts the student for
  confirmation on every call. <20 tools (GE cap 100 actions). Short descriptions.
- Person connecting in GE needs `roles/discoveryengine.editor`; org policy "Disable
  custom mcp server connector for gemini enterprise" may need an override; after tool
  changes: data store → **Actions → Reload custom actions**.

## Current MCP python-sdk API (verified 2026-12-02 at py.sdk.modelcontextprotocol.io)
- Package `mcp` (`uv add "mcp[cli]"`). Server class is **`MCPServer`** (`from mcp.server import MCPServer`) — FastMCP's successor name.
- Run: `mcp.run(transport="streamable-http", host="0.0.0.0", port=$PORT, streamable_http_path="/mcp", stateless_http=True, json_response=True)`.
- Annotations: `from mcp.types import ToolAnnotations`; `@mcp.tool(title=..., annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))`.
- For /healthz: see docs "Add to an existing app" (asgi) page — mount the ASGI app in
  Starlette alongside a plain route (fetch that page before coding P3).

## Data facts (source files in data/raw/)
- `Seating Plan-IA2.xlsx`
  - "Afternoon Session" 2:00–3:30 PM (3rd+5th sem CSE/AIML/ADS/DAS). Cols: Sl No, Block,
    Room No, Capacity(=5th count), 5TH SEM (MERGED 2–3 rows), Capacity(=3rd count),
    3RD SEM (**EXCEL FORMULAS → openpyxl data_only=True**), Total Accomodated.
    114 sections: 3CSE01–30, 3DAS01–04, 3ADS01–04, 3AIML01–13, 5CSE01–42, 5DAS01–06,
    5ADS01–03, 5AIML01–12. Room **B1216 = "Buffer"**.
    Golden: 3CSE05 → A313(20), A319(20), A325(20).
  - "Morning Session" 10:00–11:30 AM. Cols: Sl No, Room, counts per group: CSE-P, CSE-E,
    CSE-Non IBM, DS, ADS, AIML, ECE, EEE (1st sem), 3rd/5th Sem ECE, 3rd/5th Sem EEE.
    No sections/rolls. B1212, B1215, B1216 empty. Golden: 1st sem AIML = 29 rooms,
    B615–B1016.
- Faculty xlsx (`UPDATED_SoET_Faculty_List_30_11_2026.xlsx`) — **user supplies before P2**.
  Title rows on top; cols Sl No, Name, Designation, Department, Mobile No (DROP).
  ~497 rows + "PG" block near row 506 with 6 more (~503 total).
- Timetable PDF: 3 pages of merged tables → render with `pdftoppm`, transcribe by hand
  into `data/clean/exam_timetable_IA2.csv` (semester, branch_group, date, day,
  start_time, end_time, mode, slot_info, course_codes, course_name, note; ~74 rows).
  Rules: 1st sem offline 10:00–11:30; 1st sem online slots 10:45/11:30/12:15/1:00 (45m);
  3rd/5th CSE-group 2:00–3:30; ECE/EEE 10:00–11:30 EXCEPT 3rd-sem Life Skills 15 Dec and
  5th-sem Digital Marketing 12 Dec (2:00–3:30); 14 Dec 3rd sem: DAS=Fundamentals of Data
  Science, others=Principles of AI; online tests: 3rd Cyber Law 15 Dec 10:00–10:45,
  5th Critical&Creative Thinking 10 Dec + Professional Ethics 15 Dec (4 slots each).
- Rooms: A…=A-Block, B…=B-Block; floor = digits before last two (A1203→12, B106→1);
  store `floor_inferred: true`.
- Branch aliases: CSE-DS=DS=DAS; AIDS=AI&DS=ADS; AI&ML=AIML. Also seed "3cse5",
  "3 cse 05", "cseds"-style variants in `aliases`.
- data_gaps to seed: no roll-number seating; no invigilators; no proctors/flying squad;
  no online-test slot allocation; no online-test venue; no seating for ECE/EEE afternoon
  exams (15 Dec Life Skills 3rd, 12 Dec Digital Marketing 5th); CSE-P/E/Non-IBM meanings
  unknown; unknown if same seating applies every day.

## Layout
`ingest/` uv loader (deterministic IDs, idempotent, stale-delete, reject report) ·
`mcp_server/` MCPServer app (cache 6 hot collections, refresh on meta/status ≤5min,
rapidfuzz+aliases, find_nearest hybrid search, 14 tools) · `templates/` future-data
Excel templates · `infra/` re-runnable deploy scripts · `docs/` GE_CONNECT_STEPS,
MCP_SERVER_DESCRIPTION, AGENT_TOOL_MAP, HOW_TO_UPDATE_DATA, QA_REPORT.

## Deployment state (2026-12-02)
- **AGENT CONNECTED & LIVE (2026-12-03):** the ExamMitra low-code agent
  (agents/10846025169564278355, TL-GE-Standard app) is wired to the MCP server.
  How: GE data store `exammitra-mcp_1796282004422` (custom_mcp, 14 dynamicTools)
  → attached to the engine via PATCH dataStoreIds (the console had attached a
  WRONG store from an earlier attempt) → attached to all 4 agent nodes via
  `llmAgentNode.dataStoreSpecs` in BOTH nodes and deployedNodes, with per-agent
  tool-steering paragraphs appended to instructions. Note: low-code agents bind
  MCP at DATA-STORE level per node (no per-tool selection in the agent; tool
  enablement lives on the data store's Actions). End-to-end test passed.
- MCP server LIVE (private): `https://exammitra-mcp-gkbrnu6o5a-el.a.run.app/mcp`
  (Cloud Run `exammitra-mcp`, asia-south1, SA exammitra-mcp = datastore.viewer +
  aiplatform.user; run.invoker granted to the GE service agent). Wire-verified:
  initialize + tools/list (14 tools, all readOnlyHint) + golden calls.
  NOTE: the MCP SDK's DNS-rebinding Host check must stay DISABLED
  (TransportSecuritySettings in server.py) — Cloud Run hosts 421 otherwise; IAM is
  the access control. /healthz GETs return a Google-frontend 404 on this private
  service — harmless; GE only POSTs /mcp.
- Ingest: Cloud Run Job `exammitra-ingest` + Cloud Scheduler `exammitra-reload-poll`
  (*/5 min, Asia/Kolkata) — the job fingerprints raw/ blob generations in
  meta/ingest_fingerprint and SKIPS when unchanged, so polling is ~free; a changed
  upload loads within ≤5 min. (Eventarc→job destinations are unsupported in this
  project's API — don't retry that path.) Force: execute the job with --args=--force.
- Bucket: gs://ge-standard-trail-exammitra (raw/ + reports/). Source files uploaded.
- QA (independent): 0 CRITICAL / 0 MAJOR; 15/15 semantic relevance; both MINORs fixed
  (bad-date found:false; repo committed 37b3092). docs/QA_REPORT.md.

## Exit checks
P2: 114 sections / 12 morning groups / 178 rooms / ~74 papers / ~503 faculty + 5 chunks.
P3: emulator tests green (3CSE05→A313/A319/A325; 1AIML 29 rooms B615–B1016 floors 6–10;
B1016 morning 1AIML(7)+5ECE(23), afternoon 5AIML07; 9-Dec 5ECE Microwave 10:00–11:30;
11-Dec 3CSE DBMS 2:00–3:30; typos; injection; MCP-SA write fails; no 10-digit numbers;
Streamable-HTTP initialize/tools-list/call) + tool list + 10 real calls.
P4: unauth 401/403; temp-token works then revoked; no allUsers; rules deny clients.
P6: independent QA subagent → docs/QA_REPORT.md; fix CRITICALs.
