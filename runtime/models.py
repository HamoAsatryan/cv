"""
runtime/models.py
-----------------
Immutable value objects the Runtime layer reports back to callers.

The Runtime layer owns no domain data of its own — every metric it surfaces is
produced by a frozen subsystem. These value objects only *bundle* those outputs
into a coherent, JSON-friendly read model of the live platform:

* :class:`ComponentStatus` — the four-state health classification, shared by
  every supervised component so the whole platform speaks one health vocabulary.
* :class:`ComponentHealth` — one component's health at a point in time.
* :class:`HealthReport` — the fused health of every supervised component, with a
  derived :attr:`~HealthReport.overall` roll-up.
* :class:`RuntimeStatus` — the top-level snapshot of the running platform
  (lifecycle flag, camera/job counts, and the latest health report).

All are frozen dataclasses: taking a snapshot never mutates the runtime and the
returned object never changes afterwards, so it can be handed to another thread
or serialised safely.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class ComponentStatus(str, Enum):
    """
    The health classification of a single supervised component.

    * ``HEALTHY`` — operating normally.
    * ``DEGRADED`` — operating, but not at full capability (e.g. idle/stopped,
      paused, or a non-fatal condition).
    * ``UNHEALTHY`` — in a fault state that needs attention.
    * ``UNKNOWN`` — cannot be asserted (e.g. the subsystem is disabled by
      configuration, so there is nothing to probe).
    """

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


#: Roll-up precedence: the overall status is the worst present, in this order.
_SEVERITY: dict[ComponentStatus, int] = {
    ComponentStatus.HEALTHY: 0,
    ComponentStatus.UNKNOWN: 1,
    ComponentStatus.DEGRADED: 2,
    ComponentStatus.UNHEALTHY: 3,
}


@dataclass(frozen=True, slots=True)
class ComponentHealth:
    """
    A single supervised component's health at :attr:`checked_at`.

    Attributes:
        name: The component identifier (``"storage"``, ``"analytics"``,
            ``"realtime"``, ``"cameras"``, ``"processing"``).
        status: The :class:`ComponentStatus` classification.
        detail: A short, human-readable explanation of the status.
        checked_at: UTC time the component was probed.
    """

    name: str
    status: ComponentStatus
    detail: str
    checked_at: datetime

    @property
    def is_healthy(self) -> bool:
        """Whether the component is in the fully-healthy state."""
        return self.status is ComponentStatus.HEALTHY


@dataclass(frozen=True, slots=True)
class HealthReport:
    """
    The fused health of every supervised component.

    Attributes:
        checked_at: UTC time the report was assembled.
        components: One :class:`ComponentHealth` per supervised component, in a
            stable order.
    """

    checked_at: datetime
    components: tuple[ComponentHealth, ...]

    @property
    def overall(self) -> ComponentStatus:
        """
        The worst component status (the platform's overall health).

        An empty report (no components) rolls up to ``UNKNOWN``.
        """
        if not self.components:
            return ComponentStatus.UNKNOWN
        return max(
            (c.status for c in self.components),
            key=lambda status: _SEVERITY[status],
        )

    @property
    def is_healthy(self) -> bool:
        """Whether no component is unhealthy or degraded."""
        return self.overall in (ComponentStatus.HEALTHY, ComponentStatus.UNKNOWN)

    def component(self, name: str) -> ComponentHealth | None:
        """Return the named component's health, or ``None`` if absent."""
        for component in self.components:
            if component.name == name:
                return component
        return None


@dataclass(frozen=True, slots=True)
class RuntimeStatus:
    """
    A top-level snapshot of the running platform.

    Attributes:
        running: Whether the runtime is started and not closed.
        cameras_total: Number of cameras known across every project.
        cameras_enabled: Number of cameras that are administratively enabled.
        jobs_total: Number of processing jobs known across every project.
        jobs_running: Number of processing jobs with a live run right now.
        health: The most recent :class:`HealthReport`.
    """

    running: bool
    cameras_total: int
    cameras_enabled: int
    jobs_total: int
    jobs_running: int
    health: HealthReport


__all__ = [
    "ComponentStatus",
    "ComponentHealth",
    "HealthReport",
    "RuntimeStatus",
]
