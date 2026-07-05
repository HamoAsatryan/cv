"""
dashboard/ports/models.py
--------------------------
The Dashboard Layer's immutable value objects: the aggregated
:class:`DashboardSnapshot`, the :class:`ComponentStatus` health enum, and the
:class:`DashboardSection` selector used for partial refreshes.

A dashboard snapshot is a single, point-in-time *view* that bundles the
Analytics Engine's already-computed reports (conversion, heatmap, dwell time,
zones, and an optional realtime snapshot) with derived operational status.

Design intent (PLATFORM_ARCHITECTURE §1.6):

* **Reuse, never duplicate** — the snapshot composes the *existing* analytics
  value objects (``ConversionReport``, ``HeatmapReport``, ``DwellTimeReport``,
  ``ZoneReport``, ``RealtimeSnapshot``) rather than inventing parallel result
  types. The dashboard performs no analytics calculation of its own; a
  dashboard conversion rate is the exact same ``ConversionReport`` the batch
  analytics computation returns.
* **Immutable & thread-safe** — every model is a frozen, slotted dataclass of
  immutable fields, so a snapshot can be safely handed to another thread,
  cached, or compared without any risk of mutation.
* **Backend-neutral** — the models reference only analytics abstractions
  (``AnalyticsWindow`` and the analytics reports); no storage, query, database,
  or event-bus type appears here.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional

from analytics import (
    AnalyticsWindow,
    ConversionReport,
    DwellTimeReport,
    HeatmapReport,
    RealtimeSnapshot,
    ZoneReport,
)


class ComponentStatus(Enum):
    """
    Operational health of a platform component as seen by the dashboard.

    The dashboard never probes storage or analytics internals directly (it must
    not touch either subsystem's internals); it *infers* health from the outcome
    of the read-only analytics queries it issues:

    * ``OPERATIONAL`` — every attempted metric was produced successfully.
    * ``DEGRADED`` — some, but not all, attempted metrics were produced (a
      partial view).
    * ``UNAVAILABLE`` — no attempted metric could be produced.
    """

    OPERATIONAL = "operational"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"


# Severity ordering used to combine component statuses into an overall system
# status: the system is only as healthy as its least-healthy component.
_STATUS_SEVERITY: dict[ComponentStatus, int] = {
    ComponentStatus.OPERATIONAL: 0,
    ComponentStatus.DEGRADED: 1,
    ComponentStatus.UNAVAILABLE: 2,
}


def worst_status(*statuses: ComponentStatus) -> ComponentStatus:
    """
    Return the least-healthy (most severe) of ``statuses``.

    With no arguments the result is :attr:`ComponentStatus.OPERATIONAL` (there
    is nothing unhealthy to report).
    """
    worst = ComponentStatus.OPERATIONAL
    for status in statuses:
        if _STATUS_SEVERITY[status] > _STATUS_SEVERITY[worst]:
            worst = status
    return worst


class DashboardSection(Enum):
    """
    A selectable section of the dashboard view.

    Used to request a subset of the view (``snapshot(sections=...)``) and to
    drive a partial refresh (``refresh(previous, sections=...)``), so a caller
    can cheaply re-poll only the fast-moving metrics (e.g. the realtime
    snapshot) without recomputing the whole view.
    """

    CONVERSION = "conversion"
    HEATMAP = "heatmap"
    DWELL_TIME = "dwell_time"
    ZONE = "zone"
    REALTIME = "realtime"


#: The core analytics sections whose availability determines the dashboard's
#: analytics/system health. The realtime section is auxiliary (it depends on a
#: live event bus being wired) and never degrades the core status on its own.
CORE_SECTIONS: tuple[DashboardSection, ...] = (
    DashboardSection.CONVERSION,
    DashboardSection.HEATMAP,
    DashboardSection.DWELL_TIME,
    DashboardSection.ZONE,
)

#: Every section, in canonical order — the default set generated for a full
#: snapshot.
ALL_SECTIONS: tuple[DashboardSection, ...] = (
    DashboardSection.CONVERSION,
    DashboardSection.HEATMAP,
    DashboardSection.DWELL_TIME,
    DashboardSection.ZONE,
    DashboardSection.REALTIME,
)


@dataclass(frozen=True, slots=True)
class DashboardSnapshot:
    """
    Immutable, aggregated point-in-time view of the platform's analytics.

    A snapshot is a value object: producing one never mutates the dashboard,
    the analytics engine, or storage, and the returned object never changes
    afterwards. It composes the *reused* analytics reports; any core section may
    be ``None`` when it was not requested or could not be produced this
    generation (in which case the status fields explain the degradation).

    Attributes:
        generated_at: Timezone-aware UTC wall-clock time the snapshot was
            produced.
        window: The :class:`AnalyticsWindow` every report was computed over
            (its ``time_from`` / ``time_to`` express the historical window and
            its ``sources`` express the source filter).
        refresh_interval_seconds: The configured cadence at which this view is
            intended to be regenerated; drives :meth:`is_stale` and
            :meth:`next_refresh_at`.
        system_status: Overall platform health (the least-healthy of
            :attr:`storage_status` and :attr:`analytics_status`).
        storage_status: Health of the storage backend, inferred from whether
            the analytics data-access reads succeeded.
        analytics_status: Health of the analytics engine, inferred from how many
            of the attempted core metrics were produced.
        conversion: Reused :class:`ConversionReport` (conversion summary), or
            ``None`` if unavailable this generation.
        heatmap: Reused :class:`HeatmapReport` (movement heatmap), or ``None``.
        dwell_time: Reused :class:`DwellTimeReport` (dwell-time summary), or
            ``None``.
        zones: Reused :class:`ZoneReport` (zone statistics), or ``None``.
        realtime: Reused :class:`RealtimeSnapshot` (live snapshot), or ``None``
            when no realtime engine is wired or it was not requested.

    Raises:
        ValueError: ``generated_at`` is not timezone-aware,
            ``refresh_interval_seconds`` is negative or non-finite, or a status
            field is not a :class:`ComponentStatus`, or a report's window
            disagrees with :attr:`window`.
    """

    generated_at: datetime
    window: AnalyticsWindow
    refresh_interval_seconds: float
    system_status: ComponentStatus
    storage_status: ComponentStatus
    analytics_status: ComponentStatus
    conversion: Optional[ConversionReport]
    heatmap: Optional[HeatmapReport]
    dwell_time: Optional[DwellTimeReport]
    zones: Optional[ZoneReport]
    realtime: Optional[RealtimeSnapshot]

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "refresh_interval_seconds", float(self.refresh_interval_seconds)
        )

        if self.generated_at.tzinfo is None:
            raise ValueError("generated_at must be timezone-aware")
        if not isinstance(self.window, AnalyticsWindow):
            raise ValueError("window must be an AnalyticsWindow")
        if self.refresh_interval_seconds < 0:
            raise ValueError("refresh_interval_seconds must be non-negative")
        if not math.isfinite(self.refresh_interval_seconds):
            raise ValueError("refresh_interval_seconds must be finite")
        for name, status in (
            ("system_status", self.system_status),
            ("storage_status", self.storage_status),
            ("analytics_status", self.analytics_status),
        ):
            if not isinstance(status, ComponentStatus):
                raise ValueError(f"{name} must be a ComponentStatus")

        # Every reused report must have been computed over this snapshot's
        # window, so the view is internally consistent.
        for name, report in (
            ("conversion", self.conversion),
            ("heatmap", self.heatmap),
            ("dwell_time", self.dwell_time),
            ("zones", self.zones),
        ):
            if report is not None and report.window != self.window:
                raise ValueError(
                    f"{name} report window must match the snapshot window"
                )
        if self.realtime is not None and self.realtime.window != self.window:
            raise ValueError("realtime snapshot window must match the snapshot window")

    # ── Availability helpers ────────────────────────────────────────────────
    @property
    def available_sections(self) -> tuple[DashboardSection, ...]:
        """The sections that were successfully produced, in canonical order."""
        present: list[DashboardSection] = []
        if self.conversion is not None:
            present.append(DashboardSection.CONVERSION)
        if self.heatmap is not None:
            present.append(DashboardSection.HEATMAP)
        if self.dwell_time is not None:
            present.append(DashboardSection.DWELL_TIME)
        if self.zones is not None:
            present.append(DashboardSection.ZONE)
        if self.realtime is not None:
            present.append(DashboardSection.REALTIME)
        return tuple(present)

    @property
    def is_operational(self) -> bool:
        """Whether the system as a whole is fully operational."""
        return self.system_status is ComponentStatus.OPERATIONAL

    # ── Freshness helpers (configurable refresh interval) ────────────────────
    def age_seconds(self, now: datetime) -> float:
        """
        Seconds elapsed between :attr:`generated_at` and ``now``.

        Args:
            now: A timezone-aware UTC instant to measure against.

        Raises:
            ValueError: ``now`` is not timezone-aware.
        """
        if now.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        return (now - self.generated_at).total_seconds()

    def next_refresh_at(self) -> datetime:
        """The instant at which this view is due to be regenerated."""
        from datetime import timedelta

        return self.generated_at + timedelta(seconds=self.refresh_interval_seconds)

    def is_stale(self, now: datetime) -> bool:
        """
        Whether the view is at least :attr:`refresh_interval_seconds` old at
        ``now`` (and therefore due to be regenerated).

        A zero interval means "always refresh", so the view is considered stale
        immediately.

        Raises:
            ValueError: ``now`` is not timezone-aware.
        """
        return self.age_seconds(now) >= self.refresh_interval_seconds


__all__ = [
    "ComponentStatus",
    "worst_status",
    "DashboardSection",
    "CORE_SECTIONS",
    "ALL_SECTIONS",
    "DashboardSnapshot",
]
