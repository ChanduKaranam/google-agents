#!/usr/bin/env bash
# Redeploy the Timetable Builder to its existing Cloud Run service (timetable-builder-a2a). Creates no new resource.
# Run from anywhere:  bash timetable_agent/deploy/deploy.sh
# Only the timetable_builder package and the files in this folder are uploaded (no tests, no data, no virtualenvs).
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
PROJECT=ge-standard-trail
REGION=us-central1
SERVICE=timetable-builder-a2a
ENGINE_ID=2755313741921779712          # the Agent Runtime whose sessions keep chat progress
SERVICE_URL=https://timetable-builder-a2a-318133471646.us-central1.run.app

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
cp "$HERE/Dockerfile" "$HERE/requirements.txt" "$HERE/main.py" "$HERE/.dockerignore" "$STAGE/"
rsync -a --exclude '__pycache__' --exclude '*.pyc' "$ROOT/timetable_builder" "$STAGE/"

cd "$STAGE"
gcloud run deploy "$SERVICE" --source . --project "$PROJECT" --region "$REGION" --no-allow-unauthenticated \
  --memory 1Gi --timeout 600 --quiet \
  --set-env-vars "GOOGLE_CLOUD_PROJECT=$PROJECT,GOOGLE_CLOUD_LOCATION=global,GOOGLE_GENAI_USE_VERTEXAI=1,ENGINE_ID=$ENGINE_ID,SERVICE_URL=$SERVICE_URL"
