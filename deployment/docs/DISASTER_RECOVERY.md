# Disaster Recovery Guide

Backup, restore, and recovery procedures. The **primary** stateful asset is the
PostgreSQL database (identity, tenancy, cameras, zones, processing jobs). The
analytics event store (`events.db`) lives on Docker volumes and is secondary.

## What is backed up

| Asset | Location | Backup mechanism |
|-------|----------|------------------|
| PostgreSQL | `postgres` service / `pgdata` volume | Scheduled `pg_dump` via the `backup` service |
| Event store (SQLite) | `platform_data`, `runtime_data` volumes | Volume snapshot (see below) |
| Configuration | `deployment/.env`, TLS certs | Store in a secrets manager / offline vault |
| Grafana/Prometheus/Loki data | named volumes | Optional; recreatable from provisioning + scrape/log history |

## Automated database backups

The `backup` service runs on a cron schedule (`BACKUP_SCHEDULE`, default daily
02:30), writing compressed custom-format dumps to the `backups` volume and
pruning files older than `BACKUP_RETENTION_DAYS` (default 14). Each dump is
integrity-checked (`pg_restore --list`) and `latest.dump` points to the newest.

### Backup on demand

```bash
cd deployment
docker compose run --rm backup /scripts/backup.sh
```

### Inspect backups

```bash
docker compose run --rm backup sh -c 'ls -lh /backups'
```

### Copy backups off-host (do this!)

A backup on the same host is not disaster recovery. Sync the `backups` volume to
off-site storage regularly, e.g.:

```bash
# stream latest dump to stdout -> S3 / remote
docker compose run --rm backup sh -c 'cat /backups/latest.dump' \
  | aws s3 cp - s3://my-bucket/rip/$(date +%F).dump
```

## Restore procedure (PostgreSQL)

> **Destructive.** `restore.sh` drops and recreates objects. Practice on a
> scratch database first.

```bash
cd deployment
# 1. Ensure Postgres is running and reachable.
docker compose up -d postgres

# 2. Restore the latest dump (or pass a specific file).
FORCE=1 docker compose run --rm backup /scripts/restore.sh /backups/latest.dump

# 3. Bring the application back up.
docker compose up -d
```

To restore into a **fresh** environment, first run migrations to create the
schema baseline, then restore data — or restore the full dump (it contains
schema + data) into an empty database.

## Restore procedure (event store volume)

SQLite volumes are file-based. To recover:

1. Stop the owning service: `docker compose stop platform runtime`.
2. Restore the volume from your snapshot tooling (backup of
   `/var/lib/docker/volumes/rip_platform_data`), or copy a saved `events.db`
   into the volume.
3. Start the services: `docker compose up -d platform runtime`.

## Full-stack recovery (bare metal → running)

1. Provision a host with Docker + Compose.
2. Restore `deployment/` (from git) and `.env` (from your secrets manager).
3. Restore TLS certs to `nginx/certs/`.
4. `docker compose up -d postgres` and wait for healthy.
5. `docker compose run --rm migrate` (schema), then
   `FORCE=1 docker compose run --rm backup /scripts/restore.sh` (data).
6. `docker compose up -d` (all services), then
   `-f docker-compose.monitoring.yml up -d` for monitoring.
7. Verify: `docker compose ps` all healthy; `curl /healthz`; smoke-test login.

## RPO / RTO targets (recommended)

| Metric | Target | Lever |
|--------|--------|-------|
| RPO (data loss window) | ≤ 24h (default) | Increase backup frequency (`BACKUP_SCHEDULE`) / enable WAL archiving. |
| RTO (time to restore) | ≤ 1h single host | Pre-pulled images + off-site dumps + this runbook. |

For tighter RPO, enable PostgreSQL continuous archiving (WAL-G / pgBackRest) or
use a managed database with point-in-time recovery, and replace the logical-dump
schedule with continuous shipping.

## Testing your DR plan

Schedule a quarterly game day:

1. Spin up an isolated host/compose project.
2. Restore the latest off-site dump.
3. Run the smoke tests (login, read a dashboard, list cameras).
4. Record actual RTO and fix any gaps in this runbook.
