#!/usr/bin/env sh
# ---------------------------------------------------------------------------
# Backup service entrypoint: installs a crontab from BACKUP_SCHEDULE and runs
# BusyBox crond in the foreground. Environment is exported to the cron job via
# a sourced file (cron runs with a minimal environment otherwise).
# ---------------------------------------------------------------------------
set -eu

SCHEDULE="${BACKUP_SCHEDULE:-30 2 * * *}"

# Persist the runtime environment so the scheduled job can read DB credentials.
# Quote values so entries with spaces (e.g. BACKUP_SCHEDULE="30 2 * * *") stay
# a single assignment when the file is sourced.
printenv | grep -E '^(POSTGRES_|BACKUP_)' | sed 's/=\(.*\)$/="\1"/; s/^/export /' > /scripts/env.sh

CRON_DIR=/etc/crontabs
mkdir -p "${CRON_DIR}"
echo "${SCHEDULE} . /scripts/env.sh && /scripts/backup.sh >> /backups/backup.log 2>&1" > "${CRON_DIR}/root"

echo "[backup] scheduled: '${SCHEDULE}' (retention ${BACKUP_RETENTION_DAYS:-14}d)"
echo "[backup] running an initial backup on startup..."
. /scripts/env.sh && /scripts/backup.sh >> /backups/backup.log 2>&1 || echo "[backup] initial backup failed (DB not ready?); cron will retry"

echo "[backup] starting crond (foreground)"
exec crond -f -l 8
