#!/usr/bin/env sh
# ---------------------------------------------------------------------------
# PostgreSQL restore from a pg_dump custom-format archive.
#
# Usage:
#   docker compose run --rm backup /scripts/restore.sh [/backups/<file>.dump]
#
# Defaults to /backups/latest.dump. DESTRUCTIVE: --clean drops existing objects
# before recreating them. Requires an explicit confirmation unless FORCE=1.
# ---------------------------------------------------------------------------
set -eu

BACKUP_DIR="${BACKUP_DIR:-/backups}"
INFILE="${1:-${BACKUP_DIR}/latest.dump}"

if [ ! -f "${INFILE}" ]; then
  echo "[restore] ERROR: dump not found: ${INFILE}" >&2
  exit 1
fi

if [ "${FORCE:-0}" != "1" ]; then
  printf "[restore] This will OVERWRITE database '%s' on %s from %s.\n" \
    "${POSTGRES_DB}" "${POSTGRES_HOST}" "${INFILE}"
  printf "[restore] Re-run with FORCE=1 to proceed.\n"
  exit 2
fi

echo "[restore] $(date -Iseconds) restoring ${INFILE} -> ${POSTGRES_DB}"
export PGPASSWORD="${POSTGRES_PASSWORD}"

pg_restore \
  --host="${POSTGRES_HOST}" \
  --port="${POSTGRES_PORT:-5432}" \
  --username="${POSTGRES_USER}" \
  --dbname="${POSTGRES_DB}" \
  --clean \
  --if-exists \
  --no-owner \
  --no-privileges \
  "${INFILE}"

echo "[restore] done"
