"""Unit tests for translating platform bus events into notification requests."""

from __future__ import annotations

from datetime import datetime, timezone

from analytics import AnalyticsWindow
from business import (
    RuleCategory,
    RuleEvaluation,
    RuleResult,
    Severity,
)
from recommendation import (
    Recommendation,
    RecommendationCategory,
    RecommendationReport,
)
from runtime.models import ComponentHealth, ComponentStatus, HealthReport

from notifications.domain import NotificationCategory
from notifications.translation import translate
from platform_events import (
    BusinessRuleEvaluated,
    CameraHealthChanged,
    PlatformStarted,
    ProcessingHealthChanged,
    RecommendationReported,
    RuntimeHealthChecked,
    VideoAnalysisCompleted,
)

UTC = timezone.utc
NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _rule_result(severity: Severity = Severity.HIGH) -> RuleResult:
    return RuleResult(
        rule_id="queue_congestion",
        rule_name="Queue congestion",
        category=RuleCategory.OPERATIONS,
        severity=severity,
        message="Queue is congested",
        created_at=NOW,
        window=AnalyticsWindow(),
        subject="camera:1",
        metrics=(("queue_depth", 10.0),),
    )


def _recommendation(severity: Severity) -> Recommendation:
    return Recommendation(
        recommendation_id="open_checkout",
        title="Open another checkout",
        description="Reduce the queue by opening a lane",
        severity=severity,
        priority=5,
        category=RecommendationCategory.CHECKOUT,
        confidence=0.9,
        rationale="Queue depth is high",
        supporting_rule_ids=("queue_congestion",),
        created_at=NOW,
    )


class TestBusinessTranslation:
    def test_each_result_becomes_a_triggered_request(self) -> None:
        evaluation = RuleEvaluation(
            window=AnalyticsWindow(),
            evaluated_at=NOW,
            results=(_rule_result(),),
            executed_rule_ids=("queue_congestion",),
        )
        requests = translate(BusinessRuleEvaluated(source="business", evaluation=evaluation))
        assert len(requests) == 1
        assert requests[0].category is NotificationCategory.BUSINESS_RULE_TRIGGERED
        assert requests[0].severity is Severity.HIGH
        assert requests[0].context.camera == "camera:1"

    def test_failed_rules_produce_failure_request(self) -> None:
        evaluation = RuleEvaluation(
            window=AnalyticsWindow(),
            evaluated_at=NOW,
            results=(),
            executed_rule_ids=(),
            failed_rule_ids=("broken_rule",),
        )
        requests = translate(BusinessRuleEvaluated(source="business", evaluation=evaluation))
        assert [r.category for r in requests] == [
            NotificationCategory.BUSINESS_RULE_FAILURE
        ]

    def test_none_evaluation_yields_nothing(self) -> None:
        assert translate(BusinessRuleEvaluated(source="business")) == ()


class TestRecommendationTranslation:
    def test_high_severity_routes_to_high_category(self) -> None:
        report = RecommendationReport(
            generated_at=NOW, recommendations=(_recommendation(Severity.CRITICAL),)
        )
        requests = translate(RecommendationReported(source="reco", report=report))
        assert requests[0].category is NotificationCategory.HIGH_SEVERITY_RECOMMENDATION

    def test_low_severity_routes_to_plain_recommendation(self) -> None:
        report = RecommendationReport(
            generated_at=NOW, recommendations=(_recommendation(Severity.LOW),)
        )
        requests = translate(RecommendationReported(source="reco", report=report))
        assert requests[0].category is NotificationCategory.RECOMMENDATION


class TestHealthTranslation:
    def test_unhealthy_runtime_is_crash(self) -> None:
        report = HealthReport(
            checked_at=NOW,
            components=(
                ComponentHealth("processing", ComponentStatus.UNHEALTHY, "down", NOW),
            ),
        )
        requests = translate(RuntimeHealthChecked(source="runtime", report=report))
        assert requests[0].category is NotificationCategory.RUNTIME_CRASHED
        assert requests[0].severity is Severity.CRITICAL

    def test_healthy_runtime_is_silent(self) -> None:
        report = HealthReport(
            checked_at=NOW,
            components=(
                ComponentHealth("processing", ComponentStatus.HEALTHY, "ok", NOW),
            ),
        )
        assert translate(RuntimeHealthChecked(source="runtime", report=report)) == ()

    def test_camera_offline(self) -> None:
        component = ComponentHealth("cameras", ComponentStatus.UNHEALTHY, "offline", NOW)
        requests = translate(CameraHealthChanged(source="runtime", component=component))
        assert requests[0].category is NotificationCategory.CAMERA_OFFLINE

    def test_processing_congestion(self) -> None:
        component = ComponentHealth("processing", ComponentStatus.DEGRADED, "backlog", NOW)
        requests = translate(
            ProcessingHealthChanged(source="runtime", component=component)
        )
        assert requests[0].category is NotificationCategory.QUEUE_CONGESTION
        assert requests[0].severity is Severity.MEDIUM


class TestLifecycleAndVideoTranslation:
    def test_platform_started(self) -> None:
        requests = translate(PlatformStarted(source="runtime"))
        assert requests[0].category is NotificationCategory.PLATFORM_STARTED

    def test_video_completed(self) -> None:
        event = VideoAnalysisCompleted(
            source="video_analysis",
            video_id="v1",
            project_id="p1",
            original_filename="clip.mp4",
            status="completed",
            frames_processed=100,
            events_published=5,
        )
        requests = translate(event)
        assert requests[0].category is NotificationCategory.VIDEO_ANALYSIS_FINISHED
        assert requests[0].context.project == "p1"
