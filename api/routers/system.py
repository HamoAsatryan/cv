"""
api/routers/system.py
---------------------
The System endpoints: ``/system/info`` (static build description) and
``/system/status`` (live lifecycle state).

Both project the platform's *public* configuration and running flag onto JSON,
read through :class:`~composition.RetailIntelligencePlatform`'s public accessors.
No subsystem internals are inspected.
"""

from __future__ import annotations

from composition import RetailIntelligencePlatform
from fastapi import APIRouter

from api.config import API_VERSION, PLATFORM_VERSION
from api.dependencies import PlatformDep, SettingsDep, UptimeDep
from api.schemas.system import (
    SubsystemToggleSchema,
    SystemInfoSchema,
    SystemStatusSchema,
)

router = APIRouter(prefix="/system", tags=["system"])


def _toggles(platform: RetailIntelligencePlatform) -> SubsystemToggleSchema:
    """Project the platform's subsystem toggles onto their wire schema."""
    toggles = platform.config.toggles
    return SubsystemToggleSchema(
        storage=toggles.storage,
        analytics=toggles.analytics,
        realtime=toggles.realtime,
        dashboard=toggles.dashboard,
        business=toggles.business,
        recommendation=toggles.recommendation,
    )


@router.get(
    "/info",
    response_model=SystemInfoSchema,
    summary="Static API and platform build info",
)
def get_system_info(
    platform: PlatformDep, settings: SettingsDep
) -> SystemInfoSchema:
    """Return the static API + platform build description."""
    return SystemInfoSchema(
        name=settings.title,
        description=settings.description,
        api_version=API_VERSION,
        platform_version=PLATFORM_VERSION,
        subsystems=_toggles(platform),
    )


@router.get(
    "/status",
    response_model=SystemStatusSchema,
    summary="Live platform lifecycle status",
)
def get_system_status(
    platform: PlatformDep, uptime: UptimeDep
) -> SystemStatusSchema:
    """Return the platform's live lifecycle status."""
    return SystemStatusSchema(
        platform_running=platform.is_running,
        uptime_seconds=uptime,
        subsystems=_toggles(platform),
    )


__all__ = ["router"]
