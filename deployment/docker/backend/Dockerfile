# =============================================================================
# Backend image - SLIM / WEB (production)
# Services: platform (api.app), identity, cameras, zones.
# Multi-stage build: deps compiled in a builder, only the venv + source ship.
# Build context: repository root.
# =============================================================================

# ---- Stage 1: builder -------------------------------------------------------
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Build tooling for psycopg2 / argon2 wheels that may need compilation.
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Isolated virtualenv keeps the runtime layer clean and copyable.
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY deployment/docker/backend/requirements.web.txt /tmp/requirements.txt
RUN pip install --upgrade pip \
    && pip install -r /tmp/requirements.txt

# ---- Stage 2: runtime -------------------------------------------------------
FROM python:3.12-slim AS runtime

# libpq5 is the only runtime lib psycopg2 needs; tini for clean signal handling.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 tini \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home /app --no-create-home app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PATH="/opt/venv/bin:$PATH"

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
# Copy source (the .dockerignore trims caches, venvs, node_modules, weights).
COPY . /app

# Writable data dir for the SQLite event store (stateful services chdir here).
# Normalize CRLF -> LF on shell scripts so they run when checked out on Windows.
RUN sed -i 's/\r$//' /app/deployment/docker/backend/entrypoint.sh \
    && mkdir -p /data && chown -R app:app /app /data \
    && chmod +x /app/deployment/docker/backend/entrypoint.sh

USER app

EXPOSE 8000

# tini as PID 1 -> reaps zombies and forwards signals to uvicorn.
ENTRYPOINT ["/usr/bin/tini", "--", "/app/deployment/docker/backend/entrypoint.sh"]

# Default command is overridden per-service in docker-compose.
CMD ["uvicorn", "api.app:app", "--host", "0.0.0.0", "--port", "8000", \
     "--log-config", "/app/deployment/logging/uvicorn-logging.json"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD ["python", "/app/deployment/docker/backend/healthcheck.py"]
