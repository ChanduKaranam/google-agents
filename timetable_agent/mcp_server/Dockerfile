# Cloud Run. See DEPLOY_CLOUD_RUN.md. Build context is this folder.
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system app
# --chown: the app user must be able to read the data files.
COPY --chown=app . .
USER app
# Pilot: no sign-in, answers at /mcp. Deploy only as a PRIVATE service (--no-allow-unauthenticated).
ENV HOST=0.0.0.0 PORT=8080 AUTH_MODE=none LOG_PATH=- PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python", "-m", "saptagiri_mcp.server", "--http"]
