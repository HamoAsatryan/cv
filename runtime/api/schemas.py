"""
runtime/api/schemas.py
----------------------
Response schemas for the Runtime control-plane API.

Thin, immutable Pydantic projections of the Runtime layer's value objects
(:mod:`runtime.models`). They add no behaviour beyond ``from_domain`` mappers, so
the domain value objects never leak framework concerns and the wire contract
stays decoupled from the internal model.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from runtime.models import ComponentHealth, HealthReport, RuntimeStatus


class ComponentHealthResponse(BaseModel):
    """One supervised component's health."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(description="Component identifier.")
    status: str = Field(description="healthy | degraded | unhealthy | unknown.")
    detail: str = Field(description="Human-readable explanation.")
    checked_at: datetime = Field(description="UTC time the component was probed.")

    @classmethod
    def from_domain(cls, health: ComponentHealth) -> "ComponentHealthResponse":
        """Project a :class:`~runtime.models.ComponentHealth`."""
        return cls(
            name=health.name,
            status=health.status.value,
            detail=health.detail,
            checked_at=health.checked_at,
        )


class HealthReportResponse(BaseModel):
    """The fused health of every supervised component."""

    model_config = ConfigDict(frozen=True)

    overall: str = Field(description="Worst component status (the roll-up).")
    checked_at: datetime = Field(description="UTC time the report was assembled.")
    components: list[ComponentHealthResponse] = Field(
        description="Per-component health, in a stable order."
    )

    @classmethod
    def from_domain(cls, report: HealthReport) -> "HealthReportResponse":
        """Project a :class:`~runtime.models.HealthReport`."""
        return cls(
            overall=report.overall.value,
            checked_at=report.checked_at,
            components=[
                ComponentHealthResponse.from_domain(component)
                for component in report.components
            ],
        )


class RuntimeStatusResponse(BaseModel):
    """A top-level snapshot of the running platform."""

    model_config = ConfigDict(frozen=True)

    running: bool = Field(description="Whether the runtime is live.")
    cameras_total: int = Field(description="Cameras across every project.")
    cameras_enabled: int = Field(description="Administratively-enabled cameras.")
    jobs_total: int = Field(description="Processing jobs across every project.")
    jobs_running: int = Field(description="Jobs with a live run right now.")
    health: HealthReportResponse = Field(description="Latest health report.")

    @classmethod
    def from_domain(cls, status: RuntimeStatus) -> "RuntimeStatusResponse":
        """Project a :class:`~runtime.models.RuntimeStatus`."""
        return cls(
            running=status.running,
            cameras_total=status.cameras_total,
            cameras_enabled=status.cameras_enabled,
            jobs_total=status.jobs_total,
            jobs_running=status.jobs_running,
            health=HealthReportResponse.from_domain(status.health),
        )


__all__ = [
    "ComponentHealthResponse",
    "HealthReportResponse",
    "RuntimeStatusResponse",
]
