# ExamMitra MCP Server — Complete Build Reference (all tables)

Everything we used and everything we did, in table form.

## 1. Technology stack — what we used and why

| Technology | Version/Spec | What it does here | Why chosen |
|---|---|---|---|
| Python | 3.12 | Language for server + ingest | GCP client support, team standard |
| uv | latest | Dependency/venv manager | Fast, lockfile, clean Docker export |
| **MCP Python SDK** (`mcp[cli]`) | 2.3.0 | The protocol layer: `MCPServer`, tools, Streamable HTTP | Official SDK; GE requires Streamable HTTP |
| Starlette | via SDK | ASGI app wrapper (mount `/mcp`, add `/healthz`) | SDK returns a Starlette app |
| uvicorn | 0.55 | ASGI web server in the container | Standard for Starlette |
| google-cloud-firestore | ≥2.16 | Read the `exammitra` DB; `find_nearest` vector queries | Named-DB + vector support |
| google-cloud-aiplatform (Vertex) | latest | `text-embedding-005` (768-dim) for search queries | Same model family as chunk embeddings |
| rapidfuzz | latest | Fuzzy matching of sections/branches/names | Fast typo tolerance |
| openpyxl | latest | Parse the seating + faculty Excels (`data_only=True`) | Reads formula results, merged cells |
| pdftoppm (poppler) | system | Render timetable PDF pages to images for transcription | Merged PDF tables can't be parsed reliably |
| Docker (`python:3.12-slim`) | — | Container image | Cloud Run requirement |
| Cloud Build + Artifact Registry | — | Build + store the image on `gcloud run deploy --source` | No local docker needed |
| **Cloud Run** (service) | asia-south1 | Hosts the MCP server, private, scale-to-zero | GE rule: default `.run.app` URL |
| Cloud Run (job) + Cloud Scheduler | asia-south1 | Data reload every 5 min with change-detection | Eventarc→job unsupported here |
| **Cloud Firestore** (named DB `exammitra`) | Native, asia-south1 | The knowledge base (+768-dim vector index) | Isolation from live `(default)` DB |
| Cloud Storage | `ge-standard-trail-exammitra` | `raw/` uploads + `reports/` load results | Simple ops workflow for exam cell |
| IAM service accounts | 2 (mcp, ingest) | Least-privilege identities | Security model |

## 2. Files we wrote — what each does

| File | Lines (~) | Purpose |
|---|---|---|
| `mcp_server/app/server.py` | 330 | `MCPServer("ExamMitra")`, the **14 tools**, `/healthz`, ASGI app with lifespan + transport security |
| `mcp_server/app/data.py` | 100 | Firestore client (`database="exammitra"`), **in-memory cache** of 8 collections, refresh on `meta/status` change (≤5 min), IST date parsing ("today"/"tomorrow") |
| `mcp_server/app/resolve.py` | 90 | Alias lookup + rapidfuzz fuzzy resolve with suggestions; hybrid **vector (find_nearest) + keyword** search |
| `mcp_server/tests/client_test.py` | 105 | Real Streamable-HTTP MCP client: initialize, tools/list, 17 golden checks |
| `mcp_server/Dockerfile` + `.gcloudignore` | 15 | Container build; keeps `.venv` out of uploads |
| `ingest/exammitra_ingest/{config,parsers,model,chunks,load,main}.py` | 700 | The data pipeline: parse → validate → build docs → idempotent load → chunks+embeddings |
| `ingest/job_entry.py` + `ingest/Dockerfile` | 70 | Cloud Run Job entry: GCS pull, **fingerprint skip**, run loader, upload report |
| `infra/deploy.sh` | 70 | Re-runnable: APIs, SAs, roles, bucket, deploys, invoker grant |
| `docs/*` (5 guides + QA) | — | GE connect steps, tool map, data updates, build playbook, QA report |
| `CLAUDE.md` | — | Decisions, data facts, GE rules, deployment state (for future sessions) |

## 3. The 14 MCP tools — what each does

| # | Tool | Input | Returns |
|---|---|---|---|
| 1 | `get_exam_timetable` | semester, branch, date? | That branch's papers (optionally one day) |
| 2 | `get_exams_on_date` | date, filters? | Everything on a date |
| 3 | `my_exam` | semester, branch, section?, date? | Paper(s) **plus rooms** in one call; flags online tests / missing seating |
| 4 | `find_exam_rooms_for_section` | section (typo-ok) | Rooms + counts for a 3rd/5th-sem section |
| 5 | `find_exam_rooms_for_group` | semester, group | Morning-session rooms + block/floor summary |
| 6 | `get_room_info` | room | Block, floor, who sits there per session |
| 7 | `list_sections` | filters? | Known sections |
| 8 | `search_faculty` | name/dept/designation | Faculty matches — **never contact details** |
| 9 | `get_department_heads` | dept? | HODs/directors |
| 10 | `search_exammitra_knowledge` | query, top_k | Semantic+keyword hits over all 404 chunks |
| 11 | `data_status` | — | Last load per dataset + the 8 data gaps |
| 12 | `find_seat_by_roll_number` | roll_no | `available:false` + "ask for your section" (data not published) |
| 13 | `get_invigilators` | filters? | `available:false` (not published) |
| 14 | `get_exam_proctors` | filters? | `available:false` (not published) |

Common behavior on all 14: `readOnlyHint:true` · compact JSON · `last_updated` in every result · misses return `{found:false, reason, suggestions}` — **never an error** · inputs case/space/hyphen-insensitive · dates in Asia/Kolkata.

## 4. What we DID — chronological build log

| Step | Action | Result |
|---|---|---|
| 1 | Verified current docs (MCP SDK API, GE custom-MCP rules, Firestore named-DB) via live fetch | Correct APIs from day one (SDK class is `MCPServer`, kwargs on `streamable_http_app()`) |
| 2 | Created Firestore named DB `exammitra` (Native, asia-south1) | Isolated from live production `(default)` |
| 3 | Transcribed timetable PDF (3 pages → images → 73-row CSV with every exception) | 0 validation rejects |
| 4 | Wrote parsers for seating Excel (merged cells forward-filled, formula cells via `data_only`) + faculty Excel (**mobiles dropped at parse**) | Counts exact: 114 sections / 12 groups / 178 rooms / 503 faculty |
| 5 | Built + ran the idempotent loader; embedded 404 chunks; created the 768-dim vector index | Index READY; hash-gating proven (re-run → `embedded: 0`) |
| 6 | Wrote the MCP server (tools, cache, fuzzy, hybrid search) and ran it locally | — |
| 7 | Ran a real MCP client test suite over Streamable HTTP | **17/17 golden checks pass** (3CSE05→A313/A319/A325, typos, injection, B1016 dual-session, …) |
| 8 | Containerized; deployed to Cloud Run **private** with a read-only SA; granted `run.invoker` to GE's service agent | Live at `https://exammitra-mcp-gkbrnu6o5a-el.a.run.app/mcp` |
| 9 | Security verification: anonymous 403 ✓, tokened handshake ✓ (then revoked), no `allUsers` ✓ | Locked down |
| 10 | Stood up the data-update loop: bucket `raw/`→ Cloud Run Job → Scheduler every 5 min with fingerprint skip | Changed upload live ≤5 min; unchanged polls ~free |
| 11 | Independent QA subagent audit (didn't write the code) | **0 critical / 0 major**; 20/20 row checks; 15/15 semantic relevance |
| 12 | Fixed both minors (bad-date now `found:false`; repo committed) + redeployed + re-verified live | Done |

## 5. Problems hit and fixed (the expensive lessons)

| # | Problem | Root cause | Fix |
|---|---|---|---|
| 1 | `TypeError: unexpected keyword 'stateless_http'` | SDK v2.x moved kwargs to `streamable_http_app()` | Pass them there, not to the constructor |
| 2 | Cloud Build failed | Local `.venv` uploaded; `uv export` emitted the project itself | `.gcloudignore` + `--no-emit-project --no-hashes` |
| 3 | Container crashed at startup (Firestore 403) | SA role grants had **silently failed** | Verify bindings, re-grant, redeploy |
| 4 | **HTTP 421 "Invalid Host header"** on Cloud Run | SDK DNS-rebinding protection rejects `*.run.app` hosts | Disable it; IAM (`run.invoker`) is the access control |
| 5 | Eventarc trigger creation failed | Cloud Run **Job** destinations unsupported in this project's Eventarc API | Cloud Scheduler 5-min poll + GCS-generation fingerprint skip |
| 6 | Scheduled reload would cost ₹300+/month in writes | Full rewrite every poll | Fingerprint short-circuit → ~free |
| 7 | Phone-number scanner false alarms | sha256 hashes contain 10-digit runs | Exclude `content_hash` fields from the scan |

## 6. Security model

| Control | Implementation |
|---|---|
| Who can call the server | ONLY `service-318133471646@gcp-sa-discoveryengine…` (GE) via `run.invoker`; `--no-allow-unauthenticated`; zero `allUsers` bindings |
| What the server can do | SA has `datastore.viewer` (cannot write) + `aiplatform.user` only |
| Client access to the DB | None exists — project has no Firebase surface; IAM-only |
| PII | Mobile numbers dropped at parse; automated 10-digit scan over docs, chunks, outputs |
| Secrets in git | None; `data/` untracked |
| Prompt-injection inputs | Tools treat input as data; adversarial strings return `found:false` |

## 7. Verification results

| Check | Result |
|---|---|
| Local MCP client suite (Streamable HTTP) | 17/17 pass |
| Deployed wire test (initialize, tools/list, golden call) | Pass; 14 tools, all `readOnlyHint` |
| Source-vs-DB spot check (20 random rows, independent code) | 20/20 exact |
| All tools under adversarial input (55 calls) | 0 raised errors |
| Semantic relevance (15 student questions, top-3) | 15/15 |
| Security (403/allUsers/write/PII/secrets) | All clean |
| Independent QA verdict | 0 CRITICAL, 0 MAJOR; 2 minors fixed |

## 8. Live deployment facts

| Item | Value |
|---|---|
| MCP endpoint | `https://exammitra-mcp-gkbrnu6o5a-el.a.run.app/mcp` |
| Cloud Run service | `exammitra-mcp`, asia-south1, private, min 0 / max 3, 512Mi |
| Database | Firestore `exammitra` — 11 collections, ~1,100 docs, vector index READY |
| Bucket | `gs://ge-standard-trail-exammitra` (`raw/`, `reports/`) |
| Refresh | Scheduler `exammitra-reload-poll` */5 min + fingerprint skip; force: job `--args=--force` |
| Monthly cost | ≈ ₹20–140 |
| Pending (user) | GE console clicks per `GE_CONNECT_STEPS.md` |
