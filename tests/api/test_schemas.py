"""
tests/api/test_schemas.py
-------------------------
Unit tests for the response schema projections (``from_domain`` adapters).

These construct real platform value objects and assert the schema projects them
verbatim — no HTTP, no platform, just the pure adapter logic.
"""

from __future__ import annotations

from datetime import datetime, timezone

from analytics import (
    AnalyticsWindow,
    ConversionReport,
    DwellTimeReport,
    HeatmapGrid,
    HeatmapReport,
    SourceZoneStatistics,
    ZoneReport,
    ZoneStatistics,
)
from business import RuleCategory, RuleResult, Severity
from recommendation import (
    Recommendation,
    RecommendationCategory,
    RecommendationReport,
    SuggestedAction,
)

from api.schemas.analytics import (
    ConversionReportSchema,
    DwellTimeReportSchema,
    HeatmapReportSchema,
    ZoneReportSchema,
)
from api.schemas.business import RuleResultSchema
from api.schemas.common import AnalyticsWindowSchema
from api.schemas.recommendations import (
    RecommendationReportSchema,
    RecommendationSchema,
)


def _utc() -> datetime:
    return datetime(2026, 1, 1, tzinfo=timezone.utc)


class TestWindowSchema:
    def test_projects_window(self) -> None:
        window = AnalyticsWindow(sources=("cam_a", "cam_b"))
        schema = AnalyticsWindowSchema.from_domain(window)
        assert schema.sources == ["cam_a", "cam_b"]
        assert schema.time_from is None


class TestConversionSchema:
    def test_projects_conversion(self) -> None:
        report = ConversionReport(
            window=AnalyticsWindow(),
            visitors=10,
            purchases=3,
            exits=2,
            conversion_rate=0.3,
        )
        schema = ConversionReportSchema.from_domain(report)
        assert schema.visitors == 10
        assert schema.purchases == 3
        assert schema.conversion_rate == 0.3
        assert schema.conversion_percentage == 30.0


class TestDwellSchema:
    def test_projects_empty_dwell(self) -> None:
        report = DwellTimeReport(
            window=AnalyticsWindow(),
            considered_events=0,
            sample_count=0,
            total_seconds=0.0,
            average_seconds=0.0,
            median_seconds=0.0,
            minimum_seconds=0.0,
            maximum_seconds=0.0,
            percentiles=((50.0, 0.0), (90.0, 0.0)),
            per_source=(),
        )
        schema = DwellTimeReportSchema.from_domain(report)
        assert schema.is_empty is True
        assert [p.percentile for p in schema.percentiles] == [50.0, 90.0]
        assert schema.per_source == []


class TestHeatmapSchema:
    def test_projects_cells(self) -> None:
        grid = HeatmapGrid(min_x=0, min_y=0, max_x=10, max_y=10, cols=2, rows=2)
        report = HeatmapReport(
            grid=grid,
            window=AnalyticsWindow(),
            cells=((0, 1), (2, 0)),
            considered_events=3,
            positioned_events=3,
        )
        schema = HeatmapReportSchema.from_domain(report)
        assert schema.cells == [[0, 1], [2, 0]]
        assert schema.max_count == 2
        assert schema.total_count == 3
        assert schema.grid.cols == 2


class TestZoneSchema:
    def test_projects_busiest_zone_name(self) -> None:
        stats = ZoneStatistics(
            zone="cashier",
            event_count=5,
            visitor_count=5,
            purchase_count=2,
            utilization=1.0,
            per_source=(SourceZoneStatistics("indoor_camera", 5, 5, 2),),
        )
        report = ZoneReport(
            window=AnalyticsWindow(),
            considered_events=5,
            zoned_events=5,
            zones=(stats,),
        )
        schema = ZoneReportSchema.from_domain(report)
        assert schema.busiest_zone == "cashier"
        assert schema.zone_names == ["cashier"]
        assert schema.zones[0].utilization_percentage == 100.0


class TestRuleResultSchema:
    def test_projects_metrics_as_map(self) -> None:
        result = RuleResult(
            rule_id="queue_congestion",
            rule_name="Queue Congestion",
            category=RuleCategory.OPERATIONS,
            severity=Severity.HIGH,
            message="cashier is congested",
            created_at=_utc(),
            window=AnalyticsWindow(),
            subject="cashier",
            metrics=(("visitors", 10.0),),
        )
        schema = RuleResultSchema.from_domain(result)
        assert schema.metrics == {"visitors": 10.0}
        assert schema.severity is Severity.HIGH
        assert schema.subject == "cashier"


class TestRecommendationSchema:
    def _recommendation(self, severity: Severity, priority: int) -> Recommendation:
        return Recommendation(
            recommendation_id=f"rec-{priority}",
            title="Open a checkout",
            description="Reduce the queue",
            severity=severity,
            priority=priority,
            category=RecommendationCategory.CHECKOUT,
            confidence=0.8,
            rationale="queue congestion detected",
            supporting_rule_ids=("queue_congestion",),
            created_at=_utc(),
            suggested_actions=(SuggestedAction("a1", "open register 2"),),
            metadata=(("subject", "cashier"),),
        )

    def test_projects_recommendation(self) -> None:
        rec = self._recommendation(Severity.HIGH, 100)
        schema = RecommendationSchema.from_domain(rec)
        assert schema.metadata == {"subject": "cashier"}
        assert schema.suggested_actions[0].action_id == "a1"
        assert schema.supporting_rule_ids == ["queue_congestion"]

    def test_report_filtered_view_reuses_recommendations(self) -> None:
        low = self._recommendation(Severity.LOW, 10)
        high = self._recommendation(Severity.HIGH, 100)
        report = RecommendationReport(
            generated_at=_utc(),
            recommendations=(low, high),
            executed_provider_ids=("p",),
        )
        schema = RecommendationReportSchema.from_domain(
            report, recommendations=(high,)
        )
        assert schema.is_empty is False
        assert len(schema.recommendations) == 1
        assert schema.recommendations[0].severity is Severity.HIGH
        # worst_severity is computed from the full report, unchanged.
        assert schema.worst_severity is Severity.HIGH
