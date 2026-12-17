# Build context is this folder: gcloud run deploy --source certification_agent
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . ./certification_agent/

ENV PORT=8080
# Without this google-genai calls the Gemini Developer API and needs an API key.
ENV GOOGLE_GENAI_USE_VERTEXAI=1
EXPOSE 8080

# The same image runs the scheduled collector:
#   --command python --args=-m,certification_agent.collector
CMD ["sh", "-c", "uvicorn certification_agent.main_a2a:app --host 0.0.0.0 --port $PORT"]
