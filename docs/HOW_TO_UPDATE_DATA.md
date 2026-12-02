# How to update ExamMitra's data

1. **Fill the template** for your dataset from `templates/` (seating_by_roll,
   invigilation_duties, exam_proctors, mentor_proctors, rooms_master, facilities,
   exam_timetable). For the three current files, keep the SAME filenames:
   - `Seating Plan-IA2.xlsx` (sheets "Morning Session" / "Afternoon Session")
   - `UPDATED SoET Faculty List 30_11_2026.xlsx`
   - `exam_timetable_IA2.csv`
2. **Upload to the bucket** → Console → Cloud Storage →
   `ge-standard-trail-exammitra` → `raw/` → Upload (overwrite the old file).
   Or: `gcloud storage cp "<file>" gs://ge-standard-trail-exammitra/raw/`
3. The reload runs automatically: a Cloud Scheduler poller runs every 5 minutes and
   loads ONLY when something in raw/ actually changed (a no-change run exits in
   seconds and costs ~nothing). To force an immediate reload:
   `gcloud run jobs execute exammitra-ingest --project ge-standard-trail --region asia-south1 --args=--force`
4. **Check the result** in `reports/` in the same bucket — the newest
   `load-<timestamp>.json` shows status + what was loaded; any rejected rows are
   listed with reasons (nothing is dropped silently). You can also eyeball the
   data: Console → Firestore → database **exammitra** → the collections.
5. The MCP server refreshes its cache automatically within **5 minutes** — no
   redeploy. The agent's answers carry `last_updated` so you can confirm.

Rules the loader enforces: rooms `A###/B####`, sections like `3CSE05`, counts > 0,
dates within 7–15 Dec 2026, start < end. **Mobile numbers are never loaded.**
