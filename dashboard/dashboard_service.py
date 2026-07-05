"""
dashboard/dashboard_service.py
------------------------------
The concrete Dashboard implementation: a read-only aggregator that combines the
Analytics Engine's metrics into a single immutable :class:`DashboardSnapshot`.

``DashboardService`` implements the ``Dashboard`` port. Its guiding principle is
**reuse, not duplication** (PLATFORM_ARCHITECTURE §1.6): it does not compute a
single metric itself. Instead it holds the analytics *abstractions* — a
``ConversionAnalytics``, ``HeatmapAnalytics``, ``DwellTimeAnalytics``,
``ZoneAnalytics`` and (optionally) a ``RealtimeAnalytics`` — issues the same
read-only queries a batch caller would, and packages the returned reports
verbatim into the snapshot. A dashboard conversion rate is therefore the exact
same ``ConversionReport`` the Analytics Engine produces.

Dependencies (and only these): the analytics abstractions and their domain value
objects, plus this layer's own config / models / errors. It never imports an
``EventRepository``, a storage backend, a driver, SQL, or the event bus — so it
depends purely on analytics abstractions and cannot reach around them.

Concurrency: the service holds only immutable state (the injected analytics
abstractions, the frozen config, and a clock callable). It never mutates itself
when producing a snapshot, so it is inherently thread-safe: any number of
threads may call :meth:`snapshot` / :meth:`refresh` concurrently. The underlying
analytics readers are themselves read-only and thread-safe by contract.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Callable, Optional, TypeVar

from analytics import (
    AnalyticsError,
    AnalyticsWindow,
    ConversionAnalytics,
    ConversionReport,
    DataAccessError,
    DwellTimeAnalytics,
    DwellTimeReport,
    HeatmapAnalytics,
    HeatmapReport,
    RealtimeAnalytics,
    RealtimeSnapshot,
    ZoneAnalytics,
    ZoneReport,
)

from dashboard.config import DashboardConfig
from dashboard.ports.dashboard import Dashboard
from dashboard.ports.errors import (
    DashboardConfigurationError,
    DashboardDataError,
)
from dashboard.ports.models import (
    CORE_SECTIONS,
    ComponentStatus,
    DashboardSection,
    DashboardSnapshot,
    worst_status,
)


class _Gathered:
    """
    Mutable accumulator used only within a single (thread-local) gather pass.

    Never shared across calls or threads: :meth:`DashboardService.snapshot`
    creates a fresh instance per invocation, so the service itself stays
    stateless and thread-safe.
    """

    __slots__ = ("values", "storage_impacted")

    def __init__(self) -> None:
        self.values: dict[DashboardSection, object] = {}
        self.storage_impacted = False


class DashboardService(Dashboard):
    """
    Read-only dashboard aggregator over the Analytics Engine's abstractions.

    Args:
        conversion: The conversion-rate analytics reader (abstraction).
        heatmap: The movement-heatmap analytics reader (abstraction).
        dwell_time: The dwell-time analytics reader (abstraction).
        zone: The per-zone analytics reader (abstraction).
        realtime: Optional live analytics engine (abstraction). When ``None``,
            the realtime section is always absent from the view.
        config: Dashboard configuration. Defaults to an all-defaults
            :class:`DashboardConfig`.
        clock: A timezone-aware UTC ``datetime`` source used to stamp each
            snapshot. Injectable for deterministic testing; defaults to
            ``datetime.now(timezone.utc)``.

    Raises:
        DashboardConfigurationError: A required analytics collaborator is
            missing or is not the expected analytics abstraction, or ``config``
            is not a :class:`DashboardConfig`.
    """

    def __init__(
        self,
        conversion: ConversionAnalytics,
        heatmap: HeatmapAnalytics,
        dwell_time: DwellTimeAnalytics,
        zone: ZoneAnalytics,
        *,
        realtime: Optional[RealtimeAnalytics] = None,
        config: Optional[DashboardConfig] = None,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self._require(conversion, ConversionAnalytics, "conversion")
        self._require(heatmap, HeatmapAnalytics, "heatmap")
        self._require(dwell_time, DwellTimeAnalytics, "dwell_time")
        self._require(zone, ZoneAnalytics, "zone")
        if realtime is not None and not isinstance(realtime, RealtimeAnalytics):
            raise DashboardConfigurationError(
                "realtime must be a RealtimeAnalytics or None"
            )
        config = config if config is not None else DashboardConfig()
        if not isinstance(config, DashboardConfig):
            raise DashboardConfigurationError("config must be a DashboardConfig")

        self._conversion = conversion
        self._heatmap = heatmap
        self._dwell_time = dwell_time
        self._zone = zone
        self._realtime = realtime
        self._config = config
        self._clock = clock if clock is not None else _utc_now

    @staticmethod
    def _require(value: object, expected: type, name: str) -> None:
        if value is None:
            raise DashboardConfigurationError(f"{name} analytics is required")
        if not isinstance(value, expected):
            raise DashboardConfigurationError(
                f"{name} must be a {expected.__name__}"
            )

    # ── Introspection ─────────────────────────────────────────────────────
    @property
    def refresh_interval_seconds(self) -> float:
        """The configured cadence (seconds) at which the view should refresh."""
        return self._config.refresh_interval_seconds

    @property
    def config(self) -> DashboardConfig:
        """The (immutable) configuration this service was built with."""
        return self._config

    @property
    def has_realtime(self) -> bool:
        """Whether a live realtime analytics engine is wired in."""
        return self._realtime is not None

    # ── Full snapshot ─────────────────────────────────────────────────────
    def snapshot(
        self,
        window: AnalyticsWindow | None = None,
        *,
        sections: Optional[Iterable[DashboardSection]] = None,
    ) -> DashboardSnapshot:
        resolved_window = window if window is not None else AnalyticsWindow()
        requested = self._resolve_sections(sections)
        gathered = self._gather(requested, resolved_window)
        return self._assemble(resolved_window, requested, gathered)

    # ── Partial refresh ────────────────────────────────────────────────────
    def refresh(
        self,
        previous: DashboardSnapshot,
        sections: Iterable[DashboardSection],
        *,
        window: AnalyticsWindow | None = None,
    ) -> DashboardSnapshot:
        if not isinstance(previous, DashboardSnapshot):
            raise ValueError("previous must be a DashboardSnapshot")
        to_refresh = self._validate_sections(sections)
        if not to_refresh:
            raise ValueError("sections to refresh must not be empty")

        resolved_window = window if window is not None else previous.window
        if resolved_window != previous.window:
            raise ValueError(
                "refresh window must equal previous.window: carried-over "
                "sections were computed over a different window and merging "
                "them would produce an inconsistent view"
            )

        gathered = self._gather(to_refresh, resolved_window)

        # The attempted core set is what the previous view already had, plus
        # whatever we recomputed now: that is the honest denominator for the
        # merged view's health.
        previous_values = self._previous_values(previous)
        merged: dict[DashboardSection, object] = dict(previous_values)
        for section in to_refresh:
            merged[section] = gathered.values.get(section)

        attempted_core = tuple(
            section
            for section in CORE_SECTIONS
            if section in to_refresh or previous_values.get(section) is not None
        )
        return self._build_snapshot(
            resolved_window,
            merged,
            attempted_core,
            gathered.storage_impacted,
        )

    # ── Gathering (issues the read-only analytics queries) ──────────────────
    def _gather(
        self,
        sections: tuple[DashboardSection, ...],
        window: AnalyticsWindow,
    ) -> _Gathered:
        gathered = _Gathered()
        for section in sections:
            try:
                gathered.values[section] = self._compute(section, window)
            except DataAccessError as exc:
                # Only a *core* metric's data-access failure implicates storage
                # health; the realtime section is auxiliary (it reads a live
                # bus, not necessarily storage) and never degrades core status.
                if section in CORE_SECTIONS:
                    gathered.storage_impacted = True
                if not self._config.tolerate_partial_failures:
                    raise DashboardDataError(
                        f"failed to gather dashboard section {section.value!r}: "
                        f"{exc}"
                    ) from exc
            except AnalyticsError as exc:
                if not self._config.tolerate_partial_failures:
                    raise DashboardDataError(
                        f"failed to gather dashboard section {section.value!r}: "
                        f"{exc}"
                    ) from exc
        return gathered

    def _compute(
        self, section: DashboardSection, window: AnalyticsWindow
    ) -> object:
        if section is DashboardSection.CONVERSION:
            return self._conversion.conversion_rate(window)
        if section is DashboardSection.HEATMAP:
            return self._heatmap.movement_heatmap(
                self._config.heatmap_grid,
                window,
                event_types=self._config.heatmap_event_types,
            )
        if section is DashboardSection.DWELL_TIME:
            return self._dwell_time.dwell_time(
                window,
                event_types=self._config.dwell_event_types,
                percentiles=self._config.dwell_percentiles,
            )
        if section is DashboardSection.ZONE:
            return self._zone.zone_report(
                window, event_types=self._config.zone_event_types
            )
        # REALTIME: absent (not a failure) when no live engine is wired.
        if self._realtime is None:
            return None
        return self._realtime.snapshot(window)

    # ── Assembly ────────────────────────────────────────────────────────────
    def _assemble(
        self,
        window: AnalyticsWindow,
        requested: tuple[DashboardSection, ...],
        gathered: _Gathered,
    ) -> DashboardSnapshot:
        attempted_core = tuple(s for s in requested if s in CORE_SECTIONS)
        return self._build_snapshot(
            window, gathered.values, attempted_core, gathered.storage_impacted
        )

    def _build_snapshot(
        self,
        window: AnalyticsWindow,
        values: dict[DashboardSection, object],
        attempted_core: tuple[DashboardSection, ...],
        storage_impacted: bool,
    ) -> DashboardSnapshot:
        present_core = tuple(
            s for s in attempted_core if values.get(s) is not None
        )
        system, storage, analytics = self._derive_statuses(
            len(attempted_core), len(present_core), storage_impacted
        )
        return DashboardSnapshot(
            generated_at=self._now(),
            window=window,
            refresh_interval_seconds=self._config.refresh_interval_seconds,
            system_status=system,
            storage_status=storage,
            analytics_status=analytics,
            conversion=_as(ConversionReport, values.get(DashboardSection.CONVERSION)),
            heatmap=_as(HeatmapReport, values.get(DashboardSection.HEATMAP)),
            dwell_time=_as(DwellTimeReport, values.get(DashboardSection.DWELL_TIME)),
            zones=_as(ZoneReport, values.get(DashboardSection.ZONE)),
            realtime=_as(RealtimeSnapshot, values.get(DashboardSection.REALTIME)),
        )

    @staticmethod
    def _derive_statuses(
        attempted: int, present: int, storage_impacted: bool
    ) -> tuple[ComponentStatus, ComponentStatus, ComponentStatus]:
        """
        Infer (system, storage, analytics) health from a gather pass.

        Health is derived, never probed directly: ``attempted`` is how many core
        metrics the view tried to produce, ``present`` how many succeeded, and
        ``storage_impacted`` whether any failure was a data-access (storage)
        failure. This keeps the dashboard from reaching into storage or
        analytics internals while still surfacing meaningful status.
        """
        if attempted == 0 or present == attempted:
            analytics = ComponentStatus.OPERATIONAL
        elif present == 0:
            analytics = ComponentStatus.UNAVAILABLE
        else:
            analytics = ComponentStatus.DEGRADED

        if not storage_impacted:
            storage = ComponentStatus.OPERATIONAL
        elif attempted > 0 and present == 0:
            storage = ComponentStatus.UNAVAILABLE
        else:
            storage = ComponentStatus.DEGRADED

        return worst_status(storage, analytics), storage, analytics

    # ── Section resolution ──────────────────────────────────────────────────
    def _resolve_sections(
        self, sections: Optional[Iterable[DashboardSection]]
    ) -> tuple[DashboardSection, ...]:
        if sections is None:
            return self._config.default_sections
        resolved = self._validate_sections(sections)
        if not resolved:
            raise ValueError("sections must not be empty")
        return resolved

    @staticmethod
    def _validate_sections(
        sections: Iterable[DashboardSection],
    ) -> tuple[DashboardSection, ...]:
        # Preserve canonical order and drop duplicates deterministically.
        seen: set[DashboardSection] = set()
        ordered: list[DashboardSection] = []
        for section in sections:
            if not isinstance(section, DashboardSection):
                raise ValueError(
                    "sections must contain DashboardSection values"
                )
            if section not in seen:
                seen.add(section)
                ordered.append(section)
        return tuple(ordered)

    @staticmethod
    def _previous_values(
        previous: DashboardSnapshot,
    ) -> dict[DashboardSection, object]:
        return {
            DashboardSection.CONVERSION: previous.conversion,
            DashboardSection.HEATMAP: previous.heatmap,
            DashboardSection.DWELL_TIME: previous.dwell_time,
            DashboardSection.ZONE: previous.zones,
            DashboardSection.REALTIME: previous.realtime,
        }

    # ── Clock ─────────────────────────────────────────────────────────────
    def _now(self) -> datetime:
        now = self._clock()
        if now.tzinfo is None:
            raise DashboardConfigurationError(
                "clock must return a timezone-aware datetime"
            )
        return now


_T = TypeVar("_T")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as(expected: type[_T], value: object) -> Optional[_T]:
    """
    Narrow a gathered value to its expected report type, or ``None``.

    A gathered section is either the analytics report of its declared type or
    absent (``None``); this keeps the ``DashboardSnapshot`` construction
    type-honest without the caller needing to cast.
    """
    if value is None:
        return None
    if not isinstance(value, expected):  # pragma: no cover - internal invariant
        raise DashboardConfigurationError(
            f"gathered value {value!r} is not a {expected.__name__}"
        )
    return value


__all__ = ["DashboardService"]
