"""
api.schemas
-----------
Pydantic v2 *response* schemas: the wire representation of the platform's
immutable domain value objects.

Each schema is a pure projection — it carries a ``from_domain`` adapter that
maps a platform value object onto its JSON shape and never recomputes anything.
Grouped by endpoint family: analytics, dashboard, business, recommendations,
health, and system.
"""

from __future__ import annotations

from api.schemas.analytics import (
    ConversionReportSchema,
    DwellTimeReportSchema,
    HeatmapGridSchema,
    HeatmapReportSchema,
    PercentileSchema,
    RealtimeSnapshotSchema,
    SourceDwellTimeSchema,
    SourceZoneStatisticsSchema,
    ZoneReportSchema,
    ZoneStatisticsSchema,
)
from api.schemas.business import RuleEvaluationSchema, RuleResultSchema
from api.schemas.common import AnalyticsWindowSchema
from api.schemas.dashboard import DashboardSnapshotSchema
from api.schemas.health import ComponentHealth, HealthSchema, OverallHealth
from api.schemas.recommendations import (
    RecommendationReportSchema,
    RecommendationSchema,
    SuggestedActionSchema,
)
from api.schemas.system import (
    SubsystemToggleSchema,
    SystemInfoSchema,
    SystemStatusSchema,
)

__all__ = [
    "AnalyticsWindowSchema",
    "ConversionReportSchema",
    "DwellTimeReportSchema",
    "PercentileSchema",
    "SourceDwellTimeSchema",
    "HeatmapGridSchema",
    "HeatmapReportSchema",
    "ZoneReportSchema",
    "ZoneStatisticsSchema",
    "SourceZoneStatisticsSchema",
    "RealtimeSnapshotSchema",
    "DashboardSnapshotSchema",
    "RuleEvaluationSchema",
    "RuleResultSchema",
    "RecommendationReportSchema",
    "RecommendationSchema",
    "SuggestedActionSchema",
    "HealthSchema",
    "ComponentHealth",
    "OverallHealth",
    "SystemInfoSchema",
    "SystemStatusSchema",
    "SubsystemToggleSchema",
]
