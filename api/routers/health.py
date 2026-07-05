"""
api/routers/health.py
---------------------
The health probes: ``GET /health``, ``GET /live``, and ``GET /ready``.

Health is *inferred* from the platform's public surface. When the dashboard is
wired (the common case) a single, minimal snapshot yields both the storage and
analytics component statuses the platform already computes — no subsystem
internals are touched. When the dashboard is disabled, the endpoint falls back
to the repository's public liveness probe and a cheap analytics read, again via
the platform's public accessors only.

Probe semantics (Kubernetes-style, with correct HTTP status codes):

* ``/live`` — **liveness**: is the process up and serving? Inspects no
  subsystem, so a downstream outage never triggers a restart loop. Always
  ``200``.
* ``/ready`` — **readiness**: can the API serve traffic right now? ``200`` when
  the platform is running and no core component is unavailable, else ``503`` so
  an orchestrator gates traffic off this instance.
* ``/health`` — **detailed health**: the aggregate plus per-component
  breakdown, in the body. ``200`` when the aggregate is healthy or degraded,
  ``503`` when it is unavailable.
"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from composition import PlatformLifecycleError, RetailIntelligencePlatform
from dashboard import ComponentStatus, DashboardSection

from api.config import API_VERSION, PLATFORM_VERSION
from api.dependencies import STATE_PLATFORM, SettingsDep, UptimeDep
from api.schemas.health import (
    ComponentHealth,
    HealthSchema,
    LivenessSchema,
    OverallHealth,
    ReadinessSchema,
)

router = APIRouter(tags=["health"])

_STATUS_MAP: dict[ComponentStatus, ComponentHealth] = {
    ComponentStatus.OPERATIONAL: ComponentHealth.HEALTHY,
    ComponentStatus.DEGRADED: ComponentHealth.DEGRADED,
    ComponentStatus.UNAVAILABLE: ComponentHealth.UNAVAILABLE,
}


def _running_platform(request: Request) -> RetailIntelligencePlatform | None:
    """Return the running platform, or ``None`` if absent / not running."""
    platform = getattr(request.app.state, STATE_PLATFORM, None)
    if isinstance(platform, RetailIntelligencePlatform) and platform.is_running:
        return platform
    return None


def _derive_component_health(
    platform: RetailIntelligencePlatform,
) -> tuple[ComponentHealth, ComponentHealth]:
    """
    Return ``(storage, analytics)`` health via the platform's public surface.

    Prefers the dashboard's already-computed component statuses; falls back to
    the repository's liveness probe and a cheap conversion read when the
    dashboard is disabled.
    """
    try:
        snapshot = platform.dashboard.snapshot(
            sections=[DashboardSection.CONVERSION]
        )
    except PlatformLifecycleError:
        return _derive_without_dashboard(platform)
    return (
        _STATUS_MAP[snapshot.storage_status],
        _STATUS_MAP[snapshot.analytics_status],
    )


def _derive_without_dashboard(
    platform: RetailIntelligencePlatform,
) -> tuple[ComponentHealth, ComponentHealth]:
    """Fallback health derivation when the dashboard subsystem is disabled."""
    toggles = platform.config.toggles

    storage = ComponentHealth.DISABLED
    if toggles.storage:
        try:
            status = platform.repository.health_check()
            storage = (
                ComponentHealth.HEALTHY
                if status.value == "healthy"
                else ComponentHealth.UNAVAILABLE
            )
        except Exception:  # noqa: BLE001 - a failed probe means "unavailable"
            storage = ComponentHealth.UNAVAILABLE

    analytics = ComponentHealth.DISABLED
    if toggles.analytics:
        try:
            platform.analytics.conversion.conversion_rate()
            analytics = ComponentHealth.HEALTHY
        except Exception:  # noqa: BLE001 - a failed read means "unavailable"
            analytics = ComponentHealth.UNAVAILABLE

    return storage, analytics


def _aggregate(*components: ComponentHealth) -> OverallHealth:
    """Combine component healths into the aggregate (worst wins; DISABLED ignored)."""
    if any(c is ComponentHealth.UNAVAILABLE for c in components):
        return OverallHealth.UNAVAILABLE
    if any(c is ComponentHealth.DEGRADED for c in components):
        return OverallHealth.DEGRADED
    return OverallHealth.HEALTHY


@router.get(
    "/health",
    response_model=HealthSchema,
    summary="Component health (detailed)",
    description=(
        "Report the API version, uptime, and the inferred health of the "
        "storage and analytics subsystems. Returns 200 when the aggregate "
        "`status` is healthy or degraded, and 503 when it is unavailable."
    ),
)
def get_health(
    request: Request, response: Response, settings: SettingsDep, uptime: UptimeDep
) -> HealthSchema:
    """Return the platform's inferred health as a :class:`HealthSchema`."""
    platform = _running_platform(request)
    if platform is None:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthSchema(
            status=OverallHealth.UNAVAILABLE,
            version=settings.version,
            api_version=API_VERSION,
            platform_version=PLATFORM_VERSION,
            uptime_seconds=uptime,
            platform_running=False,
            storage=ComponentHealth.UNAVAILABLE,
            analytics=ComponentHealth.UNAVAILABLE,
        )

    storage, analytics = _derive_component_health(platform)
    aggregate = _aggregate(storage, analytics)
    if aggregate is OverallHealth.UNAVAILABLE:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthSchema(
        status=aggregate,
        version=settings.version,
        api_version=API_VERSION,
        platform_version=PLATFORM_VERSION,
        uptime_seconds=uptime,
        platform_running=True,
        storage=storage,
        analytics=analytics,
    )


@router.get(
    "/live",
    response_model=LivenessSchema,
    summary="Liveness probe",
    description=(
        "Report only that the process is up and serving. Inspects no "
        "subsystem, so a downstream outage never triggers a restart. Always "
        "returns 200."
    ),
)
def get_live(uptime: UptimeDep) -> LivenessSchema:
    """Return a minimal liveness confirmation (always 200)."""
    return LivenessSchema(status="alive", uptime_seconds=uptime)


@router.get(
    "/ready",
    response_model=ReadinessSchema,
    summary="Readiness probe",
    description=(
        "Report whether the API can serve traffic right now: the platform is "
        "running and no core component is unavailable. Returns 200 when ready "
        "and 503 when not, so an orchestrator can gate traffic."
    ),
)
def get_ready(request: Request, response: Response) -> ReadinessSchema:
    """Return readiness, with a 503 status code when not ready."""
    platform = _running_platform(request)
    if platform is None:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessSchema(
            ready=False,
            platform_running=False,
            storage=ComponentHealth.UNAVAILABLE,
            analytics=ComponentHealth.UNAVAILABLE,
        )

    storage, analytics = _derive_component_health(platform)
    # A component that is intentionally DISABLED does not block readiness; only
    # an UNAVAILABLE (failed) core component does.
    ready = (
        storage is not ComponentHealth.UNAVAILABLE
        and analytics is not ComponentHealth.UNAVAILABLE
    )
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessSchema(
        ready=ready,
        platform_running=True,
        storage=storage,
        analytics=analytics,
    )


__all__ = ["router"]
