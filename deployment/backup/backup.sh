#!/usr/bin/env sh
# ---------------------------------------------------------------------------
# PostgreSQL logical backup.
# Creates a compressed custom-format dump (pg_dump -Fc) and prunes dumps older
# than BACKUP_RETENTION_DAYS. Designed to run on a schedule (see entrypoint.sh)
# or ad hoc:  docker compose run --rm backup /scripts/backup.sh
# ---------------------------------------------------------------------------
set -eu

BACKUP_DIR="${BACKUP_DIR:-/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUTFILE="${BACKUP_DIR}/rip-${POSTGRES_DB}-${STAMP}.dump"

mkdir -p "${BACKUP_DIR}"

echo "[backup] $(date -Iseconds) dumping ${POSTGRES_DB} -> ${OUTFILE}"
export PGPASSWORD="${POSTGRES_PASSWORD}"

pg_dump \
  --host="${POSTGRES_HOST}" \
  --port="${POSTGRES_PORT:-5432}" \
  --username="${POSTGRES_USER}" \
  --dbname="${POSTGRES_DB}" \
  --format=custom \
  --compress=9 \
  --file="${OUTFILE}"

# Integrity: list the archive TOC; a corrupt dump fails here.
pg_restore --list "${OUTFILE}" > /dev/null
echo "[backup] verified ${OUTFILE} ($(du -h "${OUTFILE}" | cut -f1))"

# Retention: delete dumps older than N days.
echo "[backup] pruning dumps older than ${RETENTION_DAYS} day(s)"
find "${BACKUP_DIR}" -name "rip-*.dump" -type f -mtime "+${RETENTION_DAYS}" -print -delete || true

# Maintain a stable pointer to the most recent good dump.
ln -sf "${OUTFILE}" "${BACKUP_DIR}/latest.dump"
echo "[backup] done"
