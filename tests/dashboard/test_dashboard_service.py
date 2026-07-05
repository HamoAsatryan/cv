"""
tests/dashboard/test_dashboard_service.py
------------------------------------------
Unit tests for the Dashboard Layer (PLATFORM_ARCHITECTURE §1.6).

Layered like the storage / analytics suites:

* **Value objects** — ``ComponentStatus`` / ``worst_status``,
  ``DashboardSection``, ``DashboardConfig`` and ``DashboardSnapshot`` contracts
  (defaults, immutability, validation, derived properties, freshness helpers).
* **Port structure** — ``Dashboard`` is abstract with the declared method
  surface; ``DashboardService`` implements it; incomplete subclasses cannot be
  instantiated.
* **Behavioral contract** — ``DashboardService`` over *fake* analytics
  abstractions (no storage, no repository): full snapshot aggregation, window /
  source / historical forwarding, per-metric filter forwarding, subset
  selection, partial refresh, graceful degradation, storage/analytics/system
  status inference, strict-failure mode, realtime wiring, and read-only reuse.

The fakes implement only the analytics *interfaces*, so these tests prove the
dashboard depends solely on analytics abstractions — it never sees an
``EventRepository``, a storage backend, or SQL.
"""

from __future__ import annotations

import inspect
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional

import pytest

from analytics import (
    AnalyticsWindow,
    ConversionAnalytics,
    ConversionReport,
    DataAccessError,
    DwellTimeAnalytics,
    DwellTimeReport,
    HeatmapAnalytics,
    HeatmapGrid,
    HeatmapReport,
    RealtimeAnalytics,
    RealtimeSnapshot,
    ZoneAnalytics,
    ZoneReport,
)
from analytics.ports.errors import AnalyticsError
from dashboard import (
    ComponentStatus,
    Dashboard,
    DashboardConfig,
    DashboardConfigurationError,
    DashboardDataError,
    DashboardSection,
    DashboardService,
    DashboardSnapshot,
    build_dashboard_from_ports,
    worst_status,
)

BASE_TS = datetime(2026, 1, 1, tzinfo=timezone.utc)


# ──────────────────────────────────────────────────────────────
# Report builders (real analytics value objects echoing the window)
# ──────────────────────────────────────────────────────────────
def _conversion(window: AnalyticsWindow) -> ConversionReport:
    return ConversionReport(
        window=window, visitors=10, purchases=4, exits=6, conversion_rate=0.4
    )


def _heatmap(window: AnalyticsWindow, grid: HeatmapGrid) -> HeatmapReport:
    cells = tuple(tuple(0 for _ in range(grid.cols)) for _ in range(grid.rows))
    return HeatmapReport(
        grid=grid,
        window=window,
        cells=cells,
        considered_events=0,
        positioned_events=0,
    )


def _dwell(window: AnalyticsWindow) -> DwellTimeReport:
    return DwellTimeReport(
        window=window,
        considered_events=0,
        sample_count=0,
        total_seconds=0.0,
        average_seconds=0.0,
        median_seconds=0.0,
        minimum_seconds=0.0,
        maximum_seconds=0.0,
        percentiles=(),
        per_source=(),
    )


def _zone(window: AnalyticsWindow) -> ZoneReport:
    return ZoneReport(
        window=window, considered_events=0, zoned_events=0, zones=()
    )


def _realtime_snapshot(window: AnalyticsWindow) -> RealtimeSnapshot:
    return RealtimeSnapshot(
        captured_at=BASE_TS,
        window=window,
        processed_events=0,
        considered_events=0,
        last_event_timestamp=None,
        uptime_seconds=0.0,
        events_per_second=0.0,
        conversion=_conversion(window),
        zones=_zone(window),
        dwell=_dwell(window),
    )


# ──────────────────────────────────────────────────────────────
# Fake analytics abstractions (record calls; optionally raise)
# ──────────────────────────────────────────────────────────────
class FakeConversion(ConversionAnalytics):
    def __init__(self, error: Optional[Exception] = None) -> None:
        self.calls: list[Optional[AnalyticsWindow]] = []
        self.error = error

    def conversion_rate(
        self, window: AnalyticsWindow | None = None
    ) -> ConversionReport:
        self.calls.append(window)
        if self.error is not None:
            raise self.error
        return _conversion(window if window is not None else AnalyticsWindow())


class FakeHeatmap(HeatmapAnalytics):
    def __init__(self, error: Optional[Exception] = None) -> None:
        self.grids: list[HeatmapGrid] = []
        self.event_types: list[Optional[Iterable[str]]] = []
        self.error = error

    def movement_heatmap(
        self,
        grid: HeatmapGrid,
        window: AnalyticsWindow | None = None,
        *,
        event_types: Iterable[str] | None = None,
    ) -> HeatmapReport:
        self.grids.append(grid)
        self.event_types.append(event_types)
        if self.error is not None:
            raise self.error
        return _heatmap(window if window is not None else AnalyticsWindow(), grid)


class FakeDwell(DwellTimeAnalytics):
    def __init__(self, error: Optional[Exception] = None) -> None:
        self.percentiles: list[Optional[Iterable[float]]] = []
        self.event_types: list[Optional[Iterable[str]]] = []
        self.error = error

    def dwell_time(
        self,
        window: AnalyticsWindow | None = None,
        *,
        event_types: Iterable[str] | None = None,
        percentiles: Iterable[float] | None = None,
    ) -> DwellTimeReport:
        self.event_types.append(event_types)
        self.percentiles.append(percentiles)
        if self.error is not None:
            raise self.error
        return _dwell(window if window is not None else AnalyticsWindow())


class FakeZone(ZoneAnalytics):
    def __init__(self, error: Optional[Exception] = None) -> None:
        self.event_types: list[Optional[Iterable[str]]] = []
        self.error = error

    def zone_report(
        self,
        window: AnalyticsWindow | None = None,
        *,
        event_types: Iterable[str] | None = None,
    ) -> ZoneReport:
        self.event_types.append(event_types)
        if self.error is not None:
            raise self.error
        return _zone(window if window is not None else AnalyticsWindow())


class FakeRealtime(RealtimeAnalytics):
    def __init__(self, error: Optional[Exception] = None) -> None:
        self.snapshots = 0
        self.error = error
        self._running = True

    def start(self) -> "FakeRealtime":
        self._running = True
        return self

    def close(self) -> None:
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    def snapshot(
        self, window: AnalyticsWindow | None = None
    ) -> RealtimeSnapshot:
        self.snapshots += 1
        if self.error is not None:
            raise self.error
        return _realtime_snapshot(
            window if window is not None else AnalyticsWindow()
        )

    def reset(self) -> None:
        return None

    def bootstrap(self, window: AnalyticsWindow | None = None) -> int:
        return 0


def _service(
    *,
    conversion: Optional[ConversionAnalytics] = None,
    heatmap: Optional[HeatmapAnalytics] = None,
    dwell: Optional[DwellTimeAnalytics] = None,
    zone: Optional[ZoneAnalytics] = None,
    realtime: Optional[RealtimeAnalytics] = None,
    config: Optional[DashboardConfig] = None,
    clock=None,
) -> DashboardService:
    return DashboardService(
        conversion or FakeConversion(),
        heatmap or FakeHeatmap(),
        dwell or FakeDwell(),
        zone or FakeZone(),
        realtime=realtime,
        config=config,
        clock=clock,
    )


# ──────────────────────────────────────────────────────────────
# ComponentStatus / worst_status
# ──────────────────────────────────────────────────────────────
class TestComponentStatus:
    def test_worst_of_none_is_operational(self):
        assert worst_status() is ComponentStatus.OPERATIONAL

    def test_worst_picks_most_severe(self):
        assert (
            worst_status(
                ComponentStatus.OPERATIONAL, ComponentStatus.DEGRADED
            )
            is ComponentStatus.DEGRADED
        )
        assert (
            worst_status(
                ComponentStatus.DEGRADED, ComponentStatus.UNAVAILABLE
            )
            is ComponentStatus.UNAVAILABLE
        )
        assert (
            worst_status(
                ComponentStatus.OPERATIONAL, ComponentStatus.OPERATIONAL
            )
            is ComponentStatus.OPERATIONAL
        )


# ──────────────────────────────────────────────────────────────
# DashboardConfig
# ──────────────────────────────────────────────────────────────
class TestDashboardConfig:
    def test_defaults(self):
        cfg = DashboardConfig()
        assert cfg.refresh_interval_seconds == 5.0
        assert cfg.tolerate_partial_failures is True
        assert DashboardSection.REALTIME in cfg.default_sections
        assert isinstance(cfg.heatmap_grid, HeatmapGrid)

    def test_negative_interval_rejected(self):
        with pytest.raises(ValueError):
            DashboardConfig(refresh_interval_seconds=-1.0)

    def test_empty_default_sections_rejected(self):
        with pytest.raises(ValueError):
            DashboardConfig(default_sections=())

    def test_bad_section_rejected(self):
        with pytest.raises(ValueError):
            DashboardConfig(default_sections=("conversion",))  # type: ignore[arg-type]

    def test_bad_grid_rejected(self):
        with pytest.raises(ValueError):
            DashboardConfig(heatmap_grid=object())  # type: ignore[arg-type]

    def test_percentile_out_of_range_rejected(self):
        with pytest.raises(ValueError):
            DashboardConfig(dwell_percentiles=(150.0,))

    def test_is_frozen(self):
        cfg = DashboardConfig()
        with pytest.raises(Exception):
            cfg.refresh_interval_seconds = 1.0  # type: ignore[misc]


# ──────────────────────────────────────────────────────────────
# DashboardSnapshot value object
# ──────────────────────────────────────────────────────────────
class TestDashboardSnapshot:
    def _snap(self, **overrides) -> DashboardSnapshot:
        window = AnalyticsWindow()
        defaults = dict(
            generated_at=BASE_TS,
            window=window,
            refresh_interval_seconds=5.0,
            system_status=ComponentStatus.OPERATIONAL,
            storage_status=ComponentStatus.OPERATIONAL,
            analytics_status=ComponentStatus.OPERATIONAL,
            conversion=_conversion(window),
            heatmap=None,
            dwell_time=None,
            zones=None,
            realtime=None,
        )
        defaults.update(overrides)
        return DashboardSnapshot(**defaults)  # type: ignore[arg-type]

    def test_naive_timestamp_rejected(self):
        with pytest.raises(ValueError):
            self._snap(generated_at=datetime(2026, 1, 1))

    def test_negative_interval_rejected(self):
        with pytest.raises(ValueError):
            self._snap(refresh_interval_seconds=-1.0)

    def test_window_mismatch_rejected(self):
        other = AnalyticsWindow(sources=("cam",))
        with pytest.raises(ValueError):
            self._snap(conversion=_conversion(other))

    def test_bad_status_rejected(self):
        with pytest.raises(ValueError):
            self._snap(system_status="ok")

    def test_available_sections(self):
        window = AnalyticsWindow()
        snap = self._snap(
            conversion=_conversion(window),
            zones=_zone(window),
        )
        assert snap.available_sections == (
            DashboardSection.CONVERSION,
            DashboardSection.ZONE,
        )

    def test_freshness_helpers(self):
        snap = self._snap(refresh_interval_seconds=10.0)
        assert snap.age_seconds(BASE_TS + timedelta(seconds=4)) == 4.0
        assert snap.is_stale(BASE_TS + timedelta(seconds=4)) is False
        assert snap.is_stale(BASE_TS + timedelta(seconds=10)) is True
        assert snap.next_refresh_at() == BASE_TS + timedelta(seconds=10)

    def test_age_requires_aware_now(self):
        snap = self._snap()
        with pytest.raises(ValueError):
            snap.age_seconds(datetime(2026, 1, 1))

    def test_zero_interval_always_stale(self):
        snap = self._snap(refresh_interval_seconds=0.0)
        assert snap.is_stale(BASE_TS) is True

    def test_is_frozen(self):
        snap = self._snap()
        with pytest.raises(Exception):
            snap.conversion = None  # type: ignore[misc]


# ──────────────────────────────────────────────────────────────
# Port structure
# ──────────────────────────────────────────────────────────────
class TestPortStructure:
    def test_dashboard_is_abstract(self):
        assert inspect.isabstract(Dashboard)
        with pytest.raises(TypeError):
            Dashboard()  # type: ignore[abstract]

    def test_service_is_a_dashboard(self):
        assert isinstance(_service(), Dashboard)

    def test_missing_collaborator_rejected(self):
        with pytest.raises(DashboardConfigurationError):
            DashboardService(None, FakeHeatmap(), FakeDwell(), FakeZone())  # type: ignore[arg-type]

    def test_wrong_type_collaborator_rejected(self):
        with pytest.raises(DashboardConfigurationError):
            DashboardService(
                FakeHeatmap(),  # type: ignore[arg-type]
                FakeHeatmap(),
                FakeDwell(),
                FakeZone(),
            )

    def test_wrong_realtime_rejected(self):
        with pytest.raises(DashboardConfigurationError):
            _service(realtime=object())  # type: ignore[arg-type]

    def test_bad_config_rejected(self):
        with pytest.raises(DashboardConfigurationError):
            _service(config=object())  # type: ignore[arg-type]


# ──────────────────────────────────────────────────────────────
# Full snapshot aggregation
# ──────────────────────────────────────────────────────────────
class TestSnapshot:
    def test_full_snapshot_all_core_sections(self):
        service = _service()
        snap = service.snapshot()
        assert snap.conversion is not None
        assert snap.heatmap is not None
        assert snap.dwell_time is not None
        assert snap.zones is not None
        assert snap.realtime is None  # no realtime engine wired
        assert snap.system_status is ComponentStatus.OPERATIONAL
        assert snap.storage_status is ComponentStatus.OPERATIONAL
        assert snap.analytics_status is ComponentStatus.OPERATIONAL
        assert snap.is_operational is True

    def test_reuses_exact_reports(self):
        conv = FakeConversion()
        window = AnalyticsWindow()
        snap = _service(conversion=conv).snapshot(window)
        assert snap.conversion == _conversion(window)

    def test_timestamp_from_clock(self):
        service = _service(clock=lambda: BASE_TS)
        assert service.snapshot().generated_at == BASE_TS

    def test_naive_clock_rejected(self):
        service = _service(clock=lambda: datetime(2026, 1, 1))
        with pytest.raises(DashboardConfigurationError):
            service.snapshot()

    def test_window_forwarded_to_all_readers(self):
        conv = FakeConversion()
        window = AnalyticsWindow(
            time_from=BASE_TS, time_to=BASE_TS + timedelta(hours=1)
        )
        _service(conversion=conv).snapshot(window)
        assert conv.calls == [window]

    def test_source_filtering_forwarded(self):
        conv = FakeConversion()
        window = AnalyticsWindow(sources=("entrance_camera",))
        snap = _service(conversion=conv).snapshot(window)
        assert conv.calls[0].sources == ("entrance_camera",)
        assert snap.window.sources == ("entrance_camera",)

    def test_config_filters_forwarded(self):
        heat, dwell, zone = FakeHeatmap(), FakeDwell(), FakeZone()
        cfg = DashboardConfig(
            heatmap_event_types=("visit",),
            dwell_event_types=("purchase",),
            dwell_percentiles=(90.0,),
            zone_event_types=("visit",),
        )
        _service(heatmap=heat, dwell=dwell, zone=zone, config=cfg).snapshot()
        assert heat.event_types[0] == ("visit",)
        assert dwell.event_types[0] == ("purchase",)
        assert dwell.percentiles[0] == (90.0,)
        assert zone.event_types[0] == ("visit",)

    def test_heatmap_grid_from_config(self):
        heat = FakeHeatmap()
        grid = HeatmapGrid(0, 0, 100, 100, cols=4, rows=4)
        cfg = DashboardConfig(heatmap_grid=grid)
        _service(heatmap=heat, config=cfg).snapshot()
        assert heat.grids[0] == grid

    def test_subset_selection(self):
        conv = FakeConversion()
        snap = _service(conversion=conv).snapshot(
            sections=[DashboardSection.CONVERSION]
        )
        assert snap.conversion is not None
        assert snap.heatmap is None
        assert snap.zones is None
        # Only the requested reader was queried.
        assert len(conv.calls) == 1

    def test_empty_sections_rejected(self):
        with pytest.raises(ValueError):
            _service().snapshot(sections=[])

    def test_bad_section_rejected(self):
        with pytest.raises(ValueError):
            _service().snapshot(sections=["conversion"])  # type: ignore[list-item]

    def test_duplicate_sections_deduplicated(self):
        conv = FakeConversion()
        _service(conversion=conv).snapshot(
            sections=[DashboardSection.CONVERSION, DashboardSection.CONVERSION]
        )
        assert len(conv.calls) == 1


# ──────────────────────────────────────────────────────────────
# Realtime wiring
# ──────────────────────────────────────────────────────────────
class TestRealtime:
    def test_realtime_present_when_wired(self):
        rt = FakeRealtime()
        service = _service(realtime=rt)
        assert service.has_realtime is True
        snap = service.snapshot()
        assert snap.realtime is not None
        assert rt.snapshots == 1

    def test_realtime_absent_without_engine(self):
        service = _service()
        assert service.has_realtime is False
        assert service.snapshot().realtime is None

    def test_realtime_failure_does_not_degrade_core(self):
        rt = FakeRealtime(error=DataAccessError("live down"))
        snap = _service(realtime=rt).snapshot()
        assert snap.realtime is None
        # Core metrics still operational; realtime is auxiliary.
        assert snap.analytics_status is ComponentStatus.OPERATIONAL
        assert snap.system_status is ComponentStatus.OPERATIONAL


# ──────────────────────────────────────────────────────────────
# Graceful degradation & status inference
# ──────────────────────────────────────────────────────────────
class TestDegradation:
    def test_partial_analytics_failure_degrades(self):
        snap = _service(zone=FakeZone(error=AnalyticsError("boom"))).snapshot()
        assert snap.zones is None
        assert snap.conversion is not None
        assert snap.analytics_status is ComponentStatus.DEGRADED
        # A non-data-access analytics failure does not implicate storage.
        assert snap.storage_status is ComponentStatus.OPERATIONAL
        assert snap.system_status is ComponentStatus.DEGRADED

    def test_data_access_failure_implicates_storage(self):
        snap = _service(
            zone=FakeZone(error=DataAccessError("db down"))
        ).snapshot()
        assert snap.zones is None
        assert snap.storage_status is ComponentStatus.DEGRADED
        assert snap.analytics_status is ComponentStatus.DEGRADED
        assert snap.system_status is ComponentStatus.DEGRADED

    def test_all_core_data_access_failure_unavailable(self):
        err = DataAccessError("db down")
        snap = _service(
            conversion=FakeConversion(error=err),
            heatmap=FakeHeatmap(error=err),
            dwell=FakeDwell(error=err),
            zone=FakeZone(error=err),
        ).snapshot()
        assert snap.available_sections == ()
        assert snap.storage_status is ComponentStatus.UNAVAILABLE
        assert snap.analytics_status is ComponentStatus.UNAVAILABLE
        assert snap.system_status is ComponentStatus.UNAVAILABLE

    def test_all_core_compute_failure_unavailable_storage_ok(self):
        err = AnalyticsError("compute error")
        snap = _service(
            conversion=FakeConversion(error=err),
            heatmap=FakeHeatmap(error=err),
            dwell=FakeDwell(error=err),
            zone=FakeZone(error=err),
        ).snapshot()
        assert snap.analytics_status is ComponentStatus.UNAVAILABLE
        # No data-access failure occurred, so storage is not implicated.
        assert snap.storage_status is ComponentStatus.OPERATIONAL
        assert snap.system_status is ComponentStatus.UNAVAILABLE

    def test_strict_mode_raises(self):
        cfg = DashboardConfig(tolerate_partial_failures=False)
        cause = AnalyticsError("boom")
        with pytest.raises(DashboardDataError) as exc:
            _service(zone=FakeZone(error=cause), config=cfg).snapshot()
        assert exc.value.__cause__ is cause


# ──────────────────────────────────────────────────────────────
# Partial refresh
# ──────────────────────────────────────────────────────────────
class TestRefresh:
    def test_refresh_recomputes_only_requested(self):
        conv = FakeConversion()
        zone = FakeZone()
        service = _service(conversion=conv, zone=zone)
        first = service.snapshot()
        assert len(conv.calls) == 1 and len(zone.event_types) == 1

        second = service.refresh(first, [DashboardSection.CONVERSION])
        # Conversion recomputed once more; zone untouched.
        assert len(conv.calls) == 2
        assert len(zone.event_types) == 1
        # Carried-over sections are the identical objects.
        assert second.zones is first.zones
        assert second.heatmap is first.heatmap

    def test_refresh_updates_timestamp(self):
        times = iter([BASE_TS, BASE_TS + timedelta(seconds=30)])
        service = _service(clock=lambda: next(times))
        first = service.snapshot()
        second = service.refresh(first, [DashboardSection.REALTIME])
        assert second.generated_at == BASE_TS + timedelta(seconds=30)

    def test_refresh_empty_sections_rejected(self):
        service = _service()
        first = service.snapshot()
        with pytest.raises(ValueError):
            service.refresh(first, [])

    def test_refresh_window_mismatch_rejected(self):
        service = _service()
        first = service.snapshot(AnalyticsWindow(sources=("a",)))
        with pytest.raises(ValueError):
            service.refresh(
                first,
                [DashboardSection.CONVERSION],
                window=AnalyticsWindow(sources=("b",)),
            )

    def test_refresh_reuses_previous_window(self):
        conv = FakeConversion()
        window = AnalyticsWindow(sources=("cam",))
        service = _service(conversion=conv)
        first = service.snapshot(window)
        service.refresh(first, [DashboardSection.CONVERSION])
        assert conv.calls[-1] == window

    def test_refresh_bad_previous_rejected(self):
        with pytest.raises(ValueError):
            _service().refresh(object(), [DashboardSection.CONVERSION])  # type: ignore[arg-type]

    def test_refresh_reflects_new_failure(self):
        zone = FakeZone()
        service = _service(zone=zone)
        first = service.snapshot()
        assert first.analytics_status is ComponentStatus.OPERATIONAL
        # Now the zone reader breaks; refreshing it degrades the merged view.
        zone.error = DataAccessError("db down")
        second = service.refresh(first, [DashboardSection.ZONE])
        assert second.zones is None
        assert second.analytics_status is ComponentStatus.DEGRADED
        assert second.storage_status is ComponentStatus.DEGRADED


# ──────────────────────────────────────────────────────────────
# Introspection & factory helper
# ──────────────────────────────────────────────────────────────
class TestServiceMisc:
    def test_refresh_interval_property(self):
        service = _service(config=DashboardConfig(refresh_interval_seconds=42.0))
        assert service.refresh_interval_seconds == 42.0
        assert service.snapshot().refresh_interval_seconds == 42.0

    def test_config_property(self):
        cfg = DashboardConfig(refresh_interval_seconds=7.0)
        assert _service(config=cfg).config is cfg

    def test_build_from_ports_returns_dashboard(self):
        dash = build_dashboard_from_ports(
            conversion=FakeConversion(),
            heatmap=FakeHeatmap(),
            dwell_time=FakeDwell(),
            zone=FakeZone(),
        )
        assert isinstance(dash, Dashboard)
        assert dash.snapshot().conversion is not None
