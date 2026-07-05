"""
runtime/api/router.py
---------------------
The Runtime control-plane endpoints.

* ``GET  /runtime``          — a fused status snapshot of the live platform.
* ``POST /runtime/start``    — start the platform (super admin).
* ``POST /runtime/stop``     — gracefully stop the platform (super admin).
* ``POST /runtime/restart``  — stop then start with a fresh wiring (super admin).
* ``GET  /runtime/health``   — a platform-wide health report.

Every handler is a thin adapter: it authenticates the caller, (for mutations)
requires the super-admin role, delegates to the
:class:`~runtime.platform_runtime.PlatformRuntime`, and projects the result onto
a response schema. When the platform is stopped, the read endpoints report a
``running=false`` snapshot rather than failing, so an operator can always see the
current state.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter

from identity_api.dependencies import CurrentUser

from runtime.api.dependencies import RuntimeDep, SuperAdmin
from runtime.api.schemas import HealthReportResponse, RuntimeStatusResponse
from runtime.models import HealthReport, RuntimeStatus
from runtime.platform_runtime import PlatformRuntime

router = APIRouter(prefix="/runtime", tags=["runtime"])


def _empty_health() -> HealthReport:
    """A health report for a stopped platform (nothing to probe)."""
    return HealthReport(checked_at=datetime.now(timezone.utc), components=())


def _status_of(runtime: PlatformRuntime) -> RuntimeStatusResponse:
    """Project the runtime's status, handling the stopped case gracefully."""
    if runtime.is_running:
        return RuntimeStatusResponse.from_domain(runtime.status())
    stopped = RuntimeStatus(
        running=False,
        cameras_total=0,
        cameras_enabled=0,
        jobs_total=0,
        jobs_running=0,
        health=_empty_health(),
    )
    return RuntimeStatusResponse.from_domain(stopped)


@router.get(
    "",
    response_model=RuntimeStatusResponse,
    summary="Runtime status",
    description=(
        "Return a fused snapshot of the live platform: lifecycle flag, camera "
        "and processing-job counts, and the latest health report."
    ),
)
def get_runtime_status(
    user: CurrentUser, runtime: RuntimeDep
) -> RuntimeStatusResponse:
    """Return the platform runtime's status snapshot."""
    return _status_of(runtime)


@router.get(
    "/health",
    response_model=HealthReportResponse,
    summary="Runtime health",
    description=(
        "Return a platform-wide health report probing storage, analytics, "
        "realtime, cameras and processing."
    ),
)
def get_runtime_health(
    user: CurrentUser, runtime: RuntimeDep
) -> HealthReportResponse:
    """Return a fresh platform-wide health report."""
    report = runtime.health() if runtime.is_running else _empty_health()
    return HealthReportResponse.from_domain(report)


@router.post(
    "/start",
    response_model=RuntimeStatusResponse,
    summary="Start the platform",
    description="Start the live platform (idempotent). Requires the super-admin role.",
)
def start_runtime(
    user: SuperAdmin, runtime: RuntimeDep
) -> RuntimeStatusResponse:
    """Start the platform runtime."""
    runtime.start()
    return _status_of(runtime)


@router.post(
    "/stop",
    response_model=RuntimeStatusResponse,
    summary="Stop the platform",
    description=(
        "Gracefully stop the live platform — stop pipelines, flush the event "
        "bus and storage, close the event repository. Requires the super-admin "
        "role."
    ),
)
def stop_runtime(
    user: SuperAdmin, runtime: RuntimeDep
) -> RuntimeStatusResponse:
    """Gracefully stop the platform runtime."""
    runtime.stop()
    return _status_of(runtime)


@router.post(
    "/restart",
    response_model=RuntimeStatusResponse,
    summary="Restart the platform",
    description=(
        "Stop then start the platform with a freshly-wired composition. "
        "Requires the super-admin role."
    ),
)
def restart_runtime(
    user: SuperAdmin, runtime: RuntimeDep
) -> RuntimeStatusResponse:
    """Restart the platform runtime."""
    runtime.restart()
    return _status_of(runtime)


__all__ = ["router"]
