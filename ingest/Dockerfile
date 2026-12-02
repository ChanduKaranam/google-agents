# ExamMitra ingest job: reload Firestore from the bucket's raw/ files.
FROM python:3.12-slim
WORKDIR /srv
COPY pyproject.toml uv.lock* ./
RUN pip install --no-cache-dir uv && uv export --no-dev --no-emit-project --no-hashes -o req.txt && \
    pip install --no-cache-dir -r req.txt
COPY exammitra_ingest ./exammitra_ingest
COPY job_entry.py ./
ENV PYTHONUNBUFFERED=1
CMD ["python", "job_entry.py"]
