#!/usr/bin/env bash
# ExamMitra infra — re-runnable. Run AFTER the user approves the cost table.
set -euo pipefail

PROJECT=ge-standard-trail
NUMBER=318133471646
REGION=asia-south1
BUCKET=gs://${PROJECT}-exammitra
GE_SA="service-${NUMBER}@gcp-sa-discoveryengine.iam.gserviceaccount.com"

echo "== 1. APIs =="
gcloud services enable firestore.googleapis.com run.googleapis.com \
  artifactregistry.googleapis.com cloudbuild.googleapis.com eventarc.googleapis.com \
  storage.googleapis.com aiplatform.googleapis.com iam.googleapis.com \
  logging.googleapis.com discoveryengine.googleapis.com --project $PROJECT

echo "== 2. Service accounts (least privilege) =="
for SA in exammitra-ingest exammitra-mcp; do
  gcloud iam service-accounts create $SA --project $PROJECT 2>/dev/null || true
done
MCP_SA="exammitra-mcp@${PROJECT}.iam.gserviceaccount.com"
ING_SA="exammitra-ingest@${PROJECT}.iam.gserviceaccount.com"
gcloud projects add-iam-policy-binding $PROJECT --member="serviceAccount:$MCP_SA" \
  --role=roles/datastore.viewer --condition=None -q >/dev/null
gcloud projects add-iam-policy-binding $PROJECT --member="serviceAccount:$MCP_SA" \
  --role=roles/aiplatform.user --condition=None -q >/dev/null
gcloud projects add-iam-policy-binding $PROJECT --member="serviceAccount:$ING_SA" \
  --role=roles/datastore.user --condition=None -q >/dev/null
gcloud projects add-iam-policy-binding $PROJECT --member="serviceAccount:$ING_SA" \
  --role=roles/aiplatform.user --condition=None -q >/dev/null

echo "== 3. Bucket (raw/ + reports/) =="
gcloud storage buckets create $BUCKET --project $PROJECT --location $REGION 2>/dev/null || true
gcloud storage buckets add-iam-policy-binding $BUCKET \
  --member="serviceAccount:$ING_SA" --role=roles/storage.objectAdmin -q >/dev/null

echo "== 4. Deploy MCP server (PRIVATE, default run.app URL) =="
cd "$(dirname "$0")/../mcp_server"
gcloud run deploy exammitra-mcp --source . --project $PROJECT --region $REGION \
  --no-allow-unauthenticated --service-account $MCP_SA \
  --min-instances 0 --max-instances 3 --memory 512Mi \
  --set-env-vars GOOGLE_CLOUD_PROJECT=$PROJECT,EXAMMITRA_DB=exammitra

echo "== 5. run.invoker for the GE service agent =="
gcloud run services add-iam-policy-binding exammitra-mcp --project $PROJECT \
  --region $REGION --member="serviceAccount:$GE_SA" --role=roles/run.invoker -q >/dev/null

URL=$(gcloud run services describe exammitra-mcp --project $PROJECT --region $REGION \
  --format='value(status.url)')
echo "MCP URL for Gemini Enterprise: ${URL}/mcp"

echo "== 6. Ingest job + Eventarc (upload to raw/ triggers reload) =="
cd ../ingest
gcloud run jobs deploy exammitra-ingest --source . --project $PROJECT --region $REGION \
  --service-account $ING_SA --memory 512Mi --max-retries 1 \
  --set-env-vars GOOGLE_CLOUD_PROJECT=$PROJECT,EXAMMITRA_DB=exammitra \
  --command uv --args run,python,-m,exammitra_ingest.main 2>/dev/null || \
  echo "NOTE: job deploy via --source needs a Procfile/Dockerfile; see infra/README"
# Eventarc GCS trigger → run the job (service agent needs eventarc + storage perms)
gcloud eventarc triggers create exammitra-reload \
  --project $PROJECT --location $REGION \
  --destination-run-job=exammitra-ingest --destination-run-region=$REGION \
  --event-filters="type=google.cloud.storage.object.v1.finalized" \
  --event-filters="bucket=${PROJECT}-exammitra" \
  --service-account $ING_SA 2>/dev/null || echo "NOTE: create trigger after job exists"

echo "DONE"
