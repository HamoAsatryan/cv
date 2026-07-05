# =============================================================================
# Backup image: PostgreSQL client tools + BusyBox cron for scheduled dumps.
# Build context: deployment/backup/
# =============================================================================
FROM postgres:16-alpine

# postgres:16-alpine already ships pg_dump / pg_restore / psql and BusyBox cron.
COPY backup.sh /scripts/backup.sh
COPY restore.sh /scripts/restore.sh
COPY entrypoint.sh /scripts/entrypoint.sh
RUN sed -i 's/\r$//' /scripts/*.sh && chmod +x /scripts/*.sh

VOLUME ["/backups"]

ENTRYPOINT ["/scripts/entrypoint.sh"]
