# Scaling Guide

How to scale the platform from a single host to a resilient, higher-throughput
deployment — without touching frozen application code.

## Scaling profile of each component

| Component | Stateless? | Scale strategy |
|-----------|-----------|----------------|
| `platform` (read-only analytics) | Reads SQLite event store on a volume | Vertical; or one replica per event-store volume. |
| `identity`, `cameras`, `zones` | Yes (state in Postgres) | **Horizontal** — replicate freely behind the edge. |
| `processing`, `runtime` | Stateful (jobs, live supervisors) | Vertical first; horizontal needs work partitioning (see below). |
| `frontend` | Yes (static) | Horizontal, trivial. |
| `nginx` edge | Yes | Horizontal behind an L4 LB. |
| `postgres` | Stateful | Vertical + read replicas; managed service in cloud. |
| `redis` | Stateful | Vertical; Sentinel/Cluster for HA. |

## Horizontal scaling of stateless APIs (Compose)

The nginx `upstream` blocks can hold multiple backends. To scale, run replicas
and list them (or move to DNS-based discovery / Swarm/K8s which load-balance a
service name automatically):

```bash
docker compose up -d --scale identity=3 --scale cameras=2
```

With Swarm/Kubernetes the service DNS name (`identity`) resolves to all
replicas and the platform balances automatically — no nginx edits needed.

## Vertical scaling

Give CV-heavy services more CPU/RAM (and GPU if the CV stack is built for it):

```yaml
services:
  runtime:
    deploy:
      resources:
        limits: { cpus: "4.0", memory: 4g }
```

## Database scaling

- Move PostgreSQL to a managed service (RDS/Cloud SQL) and point
  `RIP_IDENTITY_DATABASE_URL` at it. Remove the in-stack `postgres` service.
- Add **read replicas** for reporting load; keep writes on the primary.
- Tune `max_connections` and add PgBouncer if the API replica count grows large
  (each uvicorn worker holds a connection pool).

## Caching with Redis

Redis is already provisioned. Natural future uses (application-layer, not part of
this infra change): session/token blocklists, analytics query caching, and a
task broker for processing jobs. The nginx edge also micro-caches read-only
Platform API GETs (10s) to absorb dashboard bursts.

## nginx tuning

- Raise `worker_connections` and enable `worker_processes auto;` for high RPS.
- Extend the Platform micro-cache TTL for heavier read traffic (trade freshness).
- Enable HTTP/2 (already on in the TLS template) and consider Brotli via a
  Brotli-enabled nginx build.

## From Compose to an orchestrator

When one host is not enough:

1. **Docker Swarm** — reuse these compose files (`docker stack deploy`), gaining
   rolling updates, secrets, and service-name load balancing.
2. **Kubernetes** — the images are 12-factor and probe-ready:
   - `/live` → liveness probe, `/ready` → readiness probe (platform); use
     `/openapi.json` for the others.
   - Run `migrate` as a `Job`/init-container.
   - Mount secrets from `Secret` objects; use a `Deployment` per API,
     `StatefulSet` for Postgres/Redis (or managed equivalents), and an
     `Ingress` in place of the nginx edge.

## Capacity signals to watch (Grafana)

- Black-box `probe_duration_seconds` rising → API saturation → scale that API.
- cAdvisor container CPU near the limit → vertical bump or more replicas.
- `pg_stat_activity` / connection saturation → PgBouncer or bigger DB.
- nginx `requests/sec` vs upstream latency → edge or backend bottleneck.
