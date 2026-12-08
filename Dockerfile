# Image for the object counter API, served by gunicorn. Used by compose.yaml.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY counter ./counter

# Run as an unprivileged user; it owns /app only so debug images (DEBUG=true) can be written to tmp/debug.
RUN useradd --create-home --uid 10001 app && chown app /app
USER app

EXPOSE 5000

# gunicorn instead of Flask's development server. Each worker builds its own app (no --preload), so
# MongoDB clients and PostgreSQL pools are never shared across fork(). --timeout is above TFS_TIMEOUT.
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "--threads", "4", "--timeout", "60", \
     "--access-logfile", "-", "counter.entrypoints.webapp:create_app()"]
