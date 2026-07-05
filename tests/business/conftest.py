"""
Shared builders for the Business Logic Layer tests.

These fixtures construct *valid* analytics value objects (``ConversionReport``,
``ZoneReport``, ``DwellTimeReport``, ``RealtimeSnapshot``) and the
``RuleContext`` that wraps them, so rules can be unit-tested in isolation — with
a hand-built context — without any storage, event bus, or analytics wiring. The
builders honour the analytics value objects' internal consistency invariants so
the tests exercise realistic reports.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from typing import Optional

import pytest

from analytics import (
    AnalyticsWindow,
    ConversionReport,
    DwellTimeReport,
    RealtimeSnapshot,
    SourceDwellTime,
    SourceZoneStatistics,
    ZoneReport,
    ZoneStatistics,
)

from storage import SQLiteEventRepository

from business import RuleContext

WINDOW = AnalyticsWindow()
EVALUATED_AT = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def repo():
    """A fresh in-memory SQLite event repository, closed on teardown."""
    repository = SQLiteEventRepository(":memory:")
    try:
        yield repository
    finally:
        repository.close()


def _percentile(values: Sequence[float], percentile: float) -> float:
    """Linear-interpolation percentile over a non-empty ascending sequence."""
    if not values:
        return 0.0
    if percentile <= 0:
        return values[0]
    if percentile >= 100:
        return values[-1]
    rank = (len(values) - 1) * percentile / 100.0
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return values[int(rank)]
    return values[low] * (high - rank) + values[high] * (rank - low)


ConversionBuilder = Callable[..., ConversionReport]
ZoneBuilder = Callable[..., ZoneReport]
DwellBuilder = Callable[..., DwellTimeReport]
ContextBuilder = Callable[..., RuleContext]


@pytest.fixture
def make_conversion() -> ConversionBuilder:
    def _make(
        visitors: int,
        purchases: int,
        *,
        exits: int = 0,
        window: AnalyticsWindow = WINDOW,
    ) -> ConversionReport:
        rate = (purchases / visitors) if visitors else 0.0
        return ConversionReport(
            window=window,
            visitors=visitors,
            purchases=purchases,
            exits=exits,
            conversion_rate=rate,
        )

    return _make


@pytest.fixture
def make_zones() -> ZoneBuilder:
    def _make(
        zones: dict[str, tuple[int, int, int]],
        *,
        window: AnalyticsWindow = WINDOW,
        considered: Optional[int] = None,
    ) -> ZoneReport:
        """Build a ZoneReport from ``{zone: (events, visitors, purchases)}``."""
        zoned = sum(events for events, _, _ in zones.values())
        stats = []
        for name in sorted(zones):
            events, visitors, purchases = zones[name]
            per_source = (
                SourceZoneStatistics(
                    source="cam",
                    event_count=events,
                    visitor_count=visitors,
                    purchase_count=purchases,
                ),
            )
            stats.append(
                ZoneStatistics(
                    zone=name,
                    event_count=events,
                    visitor_count=visitors,
                    purchase_count=purchases,
                    utilization=(events / zoned) if zoned else 0.0,
                    per_source=per_source,
                )
            )
        return ZoneReport(
            window=window,
            considered_events=considered if considered is not None else zoned,
            zoned_events=zoned,
            zones=tuple(stats),
        )

    return _make


@pytest.fixture
def make_dwell() -> DwellBuilder:
    def _make(
        samples: Sequence[float],
        *,
        window: AnalyticsWindow = WINDOW,
        percentiles: Sequence[float] = (50.0, 90.0, 95.0, 99.0),
        considered: Optional[int] = None,
    ) -> DwellTimeReport:
        ordered = sorted(float(s) for s in samples)
        count = len(ordered)
        if count == 0:
            return DwellTimeReport(
                window=window,
                considered_events=considered if considered is not None else 0,
                sample_count=0,
                total_seconds=0.0,
                average_seconds=0.0,
                median_seconds=0.0,
                minimum_seconds=0.0,
                maximum_seconds=0.0,
                percentiles=tuple((p, 0.0) for p in percentiles),
                per_source=(),
            )
        total = math.fsum(ordered)
        average = total / count
        median = _percentile(ordered, 50.0)
        per_source = (
            SourceDwellTime(
                source="cam",
                sample_count=count,
                total_seconds=total,
                average_seconds=average,
                minimum_seconds=ordered[0],
                maximum_seconds=ordered[-1],
                median_seconds=median,
            ),
        )
        return DwellTimeReport(
            window=window,
            considered_events=considered if considered is not None else count,
            sample_count=count,
            total_seconds=total,
            average_seconds=average,
            median_seconds=median,
            minimum_seconds=ordered[0],
            maximum_seconds=ordered[-1],
            percentiles=tuple((p, _percentile(ordered, p)) for p in percentiles),
            per_source=per_source,
        )

    return _make


@pytest.fixture
def make_realtime(
    make_conversion: ConversionBuilder,
    make_zones: ZoneBuilder,
    make_dwell: DwellBuilder,
) -> Callable[..., RealtimeSnapshot]:
    def _make(
        *,
        visitors: int = 0,
        purchases: int = 0,
        events_per_second: float = 0.0,
        processed_events: int = 0,
        window: AnalyticsWindow = WINDOW,
    ) -> RealtimeSnapshot:
        zones = make_zones({}, window=window)
        dwell = make_dwell([], window=window)
        conversion = make_conversion(visitors, purchases, window=window)
        considered = zones.considered_events
        return RealtimeSnapshot(
            captured_at=EVALUATED_AT,
            window=window,
            processed_events=max(processed_events, considered),
            considered_events=considered,
            last_event_timestamp=None,
            uptime_seconds=1.0,
            events_per_second=events_per_second,
            conversion=conversion,
            zones=zones,
            dwell=dwell,
        )

    return _make


@pytest.fixture
def make_context() -> ContextBuilder:
    def _make(
        *,
        conversion: Optional[ConversionReport] = None,
        dwell: Optional[DwellTimeReport] = None,
        zones: Optional[ZoneReport] = None,
        realtime: Optional[RealtimeSnapshot] = None,
        window: AnalyticsWindow = WINDOW,
        evaluated_at: datetime = EVALUATED_AT,
    ) -> RuleContext:
        return RuleContext(
            window=window,
            evaluated_at=evaluated_at,
            conversion=conversion,
            dwell=dwell,
            zones=zones,
            realtime=realtime,
        )

    return _make
