# syntax=docker/dockerfile:1

FROM python:3.12-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN groupadd --system --gid 1001 scholartube \
    && useradd --system --uid 1001 --gid scholartube --home-dir /app --no-create-home scholartube \
    && mkdir -p /app/data \
    && chown scholartube:scholartube /app/data

COPY requirements.txt ./
RUN pip install --requirement requirements.txt

COPY --chown=scholartube:scholartube app ./app
COPY --chown=scholartube:scholartube migrations ./migrations
COPY --chown=scholartube:scholartube scripts ./scripts
COPY --chown=scholartube:scholartube alembic.ini pyproject.toml docker-entrypoint.sh ./
RUN chmod 0555 docker-entrypoint.sh

FROM base AS test
COPY requirements-dev.txt ./
RUN pip install --requirement requirements-dev.txt
COPY --chown=scholartube:scholartube tests ./tests
USER scholartube
ENV SQLITE_PATH=/tmp/scholartube-test.db
CMD ["python", "-m", "pytest"]

FROM base AS runtime
# Production unless overridden. SQLite (used when no PostgreSQL is configured) lives in the
# writable /app/data volume. Uvicorn trusts X-Forwarded-For only from FORWARDED_ALLOW_IPS:
# set it to your reverse proxy's address so rate limits see real client IPs.
ENV ENVIRONMENT=production \
    SQLITE_PATH=/app/data/scholartube.db \
    FORWARDED_ALLOW_IPS=127.0.0.1
VOLUME ["/app/data"]
USER scholartube

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" || exit 1

ENTRYPOINT ["./docker-entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers"]
