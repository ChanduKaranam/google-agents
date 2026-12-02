# ExamMitra — Independent QA Report

- **Date:** 2026-12-02 (IST) · **QA:** independent adversarial subagent (did not write the system)
- **Scope:** Firestore named DB `exammitra` (project `ge-standard-trail`, asia-south1) + read-only MCP server
  (Cloud Run `exammitra-mcp`, private, `https://exammitra-mcp-gkbrnu6o5a-el.a.run.app/mcp`)
- **Method:** source files re-parsed with *independent* code (not the ingest parser); MCP server exercised
  locally on port 8899 via a Streamable-HTTP MCP client; live Cloud Run / IAM probed with curl + gcloud.
- Full scripts/transcripts: session scratchpad (`qa_check1.py`, `qa_tools.py`, `qa_phone_scan.py`).

---

## 1. Source-vs-Firestore spot check — **PASS** (53/53 sub-checks)

Seed 20261202. Independent openpyxl (`data_only=True`) parse of `data/raw/Seating Plan-IA2.xlsx`
reproduced **178 afternoon rows / 114 distinct sections** and **173 morning rooms**; Firestore holds
**114 sections / 178 rooms / 12 seating_groups / 73 exam_papers / 503 faculty** — all counts match.

**10 random afternoon rows** (xlsx rows 4, 35, 44, 62, 79, 81, 123, 131, 141, 158): every
(section, room, count) pair matched both `sections/{code}.rooms` and `rooms/{room}.occupants`, e.g.
row 131 `B512`: 5DAS02 ×20 + 3AIML06 ×20 ✓; row 4 `A209`: 5CSE01 ×17 + 3CSE01 ×21 ✓. For each sampled
5th-sem section the **full room list and total** also matched, e.g. 5CSE27 = A1011(20)+A1013(20)+A1018(19),
total 59 ✓; 5CSE15 = A626(20)+A701(20)+A703(16), total 56 ✓.

**5 random morning rows** (rows 11, 40, 87, 144, 169): room occupants matched exactly
(e.g. B1203 → "3rd Sem EEE" ×31; A1111 → "1st Sem CSE - Non IBM" ×28) and each group's
`seating_groups` doc contains the room with the same count ✓.

**5 random timetable rows** (DBMS 11-Dec, Communicative English 12-Dec, Real Time Operating system
15-Dec 5ECE, IPR 11-Dec, Big Data 8-Dec): all of day/start/end/mode/slot_info/note/course_codes
matched the CSV byte-for-byte ✓.

Goldens re-confirmed: 3CSE05 → A313/A319/A325 ×20 each ✓; B1216 `is_buffer=true`, no afternoon
occupants ✓.

| Check | Severity |
|---|---|
| 20-row random sample (sections, rooms, papers) all match source | **PASS** |
| Collection counts match source & CLAUDE.md claims (114/12/178/73/503) | **PASS** |

## 2. MCP tool matrix + edge cases — **PASS** (all 14 tools; 0 raised errors in 55 calls)

Server started locally (`PORT=8899`, live Firestore). `initialize` → server name `ExamMitra`;
**exactly 14 tools**, every one with `readOnlyHint=true` (GE no-confirmation requirement met).

Happy path verified per tool: 5ECE 9-Dec → "Microwave and Antenna Propagation" 10:00–11:30 ✓;
3CSE05 rooms ✓; 1 AIML 29 rooms "B-Block, B615–B1016, floors 6–10" ✓; B1016 → 3 occupants
(Morning 1st Sem AIML 7 + 5th Sem ECE 23; Afternoon 5AIML07 30) ✓; `list_sections(5,CSE)`=42 ✓;
`my_exam(3,CSE,3CSE05,2026-12-11)` → DBMS + seating ✓; `data_status` → 10 datasets + 8 gaps ✓;
the three "not yet published" tools return `found:false, available:false` with guidance ✓.

**Edge cases — the no-raise rule held in every case** (JSON `found:false` or graceful result):
empty section "", nonsense "9ZZZ99", SQL-injection string, empty/nonsense branch, `semester=7`/`9`,
empty/garbage/out-of-window dates ("2026-11-01" → `found:false`), "today"/"tomorrow" (resolve to
2026-12-02/03, correctly `found:false` pre-window), Sunday 2026-12-13 → `found:false`, empty room,
"Z9999", empty roll_no, empty search query, `top_k=100` (clamped ≤10), `top_k=0`. Fuzzy/alias paths
work: "3 cse 5"→3CSE05, "Cse-Ds"→DAS, "b 1016"→B1016, lowercase "ece" group ✓. `my_exam` flags:
bad section → flag but still answers; 5 ECE 12-Dec → "No seating data" flag; 3 CSE 15-Dec →
"ONLINE test" flag for Cyber Law ✓.

| Check | Severity |
|---|---|
| All 14 tools callable, readOnlyHint, correct outputs | **PASS** |
| Tools never raise — always found:false JSON (20+ adversarial inputs) | **PASS** |
| `get_exam_timetable(semester=5, branch="ece", date="not-a-date")` silently **ignores** the unparseable date and returns the full branch timetable (`found:true`, 9 papers) instead of rejecting it. `get_exams_on_date` handles the same input correctly (`found:false`, "Could not parse date"). Inconsistent; an agent could present a full timetable as if it were the requested day's. | **MINOR** |

## 3. Semantic search relevance — **PASS 15/15** (threshold 13/15)

All 15 student-style questions returned the expected item **in the top 3**, via the vector path
(`source:"vector"`), e.g.: DBMS+3cse05 → 3CSE05 seating chunk at #2 (A313…) with the DBMS paper at #1;
"microwave" → the 9-Dec paper at #1; "HOD of CSE" → CSE faculty chunk (contains "Dr. B K Raghavendra,
Professor & Director") at #1; "cyber law" → 15-Dec 10:00–10:45 at #1; "roll number" → roll_number_seating
gap at #1; "B1016" → Room B1016 chunk at #1; "what data is missing" → proctors gap at #3;
"professional ethics slots" → 15-Dec paper with all 4 slots at #1; "3rd sem EEE 8 Dec" → Semester-3
timetable chunk at #2 (contains Electric Circuit Analysis 2026-12-08); "rooms for 5CSE42" → 5CSE42
chunk at #1; "life skills ECE 3rd sem" → ECE+EEE Life Skill paper at #1 incl. the no-seating note.

| Check | Severity |
|---|---|
| ≥13/15 expected items in top 3 → actual **15/15** | **PASS** |

## 4. Security — **PASS** (no findings above MINOR)

- **(a) Unauthenticated access:** `curl -X POST …/mcp -d '{}'` → **403** ✓ (GET `/healthz` unauth → 404,
  also a denial — nothing is served without IAM). Unauthenticated Firestore REST read of
  `projects/ge-standard-trail/databases/exammitra/documents/meta/status` → **403** ✓.
- **(b) Service IAM policy:** contains **no `allUsers`/`allAuthenticatedUsers`**. Only binding:
  `roles/run.invoker` → `service-318133471646@gcp-sa-discoveryengine.iam.gserviceaccount.com` (GE service
  agent, required) + `user:tilak@tilicho.in` (owner/developer — acceptable). Runtime SA is
  `exammitra-mcp@ge-standard-trail.iam.gserviceaccount.com` ✓.
- **(c) MCP SA cannot write:** project-level roles for `exammitra-mcp@…` are **exactly**
  `roles/datastore.viewer` + `roles/aiplatform.user` — nothing else; viewer is read-only by definition.
  A live write attempt via impersonation was **not possible** (good: `iam.serviceAccounts.getAccessToken`
  denied even to the project owner account — no TokenCreator grants exist), so the write-denial is judged
  from roles, which is conclusive for Firestore. No `allUsers` at project level either ✓.
- **(d) No phone numbers:** regex `\d{10}` (excluding `content_hash`/`embedding`) over **every doc** in
  sections, seating_groups, rooms, exam_papers, **all 503 faculty**, aliases, departments, data_gaps,
  exams, load_runs → 0 hits; 20 random `knowledge_chunks` contents → 0 hits; 8 live tool outputs
  including bait queries ("phone number mobile contact of CSE HOD", "faculty mobile numbers list",
  ~20 KB of chunk text returned) → 0 hits ✓.
- **(e) Git hygiene:** `git ls-files` is **empty** — nothing is tracked, so `data/` is not tracked and
  no secrets/keys exist in git history (there is no history). `.gitignore` covers `data/`, `.venv/`,
  `.env`, `service-account*.json`; no remote configured; secret-pattern grep over the tree → clean.

| Check | Severity |
|---|---|
| 4a unauth MCP POST = 403; unauth Firestore REST = 403 | **PASS** |
| 4b no allUsers on service; invoker = GE service agent (+ owner) | **PASS** |
| 4c SA holds only datastore.viewer + aiplatform.user; impersonation blocked | **PASS** |
| 4d zero 10-digit numbers in docs, chunks, tool outputs | **PASS** |
| 4e data/ untracked, no secrets in git | **PASS** |
| The repo has **zero commits** (`git log`: "branch 'master' does not have any commits yet"). All code (ingest, mcp_server, infra, docs) is unversioned — no rollback point for the deployed revision. Not a security exposure, but commit the code (data/ stays ignored). | **MINOR** |

## 5. Freshness path — **PASS**

`meta/status` carries `last_updated` + `rows` for **all 10 datasets** (sections, seating_groups, rooms,
exam_papers, faculty, aliases, departments, data_gaps, exams, knowledge_chunks), all stamped
2026-12-02 10:28 UTC, and rows match live counts (114/12/178/73/503/204/6/8/1/404).
`mcp_server/app/data.py`: `REFRESH_CHECK_SECONDS = 300` (≤ 300 ✓); `Cache.ensure_fresh()` re-reads
`meta/status` at most every 5 min and reloads all hot collections only when the status stamp changes;
every tool result includes `last_updated` (verified live: tools returned "2026-12-02 15:58 IST").
The ingest loader (`load.py`) writes `meta/status` per dataset on every load, so upload→visible ≤ 5 min
by construction. (Full live upload-to-visible test skipped — would mutate production data.)

---

## Verdict

- **CRITICAL (must fix): none.**
- **MAJOR: none.**
- **MINOR (2):**
  1. `get_exam_timetable` silently ignores an unparseable `date` and returns the whole branch timetable
     (`found:true`) — should return `found:false` like `get_exams_on_date` does.
  2. The exammitra repo has no commits; the shipped code is unversioned.

Data integrity, tool behavior (never-raise), semantic retrieval (15/15), security posture, and the
freshness path all check out. **System is fit for GE attachment.**
