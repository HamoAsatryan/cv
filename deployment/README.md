# Retail Intelligence Platform — Deployment

Production infrastructure for the Retail Intelligence Platform. This directory
is **pure infrastructure**: Docker images, compose stacks, an nginx edge,
monitoring, logging, backups, and CI. It changes **no application code**.

> The frozen application (backend APIs, analytics, business logic,
> recommendations, CV runtime, frontend) is consumed as-is. The only additions
> are a PostgreSQL driver and JSON-logging formatter, installed **inside the
> images** — the repo's `requirements.txt` is untouched.

## Contents

| Path | Purpose |
|------|---------|
| `docker-compose.yml` | Production base stack (edge + APIs + Postgres + Redis + backups) |
| `docker-compose.dev.yml` | Dev overlay (hot reload, bind mounts, Vite dev server) |
| `docker-compose.monitoring.yml` | Prometheus, Grafana, Loki, Promtail, exporters |
| `.env.example` / `.env.production.example` / `.env.development.example` | Environment templates |
| `docker/backend/` | Backend Dockerfiles (web slim, full CV, dev) + healthcheck |
| `docker/frontend/` | Frontend Dockerfiles (prod nginx, dev vite) |
| `docker/nginx/` | Edge image |
| `docker/backup/` | Backup image |
| `nginx/` | Reverse-proxy config (gzip, cache, security headers, TLS template) |
| `logging/` | uvicorn JSON log config, Loki + Promtail configs |
| `monitoring/` | Prometheus config/alerts, blackbox, Grafana provisioning + dashboards |
| `backup/` | `backup.sh`, `restore.sh`, cron entrypoint |
| `docs/` | Deployment, Production, Scaling, Disaster Recovery guides |

## Quick start (production)

```bash
cd deployment
cp .env.production.example .env      # then edit every REPLACE_WITH_* secret
docker compose up -d --build
# with monitoring:
docker compose -f docker-compose.yml -f docker-compose.monitoring.yml up -d --build
```

App: `http://localhost:${NGINX_HTTP_PORT}` · Grafana: `http://localhost:3000`

## Quick start (development)

```bash
cd deployment
cp .env.development.example .env
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build
# App (Vite HMR): http://localhost:5173   APIs via edge: http://localhost:8080/api/<service>/
```

See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) for the full walkthrough.

## Architecture at a glance

```
                       ┌────────────────────────── nginx edge (:80/:443) ──────────────────────────┐
  browser ── HTTPS ──▶ │  /            → frontend (SPA static)                                       │
                       │  /api/identity/   → identity   :8000   /api/platform/  → platform :8000     │
                       │  /api/cameras/    → cameras    :8000   /api/zones/     → zones    :8000     │
                       │  /api/processing/ → processing :8000   /api/runtime/   → runtime  :8000     │
                       └───────────────┬───────────────────────────────────────────────────────────┘
                                       │ (internal network only)
                          ┌────────────┴───────────┐
                          ▼                         ▼
                    PostgreSQL 16              Redis 7
              (identity/tenancy/cameras/    (provisioned cache/broker)
               zones/processing_jobs)
```

Every backend service listens on container port **8000**. The edge is the only
component that publishes ports to the host.
