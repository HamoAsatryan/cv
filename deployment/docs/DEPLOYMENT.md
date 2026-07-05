# Deployment Guide

How to build, configure, and run the Retail Intelligence Platform with Docker
Compose.

## 1. Prerequisites

- Docker Engine 24+ and the Docker Compose v2 plugin
- ~6 GB free disk (the CV image with torch is large)
- A host with at least 4 vCPU / 8 GB RAM for the full stack + monitoring

Verify:

```bash
docker --version
docker compose version
```

## 2. Configure environment

All configuration is via a single `deployment/.env` file (git-ignored). Start
from a template:

```bash
cd deployment
cp .env.production.example .env     # or .env.development.example
```

Required secrets (generate strong values):

```bash
openssl rand -hex 32        # RIP_IDENTITY_JWT_SECRET (min 16 chars)
openssl rand -base64 24     # POSTGRES_PASSWORD, REDIS_PASSWORD, GRAFANA_ADMIN_PASSWORD
```

Keep `POSTGRES_PASSWORD` and the password embedded in
`RIP_IDENTITY_DATABASE_URL` **in sync**. `PUBLIC_URL` must match the origin the
browser uses (it is baked into the frontend bundle at build time).

## 3. Build & start

```bash
# Base stack
docker compose up -d --build

# Base + monitoring
docker compose -f docker-compose.yml -f docker-compose.monitoring.yml up -d --build
```

Startup order is enforced automatically:

1. `postgres` becomes healthy (`pg_isready`).
2. `migrate` runs `alembic upgrade head` and exits successfully.
3. Backend services start; each fills any non-Alembic tables (`zones`,
   `processing_jobs`) via the app's built-in `create_schema` on first boot.
4. `nginx` starts once all backends are up.

## 4. Verify

```bash
docker compose ps                          # all services "healthy"
curl -fsS http://localhost:8080/healthz    # edge -> "ok"
curl -fsS http://localhost:8080/api/platform/live      # platform liveness
curl -fsS http://localhost:8080/api/platform/ready     # platform readiness
curl -fsS http://localhost:8080/api/identity/openapi.json | head -c 80
```

Open the app at `http://localhost:${NGINX_HTTP_PORT}`.

## 5. Service map

| Service | Image | Command | Health |
|---------|-------|---------|--------|
| `platform` | `rip-backend-web` | `uvicorn api.app:app` | `/live`, `/ready` |
| `identity` | `rip-backend-web` | `uvicorn identity_api.app:app` | `/openapi.json` |
| `cameras` | `rip-backend-web` | `uvicorn cameras.api.app:app` | `/openapi.json` |
| `zones` | `rip-backend-web` | `uvicorn zones.api.app:app` | `/openapi.json` |
| `processing` | `rip-backend-full` | `uvicorn processing.api.app:app` | `/openapi.json` |
| `runtime` | `rip-backend-full` | `uvicorn --factory runtime.api.factory:create_runtime_app` | `/openapi.json` |
| `frontend` | `rip-frontend` | nginx static SPA | `GET /` |
| `nginx` | `rip-nginx` | reverse proxy | `/healthz` |
| `postgres` | `postgres:16-alpine` | — | `pg_isready` |
| `redis` | `redis:7-alpine` | — | `redis-cli ping` |
| `backup` | `rip-backup` | cron `pg_dump` | — |

## 6. Enable HTTPS

1. Put `fullchain.pem` + `privkey.pem` in `deployment/nginx/certs/`.
2. `cp nginx/tls/tls.conf.example nginx/conf.d/tls.conf`.
3. Set `NGINX_HTTPS_PORT=443` (and `PUBLIC_URL=https://…`) in `.env`.
4. Rebuild the frontend (URLs are baked) and recreate the edge:
   `docker compose up -d --build frontend nginx`.

For Let's Encrypt, terminate TLS here or front the stack with a certbot/Traefik
sidecar and point it at the edge.

## 7. Common operations

```bash
docker compose logs -f platform            # tail one service (JSON logs)
docker compose restart nginx               # recreate a service
docker compose pull && docker compose up -d  # rolling update to newer images
docker compose down                        # stop (keep volumes)
docker compose down -v                     # stop and DELETE data volumes
```

## 8. Updating the application

Because the backend is frozen, updates are typically image rebuilds:

```bash
git pull
docker compose build
docker compose up -d
```

New Alembic revisions (if ever added upstream) are applied automatically by the
`migrate` service on the next `up`.

## 9. Troubleshooting

| Symptom | Cause / fix |
|---------|-------------|
| `migrate` exits non-zero | Postgres not reachable or bad `RIP_IDENTITY_DATABASE_URL`; check the password matches `POSTGRES_PASSWORD`. |
| Backend restart loop | Missing/short `RIP_IDENTITY_JWT_SECRET` (min 16 chars). |
| `nginx` won't start | An upstream service container doesn't exist yet; ensure all backends are defined/started (base file handles this via `depends_on`). |
| Frontend calls the wrong host | `PUBLIC_URL` was wrong at **build** time; rebuild `frontend`. |
| `env: 'sh\r'` | Shell scripts checked out with CRLF; `.gitattributes` enforces LF and the Dockerfiles strip CR as a safety net. |
