# syntax=docker/dockerfile:1
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv

# Dependencies first, so this layer is cached until requirements.txt changes.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app

# Run as an unprivileged user. /data holds the SQLite file when no external database is set.
RUN useradd --create-home --uid 10001 appuser \
    && mkdir /data \
    && chown appuser /data
USER appuser

# Defaults suit a quick single-container demo: a SQLite database on the /data volume.
# For real use, set DATABASE_URL to PostgreSQL (see docker-compose.yml and docs/DEPLOYMENT.md).
ENV PORT=8000 \
    DATABASE_URL=sqlite:////data/stockroom.db
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request as u; u.urlopen('http://127.0.0.1:%s/api/health' % os.environ.get('PORT', '8000'), timeout=4)"

# $PORT is honoured because most hosting platforms (Render, Railway, Fly.io, ...) inject it.
# One worker: tables are created at startup, and several workers could race to do that.
# Scale out by running more containers once the schema exists.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
