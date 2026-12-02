# ExamMitra read-only MCP server (Streamable HTTP at /mcp) for Cloud Run.
FROM python:3.12-slim
WORKDIR /srv
COPY pyproject.toml uv.lock* ./
RUN pip install --no-cache-dir uv && uv export --no-dev --no-emit-project --no-hashes -o req.txt && \
    pip install --no-cache-dir -r req.txt
COPY app ./app
ENV PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python", "-m", "app.server"]
