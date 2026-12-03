---
ticket: TICKET-001
feature: timetable-mcp-deploy
branch: feature/timetable-mcp-deploy
status: IN_PROGRESS   # TODO | GROOMED | CHANGES_REQUESTED | APPROVED | IN_PROGRESS | BLOCKED | READY_FOR_REVIEW | COMPLETED
co_claimants:
  agent: ""
estimated_sessions: "3–4"
estimated_hours: "—"
started_at: "2026-12-03"
target_end_date: ""
actual_end_date: ""
groomed_by: "Purna Chandra Rao"
groomed_at: "2026-12-03"
grooming_round: 1
approved_by: "Purna Chandra Rao"
approved_at: "2026-12-03"
last_feedback_by: ""
last_feedback_at: ""
review_notes: "Lead-created and lead-groomed: self-approved."
claimed_by: "Purna Chandra Rao"
claimed_at: "2026-12-03"
---

# TICKET-001 — Deploy the timetable MCP server for Gemini Enterprise

**Depends on:** `feature/timetable-agent`, which holds `timetable_agent/mcp_server` and is not yet in `pre-dev`.
This branch is cut from `origin/feature/timetable-agent`, which already contains `pre-dev`. Merge `feature/timetable-agent` into `pre-dev` first, or merge this branch after it.

---

## Goal

Students and faculty should get exact timetable answers from Gemini Enterprise. Low-code (Agent Designer) agents give those answers now, and high-code ADK agents will later. Both read one read-only MCP server.

Today the server is an insecure pilot:
- It is public Cloud Run, protected only by a secret key in the URL.
- SQLite and the key are baked into the image.
- It is not connected to Gemini Enterprise.

This ticket turns it into the real thing:
- **Hosting:** private Cloud Run in `ge-standard-trail`.
- **Data:** Firestore, filled by our team from the workbook now. A future builder agent can write to it later without a redeploy.
- **Sign-in:** per-user Google sign-in decides what each person may see.
- **Connection:** a custom MCP data store in the Gemini Enterprise app, used by a low-code agent.
- **Cost:** inside the free tiers.

---

## Reference

- **Code:** `timetable_agent/mcp_server/` (`README.md`, `DEPLOY_CLOUD_RUN.md`, `../MCP_USAGE.md`).
- **Repository interface:** `saptagiri_mcp/repository/base.py` defines `TimetableRepository`, with 7 read-only methods.
- **Data contract:** `saptagiri_mcp/schema.sql`, with draft, published and archived versions.
- **Sign-in already written:** `AUTH_MODE=google` in `server.py`, plus `GoogleTokenVerifier` in `auth.py`. So far it is tested only against a simulated Google reply.
- **Google docs** (read 2026-12-03):
  - https://docs.cloud.google.com/gemini/enterprise/docs/connectors/custom-mcp-server/set-up-custom-mcp-server
  - https://docs.cloud.google.com/gemini/enterprise/docs/connectors/custom-mcp-server/override-constraint-for-custom-mcp-data-stores
- **Skills:** `gemini-enterprise-agents`, `testing-patterns`.
- **Deviations from the usual process:**
  - The branch base is `feature/timetable-agent`, not `pre-dev`.
  - The test command is pytest in `mcp_server/`, not `test_agent.py`.
  - No ADK specialist is touched.

### Decisions (interview and grill, 2026-12-03)

| Topic | Decision |
|---|---|
| Project / region | `ge-standard-trail` (318133471646, Tilicho org), `asia-south1` for Cloud Run and Firestore |
| Proof first | Task 1 is a spike against the existing pilot, with no code. |
| If the spike fails for Agent Designer | Continue the ticket. The criterion becomes "the GE assistant answers through the connector". An ADK agent with `McpToolset` becomes a follow-up ticket. |
| Database | Firestore `(default)`. If it is absent, create it in asia-south1, Native mode. If another team owns it, share it. Every collection is prefixed `timetable_`. |
| Adapter | Snapshot: the server downloads the published version, rebuilds SQLite in `/tmp`, and delegates to the unchanged `SqliteRepository`. It checks for a new version every 300 s and re-downloads only when the published version id changed. User lookup is a direct Firestore read. |
| Publish | The loader writes all section documents first, then switches `status` in one batch. A half-written version is never visible. |
| Data entry | Our team runs the loader (workbook to Firestore). No editing UI. |
| Hosting | Same service `saptagiri-timetable-mcp`, new revision, `--no-allow-unauthenticated`. Grant `roles/run.invoker` to `service-318133471646@gcp-sa-discoveryengine.iam.gserviceaccount.com`. The URL key is removed. |
| Sign-in | Google OAuth set up in the GE connector. Consent screen External, publishing status In production, scopes `openid email`. Redirect `https://vertexaisearch.cloud.google.com/oauth-redirect`. The server runs `AUTH_MODE=google`. |
| Visibility | `STUDENT_SCOPE=own` and `FACULTY_SCOPE=own` |
| Unknown signed-in user | New role `unregistered`. They can see any section and use `get_class_details`. Faculty timetables are denied. `get_my_timetable` tells the agent to ask for section and batch. An empty email is still Denied. |
| Roster | Done means `users.csv` is pushed to `timetable_users` and proven with 2–3 Tilicho test accounts. The real 6,900-student roster is a follow-up. |
| Logging | Email, tool and arguments go to Cloud Logging (stderr), with the default 30-day retention. |
| Cutover / rollback | Rollback is `gcloud run services update-traffic saptagiri-timetable-mcp --to-revisions=<pilot-revision>=100` plus re-adding the `allUsers` invoker binding. Once the acceptance checks pass, delete the pilot images. They contain real names and the key. |
| Org policy | Purna, as org-policy admin, overrides the custom-MCP constraint at project level. |

---

## Agent Walkthrough

No ADK specialist in `agent.py` changes. Two agents use the server, and both are configured in the Gemini Enterprise console rather than in code.

- **Low-code timetable agent** (Agent Designer, app `tl-ge-standard-aug-2026_1786977983132`).
  - **Data/tools:** the custom MCP data store "Timetable" with all 6 actions enabled. All six are marked `readOnlyHint`, so users get no confirmation prompt.
  - **Instructions** (start from `../MCP_USAGE.md`, adapted for sign-in):
    ```text
    - Use the timetable tools for every question about a class, faculty member, room or lab.
      Answer only from what they return.
    - For "my timetable", "my lab" or "my classes", call get_my_timetable first.
    - If it says the account is not registered, ask for the section (such as 1CSE01) and lab batch
      (B1 or B2), then use get_section_timetable or get_class_details. Reuse the answer for the
      rest of the conversation.
    - If a result is ambiguous, ask which one they mean.
    - Never say a person or room is free; the data covers first-year classes only.
    ```
  - **Model:** Agent Designer default.
- **MCP server instructions** (`server.py` `INSTRUCTIONS`): unchanged.

---

## Session-State Contract

N/A. The MCP server is stateless (`stateless_http`, `json_response`), and no ADK `output_key` is added or read. Its only state is a per-instance snapshot cache, described below.

---

## Tool Contracts

The six MCP tools in `server.py` keep their exact signatures. What is new:

### Firestore layout (database `(default)`)

```
timetable_versions/{version_id}
    semester, effective_from, source, status ('draft'|'published'|'archived'),
    faculty: {faculty_id: name}, notes: [str]
timetable_versions/{version_id}/sections/{code}
    programme, cycle, class_advisor,
    subjects: [{code, name, course_code}],
    teaching: [{subject, batch, faculty_id}],
    slots:    [{day, day_order, start_time, end_time, subject, room, room_b1, room_b2}]
timetable_users/{email lowercased}
    role ('student'|'faculty'|'coordinator'), section, batch, faculty_id
```

### `Tables` (`saptagiri_mcp/loader.py`)

```python
Tables = dict  # keys and row shapes (tuples, in schema.sql column order without version_id):
# "version":  {"semester": str, "effective_from": str, "source": str}
# "sections": [(code, programme, cycle, class_advisor)]
# "subjects": [(section, code, name, course_code)]
# "faculty":  [(faculty_id, name)]
# "teaching": [(section, subject, batch, faculty_id)]
# "slots":    [(section, day, day_order, start_time, end_time, subject, room, room_b1, room_b2)]
# "notes":    [str]
def tables_from_workbook(xlsx: str, alias_csv: str | None = None) -> Tables: ...
def write_sqlite(db_path: str, tables: Tables, users: list[tuple] = DEMO_USERS) -> None: ...
def validate_users(rows: list[dict], section_codes: set[str], faculty_ids: set[str]) -> list[tuple]: ...
```

- **Purpose:** split today's `build()` into parsing (`tables_from_workbook`) and writing (`write_sqlite`), so the Firestore path can reuse both. `validate_users` is the row check from `add_users`, pulled out unchanged. It returns `(email, role, section, batch, faculty_id)` tuples and raises `ValueError` on the first bad row.
- **No-invention guarantee:** pure transformation of the workbook. It adds nothing that isn't in the file.

### `saptagiri_mcp/firestore_store.py`

```python
VERSIONS, USERS = "timetable_versions", "timetable_users"
def write_version(client, version_id: str, tables: Tables) -> None      # status 'draft'
def publish(client, version_id: str) -> None                             # one batch: old published → archived, this → published
def published_id(client) -> str | None                                   # None when nothing is published
def read_tables(client, version_id: str) -> Tables
def write_users(client, rows: list[tuple]) -> int                        # validated tuples; returns count
```

- **No-invention guarantee:** `read_tables(write_version(t))` round-trips `t` exactly. `published_id` raises `LookupError` if more than one version is published.

### `FirestoreRepository` (`saptagiri_mcp/repository/firestore.py`)

```python
class FirestoreRepository(TimetableRepository):
    def __init__(self, client, snapshot_dir: str, snapshot_seconds: int = 300, clock=time.monotonic): ...
```

- **Timetable methods:** `version`, `sections`, `section_slots`, `faculty_slots`, `find_faculty` and `sections_taught` call `self._current()` and delegate to a `SqliteRepository` built from `read_tables(published_id)` via `write_sqlite(path, tables, users=[])`.
- **`_current()` (freshness check):**
  - It calls `published_id()` at most once per `snapshot_seconds`.
  - It rebuilds the SQLite copy only when that id changed, writing to `snapshot_dir/timetable-<id>.db` through a temp file and a replace.
  - If nothing is published, `version()` raises `LookupError`, which becomes the existing "timetable data is unavailable" error.
- **`user(email)`:** reads `timetable_users/{email.lower()}`. It returns `None` when that document is missing. Otherwise it returns `{email, role, section, batch, faculty_id, faculty_name}`, with `faculty_name` taken from the snapshot's faculty table.
- **Registered** in `repository/__init__.py` as `BACKENDS["firestore"]`. It uses `google.cloud.firestore.Client(database=settings.firestore_database)` with ADC, which is the Cloud Run service account in production.

### `TimetableService` change (`service.py`)

- `UNREGISTERED = {"role": "unregistered", "section": None, "batch": None, "faculty_id": None, "faculty_name": None}`.
- **`user(email)`:** an empty email still raises `Denied`. An email that isn't in the roster returns `UNREGISTERED` instead of `Denied`.
- **What `unregistered` can do:**
  - It counts as sees-all in `_check_section`.
  - `faculty_timetable` raises `Denied("Faculty timetables are only for registered accounts.")`.
  - `my_timetable` raises `BadRequest("This account is not registered yet. Ask the user for their section and lab batch (B1 or B2), then use get_section_timetable.")`.

---

## Test Scenarios

- **Happy path:**
  - A registered student reads their own week, with only their own batch for labs.
  - A faculty member reads their own timetable.
  - A coordinator reads everything.
  - The same answers come from the SQLite and Firestore backends.
- **No results:**
  - An unknown section or subject gets the existing BadRequest.
  - No published version gives "The timetable data is unavailable right now."
- **Unregistered signed-in user:** sees any section and class details, cannot see faculty timetables, and `get_my_timetable` tells the agent what to ask.
- **Failures:**
  - A Firestore exception during refresh gives the existing "unavailable" ToolError, logged with outcome `error`.
  - A bad token is rejected (existing `test_google_token_checks`).
  - An unauthenticated HTTP call to Cloud Run gets 403 from Cloud Run IAM (ops check).
- **Publishing:**
  - While a draft is being written, readers still get the old published version.
  - After `publish`, the next refresh past `snapshot_seconds` serves the new one.
  - Exactly one version is ever published.
- **Roster:** a bad row (unknown section or faculty, bad role) is rejected before anything is written to Firestore.
- **Real people:** faculty names stay in Firestore and `data/` (git-ignored) only. Neither the image nor git contains them (structural test plus `.gcloudignore`).

---

## Test Plan

All tests live in `timetable_agent/mcp_server/tests/`. They use an in-memory `FakeFirestore` (`tests/fake_firestore.py`) and make no network calls.

- [ ] `test_unregistered_user_sees_sections_not_faculty` (`test_server.py`). Replaces `test_unknown_user_gets_nothing`.
- [ ] `test_empty_email_is_still_refused` (`test_server.py`)
- [ ] `test_build_equals_write_sqlite_of_tables` (`test_loader_split.py`)
- [ ] `test_firestore_round_trip_keeps_every_table` (`test_firestore_store.py`)
- [ ] `test_publish_switches_exactly_one_version_last` (`test_firestore_store.py`)
- [ ] `test_firestore_repository_matches_sqlite` (`test_firestore_repository.py`)
- [ ] `test_snapshot_refreshes_only_after_interval_and_new_version` (`test_firestore_repository.py`)
- [ ] `test_user_lookup_reads_timetable_users` (`test_firestore_repository.py`)
- [ ] `test_nothing_published_is_unavailable` (`test_firestore_repository.py`)
- [ ] `test_bad_roster_writes_nothing` (`test_firestore_store.py`)
- [ ] `test_image_ships_no_data_and_runs_google_firestore` (`test_deploy.py`)

---

## Risks, Dependencies, Rollback

- **Structural risk:** none of the ADK built-in/function-tool kind, because no ADK agent changes. The MCP equivalent is a write tool slipping in. Guarded by the existing `test_tools_are_read_only_and_take_no_identity`.
- **Real-people risk:**
  - Faculty names are real.
  - Mitigations: not in git, not in the image, no names listed to users who aren't allowed to see them (existing `test_limited_users_never_get_a_list_of_names`), and logs kept 30 days.
  - The pilot images that contain names are deleted in Task 12.
- **Accepted risk (Purna, 2026-12-03, after code review):** an `unregistered` user is refused faculty timetables but can open every section timetable, which lists faculty names, so a faculty member's week can be reassembled. Until the roster is loaded that is everyone. Accepted: names in section timetables are not treated as sensitive. Revisit when the real roster lands (option: hide names for `unregistered`).
- **Low-code support unproven.** Task 1 checks it. If it fails, swap the criterion (see Decisions).
- **Org policy.** The constraint must be overridable at project level, which Task 1 verifies. If only the org level works, Purna sets it at the org level, scoped by condition or tag to this project if possible.
- **Shared Firestore `(default)`.** Possibly owned by another team. Our collections are prefixed, and our service account has `roles/datastore.viewer` on the whole project. That is broader than needed: it can read the other team's collections too. Accepted, because the server is read-only.
- **OAuth.**
  - The consent screen must be External, since SNPSU accounts later come from outside the Tilicho org.
  - With only `openid email` scopes, it can be set to In production without Google verification.
  - Any Google account can sign in, but only users of the GE app can reach the server.
- **Cold start.** With minimum instances at 0, the first call after idle pays container start plus a snapshot download (about 76 reads). Expected 2–5 s. Accepted for a free setup.
- **Depends on:** `feature/timetable-agent` merged before or with this branch.
- **Rollback:** `update-traffic` back to the pilot revision, plus `gcloud run services add-iam-policy-binding saptagiri-timetable-mcp --member=allUsers --role=roles/run.invoker`, plus switching the GE data store back to No auth and the pilot URL. This is only possible until Task 12 deletes the pilot images.
- **Cost:**
  - Cloud Run request-based billing, 0–1 instances, inside the 2M requests a month free tier.
  - Firestore at roughly 76 reads per instance refresh plus 1 read per call, far below 50k a day.
  - Builds use the Cloud Build free minutes. Artifact Registry storage beyond 0.5 GB is charged, so old images get deleted.

---

## Implementation Plan

### Global Constraints

- **The MCP server stays read-only.** Every tool keeps `ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)` and has no identity argument.
- **Identity comes only from the verified Google token** (`AUTH_MODE=google`), never from a tool argument.
- **No timetable data, faculty names, keys or secrets** in git or in the container image.
- **Region `asia-south1`.** Project `ge-standard-trail` (number `318133471646`).
- **Firestore database `(default)`.** Collections `timetable_versions` (with subcollection `sections`) and `timetable_users`, with no other names.
- **Snapshot refresh:** `snapshot_seconds = 300`.
- **Dependency:** `google-cloud-firestore==2.34.1`.
- **Visibility:** `STUDENT_SCOPE=own`, `FACULTY_SCOPE=own`. The unknown signed-in role is `unregistered`.
- **Real-people rules:** answer only from tool results; never list names to users who may not see them; never say a person or room is free.
- **Set up once:**
  ```bash
  cd timetable_agent/mcp_server
  python3.11 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
  .venv/bin/python -m saptagiri_mcp.loader "/mnt/c/Users/PurnaChandraRao/Downloads/SOET TT(EC &PC) as on 7 _10_26.xlsx"
  ```
- **Test command:** `.venv/bin/python -m pytest -q`, run in `timetable_agent/mcp_server`.
- **gcloud:** runs in WSL as `wsl -e bash -lc "..."`. Do `gcloud auth login --no-launch-browser` and `gcloud auth application-default login --no-launch-browser` first. The user completes both sign-ins in a terminal tab.

### Task 1: Spike — connect the pilot to an Agent Designer agent (ops, no code)

**Files:** none (outcome recorded in this ticket's Change Log and Verification Log)
**Interfaces:** pilot MCP address `https://saptagiri-timetable-mcp-318133471646.asia-south1.run.app/mcp/<key from data/access_key.txt>`

- [ ] Sign in to gcloud (user), then run `gcloud projects get-ancestors ge-standard-trail` and record the organization id.
- [ ] Find the constraint id:
  ```bash
  gcloud org-policies list --project=ge-standard-trail --show-unset | grep -i mcp
  ```
  Also run `gcloud org-policies describe <id> --project=ge-standard-trail --effective`.
- [ ] Override the constraint at project level (Purna approves first):
  - Write `policy.yaml` with `name: projects/ge-standard-trail/policies/<id>` and `spec: {rules: [{enforce: false}]}`.
  - Apply it with `gcloud org-policies set-policy policy.yaml`.
  - If the project level is refused, apply the same file with `name: organizations/<org-id>/policies/<id>` and record that.
- [ ] Check the egress policy:
  ```bash
  gcloud org-policies list --project=ge-standard-trail --show-unset | grep -i -E "egress|datasource"
  ```
  If `allowedEgressFqdns` is enforced, add `saptagiri-timetable-mcp-318133471646.asia-south1.run.app`, `accounts.google.com` and `oauth2.googleapis.com`.
- [ ] Record the Firestore state with `gcloud firestore databases list --project=ge-standard-trail`. Note whether `(default)` exists, its location, and its type.
- [ ] In the console, open GE app `tl-ge-standard-aug-2026_1786977983132`, then **Connected data stores → Custom MCP server**.
  - Name it "Timetable", choose **No authentication**, and enter the pilot MCP address.
  - Then **Actions → Reload custom actions**, select all 6, and **Enable actions**.
- [ ] In Agent Designer, create "Timetable (spike)". Add the "Timetable" data store, paste the instructions from `../MCP_USAGE.md`, and ask: "Show 1CSE01 on Monday".
- [ ] Prove the call happened:
  ```bash
  gcloud run services logs read saptagiri-timetable-mcp --project ge-standard-trail --region asia-south1 --limit 20
  ```
  This must show `"tool": "get_section_timetable"` with `"section": "1CSE01"`. The answer must list 7 Monday classes.
- [ ] If Agent Designer can't attach the data store, ask the same question in the GE assistant with the data store selected. If that works, edit the first Acceptance Criterion to "the GE assistant answers…" and add a follow-up ticket "ADK timetable agent with McpToolset" to Documentation.
- [ ] Record the outcome in the Change Log and the Verification Log.

### Task 2: Unregistered signed-in users

**Files:** Modify `saptagiri_mcp/service.py` · Test `tests/test_server.py`
**Interfaces:** `TimetableService.user(email) -> dict` returns `UNREGISTERED` for a non-empty, unknown email.

- [x] Replace `test_unknown_user_gets_nothing` with `test_unregistered_user_sees_sections_not_faculty`. With `call("stranger@example.edu", ...)`, assert:
  - `whoami` returns `role == "unregistered"`.
  - `get_section_timetable {"section": "1CSE05"}` is not an error.
  - `get_class_details {"subject": "MAT", "section": "1CSE05"}` is not an error.
  - `get_faculty_timetable {"faculty_name": "kumar"}` is an error containing "registered accounts".
  - `get_my_timetable` is an error containing "section and lab batch".
- [x] Add `test_empty_email_is_still_refused`: `call("", "whoami", tmp_path)[0]` is True.
- [x] Run `.venv/bin/python -m pytest -q` and verify RED. The new tests must fail on the unregistered assertions, not on import.
- [x] In `service.py`:
  - Add `UNREGISTERED`.
  - In `user()`, return it when `email` is set but `self.repo.user(email)` is `None`.
  - Add `"unregistered"` to the sees-all check in `_check_section` only. Do not add it to `SEES_ALL`, because `faculty_timetable` uses that.
  - In `faculty_timetable`, raise `Denied("Faculty timetables are only for registered accounts.")` when the role is `unregistered`.
  - In `my_timetable`, raise `BadRequest("This account is not registered yet. Ask the user for their section and lab batch (B1 or B2), then use get_section_timetable.")` when the role is `unregistered`.
- [x] Run pytest and verify GREEN, including all earlier tests.
- [x] Commit `feat(timetable-mcp): let unregistered signed-in users ask by section (TICKET-001)`.

### Task 3: Split the loader into parse and write

**Files:** Modify `saptagiri_mcp/loader.py` · Test `tests/test_loader_split.py`
**Interfaces:** `tables_from_workbook(xlsx: str, alias_csv: str | None = None) -> Tables`; `write_sqlite(db_path: str, tables: Tables, users: list[tuple] = DEMO_USERS) -> None`; `DEMO_USERS: list[tuple]`.

- [x] Write `test_build_equals_write_sqlite_of_tables`:
  - It is skipped unless env `SOET_XLSX` points at the workbook.
  - Run `build(xlsx, tmp/a.db)`, and separately `write_sqlite(tmp/b.db, tables_from_workbook(xlsx))`.
  - Assert that every table in schema.sql has identical `SELECT * ... ORDER BY 1,2,3` rows in both databases.
- [x] Run `SOET_XLSX="/mnt/c/Users/PurnaChandraRao/Downloads/SOET TT(EC &PC) as on 7 _10_26.xlsx" .venv/bin/python -m pytest -q tests/test_loader_split.py` and verify RED with an ImportError on `tables_from_workbook`.
- [x] Move the alias handling and the row building out of `build()` into `tables_from_workbook`. The demo users are `DEMO_USERS`, where the faculty demo user's id is the `PSC` teacher of `1CSE01`, resolved inside `write_sqlite` exactly as today.
  - `write_sqlite` does the schema, the inserts, the temp file and the replace.
  - `build()` becomes `tables_from_workbook`, then `write_sqlite`, then the existing anonymise and users steps, with the same return dict.
- [x] Run the full pytest and verify GREEN.
- [x] Commit `refactor(timetable-mcp): split loader into parse and write (TICKET-001)`.

### Task 4: Firestore store (writer and reader)

**Files:** Create `saptagiri_mcp/firestore_store.py`, `tests/fake_firestore.py` · Modify `requirements.txt` (add `google-cloud-firestore==2.34.1`) · Test `tests/test_firestore_store.py`
**Interfaces:** see Tool Contracts → `firestore_store.py`.

`FakeFirestore` supports:
- `collection(name)` returns a collection with `document(id)`, `stream()` and `where(filter=FieldFilter)`, plus `.limit(n)` and `.stream()`.
- A document has `set(dict)`, `update(dict)` and `get()`, plus `collection(name)`. `get()` returns a snapshot with `.exists`, `.id` and `.to_dict()`.
- `batch()` returns an object with `set`, `update` and `commit`. Writes apply only on `commit`.
- It records every applied write in `self.log` as `(path, data)`, in order.

- [x] Write `tests/fake_firestore.py` as above. It is test support, not production code.
- [x] Write `test_firestore_round_trip_keeps_every_table`. Build `tables` with `tables_from_workbook` (skip unless `SOET_XLSX` is set), call `write_version(fake, "v1", tables)`, and assert that `read_tables(fake, "v1") == tables`, with lists compared as sorted.
- [x] Write `test_publish_switches_exactly_one_version_last`:
  - Run `write_version` for v1, then `publish(v1)`, then `write_version` for v2.
  - Assert `published_id == "v1"` while v2 is a draft.
  - Run `publish(v2)`.
  - Assert `published_id == "v2"`, v1's status is `archived`, and the last two `log` entries are the two status updates from a single batch.
- [x] Run pytest and verify RED (ModuleNotFoundError: `saptagiri_mcp.firestore_store`).
- [x] Implement `firestore_store.py` against `google.cloud.firestore_v1.base_query.FieldFilter`:
  - `write_version` writes every `sections/{code}` document first, then the version document with status `draft`.
  - `publish` uses one batch.
  - `published_id` queries `status == "published"` with limit 2, and raises `LookupError` if 2 come back.
- [x] Run pytest and verify GREEN.
- [x] Commit `feat(timetable-mcp): store timetable versions in Firestore (TICKET-001)`.

### Task 5: FirestoreRepository

**Files:** Create `saptagiri_mcp/repository/firestore.py` · Modify `saptagiri_mcp/repository/__init__.py`, `saptagiri_mcp/config.py` (add `firestore_database: str = "(default)"`, `snapshot_seconds: int = 300`, `snapshot_dir: str = "/tmp/timetable"`) · Test `tests/test_firestore_repository.py`
**Interfaces:** `FirestoreRepository(client, snapshot_dir: str, snapshot_seconds: int = 300, clock=time.monotonic)`; `BACKENDS["firestore"]`.

- [x] Write `test_firestore_repository_matches_sqlite`:
  - Load the workbook into the fake and publish it.
  - Call `write_users(fake, [("student.cse@example.edu","student","1CSE01","B1",None)])`.
  - For every section code and every faculty id, assert that `section_slots`, `faculty_slots`, `sections_taught`, `sections()`, `version()` and `find_faculty("kumar")` are equal on `FirestoreRepository` and on `SqliteRepository(data/timetable.db)`.
- [x] Write `test_snapshot_refreshes_only_after_interval_and_new_version`. Use a fake clock and count `published_id` calls through a fake wrapper:
  - The first call loads.
  - A second call at t+10 makes no query.
  - At t+301 it queries, and with the id unchanged it does not rebuild (the file's mtime is unchanged).
  - After `publish(v2)` and t+602, `version()["source"]` is v2's.
- [x] Write `test_user_lookup_reads_timetable_users`: the known email (in mixed case) returns role `student` and section `1CSE01`; an unknown email returns `None`.
- [x] Write `test_nothing_published_is_unavailable`. With an empty fake, an MCP call `whoami` through `create_server(settings, repository=FirestoreRepository(fake, ...))` with `auth_mode="dev"` returns the error "The timetable data is unavailable right now."
- [x] Run pytest and verify RED.
- [x] Implement `firestore.py` as described in Tool Contracts. Register `_firestore(settings)` in `BACKENDS`; the Firestore import happens inside the factory. Add the three `Settings` fields.
- [x] Run pytest and verify GREEN.
- [x] Commit `feat(timetable-mcp): read the published timetable from Firestore (TICKET-001)`.

### Task 6: Loader CLI for Firestore and roster

**Files:** Modify `saptagiri_mcp/loader.py` (`validate_users`, `add_users` uses it, `main()` flags) · Test `tests/test_firestore_store.py`
**Interfaces:**
```
python -m saptagiri_mcp.loader <xlsx> --firestore --version-id <id> [--publish] [--users <csv>]
```
`validate_users(rows: list[dict], section_codes: set[str], faculty_ids: set[str]) -> list[tuple]`.

- [x] Write `test_bad_roster_writes_nothing`. Give `validate_users` rows where the second has an unknown section, and assert it raises `ValueError`. Separately, the existing `test_users_file_adds_accounts_and_rejects_bad_rows` must stay green.
- [x] Add a CLI-level test with `main(argv, client=fake)`. Running with `--firestore --version-id v1 --publish --users <tmp csv with 1 good row>` leaves `published_id == "v1"` and one `timetable_users` document.
- [x] Run pytest and verify RED.
- [x] Implement:
  - Pull `validate_users` out of `add_users`, which now calls it.
  - `main(argv=sys.argv[1:], client=None)` parses the flags.
  - With `--firestore`, it builds `tables_from_workbook`, runs `write_version`, then `publish` if `--publish`, then `write_users(validate_users(...))` if `--users`.
  - The client defaults to `firestore.Client(database=Settings.from_env().firestore_database)`.
  - Without `--firestore`, the behaviour is unchanged.
- [x] Run pytest and verify GREEN.
- [x] Commit `feat(timetable-mcp): load timetable and roster into Firestore (TICKET-001)`.

### Task 7: Container ships no data and runs sign-in and Firestore

**Files:** Modify `Dockerfile`, `.gcloudignore`, `.dockerignore` · Test `tests/test_deploy.py`
**Interfaces:**
- Dockerfile `ENV HOST=0.0.0.0 PORT=8080 AUTH_MODE=google DATA_BACKEND=firestore LOG_PATH=- PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1`.
- `GOOGLE_CLIENT_ID` and `PUBLIC_URL` are set at deploy time.

- [x] Write `test_image_ships_no_data_and_runs_google_firestore`. Read the files as text and assert:
  - `.gcloudignore` and `.dockerignore` each have a line `data/`.
  - The Dockerfile contains `AUTH_MODE=google` and `DATA_BACKEND=firestore`, and does not contain `AUTH_MODE=none` or `access_key`.
- [x] Run pytest and verify RED.
- [x] Edit the three files. Replace the `.gcloudignore` header comment, because `data/timetable.db` is no longer uploaded.
- [x] Run pytest and verify GREEN.
- [x] Commit `chore(timetable-mcp): deploy with sign-in and Firestore, no data in image (TICKET-001)`.

### Task 8: Data and service account (ops)

**Files:** none
**Interfaces:** service account `timetable-mcp@ge-standard-trail.iam.gserviceaccount.com`

- [ ] If Task 1 found no `(default)` database:
  ```bash
  gcloud firestore databases create --database="(default)" --location=asia-south1 --type=firestore-native --project=ge-standard-trail
  ```
  If it exists, use it as it is.
- [ ] Create the service account:
  ```bash
  gcloud iam service-accounts create timetable-mcp --project=ge-standard-trail --display-name="Timetable MCP server"
  ```
- [ ] Grant it read access:
  ```bash
  gcloud projects add-iam-policy-binding ge-standard-trail --member=serviceAccount:timetable-mcp@ge-standard-trail.iam.gserviceaccount.com --role=roles/datastore.viewer --condition=None
  ```
- [ ] Write `data/users.csv` with the test roster: one Tilicho account as `student,1CSE01,B1` and one as `faculty` with a real faculty name from `data/timetable.db`. Purna picks the accounts.
- [ ] Load and publish:
  ```bash
  .venv/bin/python -m saptagiri_mcp.loader "<xlsx>" --firestore --version-id sem1-2026-27-v1 --publish --users data/users.csv
  ```
- [ ] Verify with `gcloud firestore` that the counts match (75 section documents) and that `published_id` is `sem1-2026-27-v1`.

### Task 9: OAuth client (ops)

**Files:** none
**Interfaces:** OAuth client id (not secret; set as `GOOGLE_CLIENT_ID`); the client secret goes only into the GE connector.

- [ ] Console → Google Auth Platform (ge-standard-trail):
  - Branding: app name "Saptagiri Timetable".
  - Audience: **External**, publishing status **In production**.
  - Data access: scopes `openid` and `.../auth/userinfo.email` only.
- [ ] Clients → Create → Web application "Timetable MCP (Gemini Enterprise)". Authorized redirect URI: `https://vertexaisearch.cloud.google.com/oauth-redirect`.
- [ ] Record the client id in `DEPLOY_CLOUD_RUN.md` (Task 12). Do not record the secret anywhere in the repo.

### Task 10: Deploy private (ops)

**Files:** none
**Interfaces:** service URL `https://saptagiri-timetable-mcp-318133471646.asia-south1.run.app`, MCP path `/mcp`.

- [ ] Record the current pilot revision name (the rollback target):
  ```bash
  gcloud run services describe saptagiri-timetable-mcp --region asia-south1 --project ge-standard-trail --format='value(status.latestReadyRevisionName)'
  ```
- [ ] Deploy from `timetable_agent/mcp_server`:
  ```bash
  gcloud run deploy saptagiri-timetable-mcp --source . --project ge-standard-trail --region asia-south1 --no-allow-unauthenticated --service-account timetable-mcp@ge-standard-trail.iam.gserviceaccount.com --min-instances 0 --max-instances 1 --cpu 1 --memory 512Mi --cpu-throttling --set-env-vars GOOGLE_CLIENT_ID=<client id>,PUBLIC_URL=https://saptagiri-timetable-mcp-318133471646.asia-south1.run.app/mcp
  ```
- [ ] Remove public access:
  ```bash
  gcloud run services remove-iam-policy-binding saptagiri-timetable-mcp --project ge-standard-trail --region asia-south1 --member=allUsers --role=roles/run.invoker
  ```
- [ ] Let Gemini Enterprise call it:
  ```bash
  gcloud run services add-iam-policy-binding saptagiri-timetable-mcp --project ge-standard-trail --region asia-south1 --member=serviceAccount:service-318133471646@gcp-sa-discoveryengine.iam.gserviceaccount.com --role=roles/run.invoker
  ```
- [ ] Check that unauthenticated calls are refused. This must print `403`:
  ```bash
  curl -s -o /dev/null -w "%{http_code}\n" -X POST https://saptagiri-timetable-mcp-318133471646.asia-south1.run.app/mcp
  ```
- [ ] Check that the old key URL no longer serves: with an identity token (`-H "Authorization: Bearer $(gcloud auth print-identity-token)"`), a POST to `/mcp/<old key>` returns 404.

### Task 11: Switch the GE connector to sign-in (ops)

**Files:** none
**Interfaces:** custom MCP data store "Timetable" in app `tl-ge-standard-aug-2026_1786977983132`.

- [ ] Edit the data store, or recreate it with the same name if auth can't be edited:
  - MCP Server URL `https://saptagiri-timetable-mcp-318133471646.asia-south1.run.app/mcp`, authentication **OAuth 2.0**.
  - Authorization URL `https://accounts.google.com/o/oauth2/v2/auth`, Token URL `https://oauth2.googleapis.com/token`.
  - Client id and secret from Task 9, scopes `openid email`, **Enable PKCE** on.
- [ ] Actions → Reload custom actions → enable all 6.
- [ ] Update the Agent Designer agent's instructions to the text in Agent Walkthrough.
- [ ] As Purna, ask "What is my timetable today?". Authorize when prompted. Check that the logs show `"user": "<Purna's email>"` and `"tool": "get_my_timetable"`.

### Task 12: Acceptance, cleanup, docs

**Files:** Modify `timetable_agent/mcp_server/DEPLOY_CLOUD_RUN.md`, `timetable_agent/mcp_server/README.md` (Deployment section), `timetable_agent/MCP_USAGE.md` (status table and GE section)
**Interfaces:** none

- [ ] Run these checks and record each one in the Verification Log, with its log line:
  - The student test account asks "my timetable" and gets 1CSE01 B1.
  - It asks for 1CSE05 and is refused.
  - The faculty test account gets their own timetable.
  - An unregistered Tilicho account is asked for a section and is refused faculty timetables.
- [ ] Delete the pilot images (Purna confirms first; permanent):
  ```bash
  gcloud artifacts docker images list asia-south1-docker.pkg.dev/ge-standard-trail/cloud-run-source-deploy/saptagiri-timetable-mcp --include-tags
  ```
  Then delete each digest that no current revision serves. Also delete the pilot revisions:
  ```bash
  gcloud run revisions delete <rev> --region asia-south1 --project ge-standard-trail
  ```
- [ ] Rewrite `DEPLOY_CLOUD_RUN.md` to describe private access, sign-in, Firestore, the loader commands, rollback and cost. Remove the access-key instructions.
- [ ] Update the `MCP_USAGE.md` status table: hosting is private with sign-in; connected to Gemini Enterprise is Done or Partial, per Task 1's outcome.
- [ ] Run the full pytest and verify GREEN. Commit `docs(timetable-mcp): private deploy with sign-in and Firestore (TICKET-001)`.
- [ ] Add a row to Delays & Blockers: "billing check due 2026-12-10 — Billing → Reports filtered to ge-standard-trail, services Cloud Run, Firestore, Cloud Build, Artifact Registry: all $0.00 after credits/free tier". On that date, record the result in the Verification Log.

---

## Acceptance Criteria

- [ ] Spike: an Agent Designer agent in GE app `tl-ge-standard-aug-2026_1786977983132` answers a timetable question through the custom MCP data store, as shown by the Cloud Run log line. If Agent Designer can't attach it, the GE assistant does.
- [ ] The server reads from Firestore `(default)` in `ge-standard-trail`. The loader fills and publishes it from the SOET workbook. `pytest -q` passes, including the Firestore tests.
- [ ] The Cloud Run service has no `allUsers` binding. An unauthenticated `curl` gets 403, and Gemini Enterprise calls succeed.
- [ ] A signed-in student in the roster gets only their own section. A signed-in unknown user is asked for their section and cannot see faculty timetables.
- [ ] Neither the image nor git contains timetable data, faculty names, keys or secrets.
- [ ] The pilot revisions and their images are deleted once the new path works.
- [ ] After one week, billing shows $0.00 for Cloud Run, Firestore, Cloud Build and Artifact Registry in ge-standard-trail.

---

## Out of Scope

- The high-code builder agent that creates timetables and writes drafts (future ticket). This ticket only keeps the draft/published contract it will need.
- Loading the real roster of about 6,900 students (follow-up; source unknown).
- Connecting to the SNPSU Gemini Enterprise app (different org: needs a cross-org invoker or a copy in `gemini-enterprise-snpsu`).
- An editing UI for university staff.
- Write tools on the MCP server.

---

## Lead Feedback

> _Appended by `/review-ticket` only when a lead requests changes._

---

## Documentation

- **ADRs:** n/a
- **Parent ticket:** none
- **Follow-up tickets:** real student roster; builder agent; SNPSU GE connection; (conditional on Task 1) ADK timetable agent with McpToolset

---

## Automation Tests

| Layer | Path | Suites | Status |
|-------|------|--------|--------|
| MCP server | `timetable_agent/mcp_server/tests/` | test_server, test_deploy, test_no_signin, test_loader_split, test_firestore_store, test_firestore_repository | planned |

---

## Change Log

| Date | Change | Driver | Migration / Commit |
|------|--------|--------|--------------------|
| 2026-12-03 | Ticket scaffolded via /new-feature | Purna | 775ad16 |
| 2026-12-03 | Groomed: design, grill decisions, Implementation Plan | Purna | — |
| 2026-12-03 | Task 2: unregistered signed-in users | Purna | this commit |
| 2026-12-03 | Task 3: loader split into tables_from_workbook + write_sqlite | Purna | this commit |
| 2026-12-03 | Task 4: Firestore store (write_version, publish, published_id, read_tables, write_users) | Purna | this commit |
| 2026-12-03 | Task 5: FirestoreRepository (snapshot to SQLite, 300 s check) registered as firestore | Purna | this commit |
| 2026-12-03 | Task 6: loader --firestore/--version-id/--publish/--users; validate_users shared | Purna | this commit |
| 2026-12-03 | Task 7: image ships no data; AUTH_MODE=google, DATA_BACKEND=firestore | Purna | this commit |
| 2026-12-03 | Code review (2 BLOCK, 5 WARN, 4 NIT). Fixed: version ids are single-use; publish archives every published version; roster load replaces the roster; emails lowercased and unique; --firestore refuses --anonymize; build cleans up its staging file and data/ is git-ignored; old snapshot files deleted; always-on small-timetable backend comparison. Accepted: faculty names visible to unregistered users. Deferred (ponytail): transactional publish; NITs on refresh back-off and faculty-map read outside the lock. | Purna | this commit |
| 2026-12-03 | Task 1 findings: org 134605832225; Purna is project Owner but has no org-policy rights (orgpolicy.policies.list denied at org), so the MCP constraint override needs a Tilicho org-policy admin or a console check first. Pilot key not on this machine, so the spike runs against the new private service instead of the pilot. Task 8: Firestore (default) already exists in us-central1 (shared, per decision); loaded+published sem1-2026-27-v1 (75 sections, 2176 slots); SA timetable-mcp@ with datastore.viewer; roster pending account choice. Task 10 (spike variant): revision 00003-gdc private, AUTH_MODE=none with secret path (temporary until OAuth), invoker = discoveryengine SA only; no-token 403, token 200 (cold 4.7 s, warm 0.2 s). First deploy (00002) crashed: openpyxl imported by the server, fixed test-first in c04ac80. Rollback revision: saptagiri-timetable-mcp-00001-g7w. | Purna | c04ac80 |

---

## Delays & Blockers

**Active blockers:**
- 2026-12-03 — Spike blocked: creating the custom MCP data store in app `tl-ge-standard-aug-2026_1786977983132` is denied by `constraints/discoveryengine.managed.disableCustomMcpServerConnector` (tracking c4502137668917036). Purna has no org-policy rights in org 134605832225. Needs a Tilicho Organization Policy Administrator to set a project-level override on `ge-standard-trail` to Not enforced.

---

## Verification Log

Filled by `/build-ticket` (done gate) and `/complete-feature` (pre-merge gate), both via the `superpowers:verification-before-completion` skill. Do not edit by hand. Every row is a command that was actually run, with its actual output. An unrun row is an empty row, not a ticked one.

| Surface | Bullet | Verified by | Date | Pass |
|---------|--------|-------------|------|------|
| —       | —      | —           | —    | —    |

---

## Token Ledger

Filled by SessionEnd hook — do not edit manually.

**Estimate:** 3–4 sessions · ~—h
**Sessions:** 0 · **Total tokens:** 0 in / 0 out / 0 cache

| session_id | dev | started | duration | input | output | cache_read | cost_usd |
|------------|-----|---------|----------|-------|--------|------------|---------|
