# Production Guide

Hardening, security, and operational practices for running the platform in
production.

## Security model

### Container hardening (applied in `docker-compose.yml`)

- **Non-root**: backend images run as UID/GID `10001` (`app`); nginx images use
  the unprivileged variant (UID `101`).
- **Read-only root filesystem**: `read_only: true` on all app/edge/frontend
  services. Writable paths are explicit `tmpfs` mounts (`/tmp`,
  `/var/cache/nginx`) or named volumes (`/data` for the SQLite event store).
- **Dropped capabilities**: `cap_drop: [ALL]`.
- **No privilege escalation**: `security_opt: ["no-new-privileges:true"]`.
- **Minimal images**: multi-stage builds on `python:3.12-slim`; only runtime
  libraries (`libpq5`, and for CV `libgl1`/`libglib2.0-0`) are installed.
- **Network isolation**: Postgres and Redis publish **no** host ports; only the
  nginx edge is reachable from outside the compose network.

### Edge security headers (`nginx/snippets/security-headers.conf`)

`Content-Security-Policy`, `Strict-Transport-Security`, `X-Content-Type-Options`,
`X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`. Tune the CSP
`connect-src`/`img-src` for your map-tile / CDN hosts.

### Secrets management

The templates use a `.env` file for convenience. For production choose one of:

1. **Docker/Swarm secrets** or **Kubernetes secrets** mounted as files, then
   reference them from env at container start.
2. An external manager (Vault, AWS/GCP Secrets Manager, SOPS) that renders
   `.env` at deploy time.

Never commit `.env`. It is git-ignored here. Rotate `RIP_IDENTITY_JWT_SECRET`,
DB, and Redis passwords on a schedule; rotating the JWT secret invalidates
outstanding tokens (users re-authenticate).

## Application configuration reference

| Variable | Required | Notes |
|----------|----------|-------|
| `RIP_IDENTITY_JWT_SECRET` | Yes | ≥16 chars; shared by **all** auth services. |
| `RIP_IDENTITY_DATABASE_URL` | Yes (prod) | `postgresql+psycopg2://…`; shared identity/tenancy DB. |
| `RIP_IDENTITY_JWT_ALGORITHM` | No | Default `HS256`. |
| `RIP_IDENTITY_ACCESS_TTL` / `REFRESH_TTL` | No | Token lifetimes (seconds). |
| `RIP_*_API_ENABLE_CORS` | No | Keep `false` behind the single-origin edge. |

The analytics **event store** is SQLite (`events.db`) held on the
`platform_data` / `runtime_data` volumes (the storage layer is frozen). Keep
these volumes on durable storage and include them in backups if event history
matters. The identity/tenancy data lives in PostgreSQL and is the primary
backup target.

## Resource limits

Add limits per service for predictable scheduling, e.g.:

```yaml
services:
  runtime:
    deploy:
      resources:
        limits: { cpus: "2.0", memory: 2g }
        reservations: { cpus: "0.5", memory: 512m }
```

(Compose honors `deploy.resources` with `docker compose --compatibility` or on
Swarm/K8s.)

## Health & probes

- **Liveness** (`/live`, platform): process up — never gates on dependencies, so
  a downstream blip won't cause restart loops.
- **Readiness** (`/ready`, platform): 200 only when the platform is running and
  core components are available; 503 otherwise. Use it to gate load-balancer
  traffic.
- Other services use `/openapi.json` as a lightweight liveness signal (they
  expose only authenticated business endpoints).
- Container `HEALTHCHECK`s drive `docker compose ps` health and orchestrator
  restart decisions.

## Observability

- **Metrics**: Prometheus scrapes cAdvisor (per-container CPU/mem/net — i.e.
  camera/processing/runtime/system signals), node-exporter (host), postgres- and
  redis-exporters, the nginx stub-status exporter, and black-box HTTP probes of
  every service endpoint (up/latency). Grafana auto-provisions the *Platform
  Overview* and *Logs* dashboards.
- **Logs**: uvicorn emits structured JSON (`logging/uvicorn-logging.json`).
  Promtail discovers containers via the Docker API and ships logs to Loki;
  explore them in Grafana. Docker's `json-file` driver rotates logs
  (`max-size=10m`, `max-file=5`).
- **Alerts**: baseline rules in `monitoring/prometheus/alerts.yml`
  (`ServiceDown`, `PostgresDown`, `RedisDown`, host CPU/mem, restart loops).
  Wire Alertmanager for routing to Slack/PagerDuty/email.

## Rolling updates & zero-downtime

For a single host, `docker compose up -d` recreates changed services in place
(brief per-service downtime). For true zero-downtime, run behind a second
edge/load balancer or migrate to Swarm/Kubernetes with rolling update policies
(see `SCALING.md`).

## Pre-flight checklist

- [ ] All `REPLACE_WITH_*` secrets replaced with strong values
- [ ] `PUBLIC_URL` set to the real HTTPS origin; frontend rebuilt
- [ ] TLS certs installed and `tls.conf` enabled; HTTP→HTTPS redirect on
- [ ] `POSTGRES_PASSWORD` matches `RIP_IDENTITY_DATABASE_URL`
- [ ] Backups verified (run `restore.sh` into a scratch DB — see `DISASTER_RECOVERY.md`)
- [ ] Monitoring up; dashboards show all services green
- [ ] Log rotation confirmed; retention acceptable
- [ ] Resource limits set for CV-heavy services (`processing`, `runtime`)
