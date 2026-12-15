#!/usr/bin/env bash
# Deploy the Timetable Builder to its Cloud Run service (timetable-builder-a2a).
# Run from anywhere:  bash timetable_agent/deploy/deploy.sh [trial|snpsu]   (default: trial)
# Only the timetable_builder package and the files in this folder are uploaded (no tests, no data, no virtualenvs).
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
REGION=us-central1
SERVICE=timetable-builder-a2a
case "${1:-trial}" in
  trial)                                   # the trial project; runs as the default compute account
    PROJECT=ge-standard-trail
    ENGINE_ID=2755313741921779712          # the Agent Runtime whose sessions keep chat progress
    SERVICE_URL=https://timetable-builder-a2a-318133471646.us-central1.run.app
    RUN_AS=() ;;
  snpsu)                                   # Saptagiri; its own account, Firestore limited to the timetable-agent database
    PROJECT=gemini-enterprise-snpsu
    ENGINE_ID=5226454580476248064
    SERVICE_URL=https://timetable-builder-a2a-894841324048.us-central1.run.app
    RUN_AS=(--service-account "timetable-studio@$PROJECT.iam.gserviceaccount.com") ;;
  *) echo "usage: deploy.sh [trial|snpsu]" >&2; exit 1 ;;
esac

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
cp "$HERE/Dockerfile" "$HERE/requirements.txt" "$HERE/main.py" "$HERE/.dockerignore" "$STAGE/"
rsync -a --exclude '__pycache__' --exclude '*.pyc' "$ROOT/timetable_builder" "$STAGE/"

cd "$STAGE"
gcloud run deploy "$SERVICE" --source . --project "$PROJECT" --region "$REGION" --no-allow-unauthenticated \
  --memory 1Gi --timeout 600 --quiet ${RUN_AS[@]+"${RUN_AS[@]}"} \
  --set-env-vars "GOOGLE_CLOUD_PROJECT=$PROJECT,GOOGLE_CLOUD_LOCATION=global,GOOGLE_GENAI_USE_VERTEXAI=1,ENGINE_ID=$ENGINE_ID,SERVICE_URL=$SERVICE_URL"
