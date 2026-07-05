#!/usr/bin/env sh
# ---------------------------------------------------------------------------
# Backend container entrypoint.
#
# Thin wrapper that execs the given command (usually uvicorn) as PID 1 so
# signals propagate cleanly. It performs NO application logic and NO schema
# changes - migrations run in the dedicated `migrate` one-shot service.
#
# PYTHONPATH is baked into the image so `uvicorn api.app:app` resolves the
# source tree regardless of the working directory (which for stateful services
# is switched to the writable /data volume that holds the SQLite event store).
# ---------------------------------------------------------------------------
set -eu

echo "[entrypoint] starting: $*"
exec "$@"
