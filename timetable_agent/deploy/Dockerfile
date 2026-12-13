# Built by deploy/deploy.sh from a clean staging folder holding only these files and the timetable_builder package.
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY timetable_builder ./timetable_builder
COPY main.py .
ENV PYTHONUNBUFFERED=1
CMD exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080}
