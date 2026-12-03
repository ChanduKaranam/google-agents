# Cloud Run. See DEPLOY_CLOUD_RUN.md. Build context is this folder.
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system app
COPY --chown=app . .
USER app
# Signed-in users only; the timetable is read from Firestore. GOOGLE_CLIENT_ID and PUBLIC_URL are
# set at deploy time (gcloud run deploy --set-env-vars).
ENV HOST=0.0.0.0 PORT=8080 AUTH_MODE=google DATA_BACKEND=firestore LOG_PATH=- PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python", "-m", "saptagiri_mcp.server", "--http"]
