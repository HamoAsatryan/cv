"""
notifications/translation.py
----------------------------
Translates the platform's bus events into notification *requests*.

This module is the boundary where the Notification Platform *consumes* the
existing outputs of the upstream layers (a rule evaluation, a recommendation
report, a health report, a finished video analysis, a lifecycle transition) and
turns them into ``(category, severity, context)`` requests. It computes no
analytics of its own — it only reads the frozen value objects each event
carries and shapes them for routing and rendering.

The mapping realises the specification's policies: queue congestion, a camera
going offline, a runtime crash, a high-severity recommendation, a finished video
analysis, and business-rule findings each become a request in the matching
:class:`~notifications.domain.NotificationCategory`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from business import RuleResult, Severity
from recommendation import Recommendation
from runtime.models import ComponentHealth, ComponentStatus

from event import Event
from notifications.domain import NotificationCategory, NotificationContext
from platform_events import (
    BusinessRuleEvaluated,
    CameraHealthChanged,
    PlatformStarted,
    PlatformStopped,
    ProcessingHealthChanged,
    RecommendationReported,
    RuntimeHealthChecked,
    VideoAnalysisCompleted,
)

#: The severity a high-severity recommendation must reach to escalate.
HIGH_SEVERITY_THRESHOLD: Severity = Severity.HIGH

_STATUS_SEVERITY: dict[ComponentStatus, Severity] = {
    ComponentStatus.HEALTHY: Severity.INFO,
    ComponentStatus.UNKNOWN: Severity.INFO,
    ComponentStatus.DEGRADED: Severity.MEDIUM,
    ComponentStatus.UNHEALTHY: Severity.CRITICAL,
}


@dataclass(frozen=True, slots=True)
class NotificationRequest:
    """
    An immutable request to raise one notification.

    Attributes:
        category: The :class:`NotificationCategory` that routes it.
        severity: The :class:`~business.Severity` of the underlying event.
        context: The :class:`NotificationContext` a template renders against.
    """

    category: NotificationCategory
    severity: Severity
    context: NotificationContext


def _event_time(event: Event) -> datetime:
    ts = event.timestamp
    if ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)
    return ts


def _result_context(result: RuleResult, occurred_at: datetime) -> NotificationContext:
    return NotificationContext(
        title=f"Business rule triggered: {result.rule_name}",
        summary=result.message,
        occurred_at=occurred_at,
        severity=result.severity,
        camera=result.subject,
        rule=result.rule_name,
        metrics=result.metrics,
    )


def _recommendation_context(
    rec: Recommendation, occurred_at: datetime
) -> NotificationContext:
    return NotificationContext(
        title=rec.title,
        summary=rec.description,
        occurred_at=occurred_at,
        severity=rec.severity,
        recommendation=rec.title,
        rule=", ".join(rec.supporting_rule_ids) or None,
        extra=rec.metadata,
    )


def _translate_business(event: BusinessRuleEvaluated) -> tuple[NotificationRequest, ...]:
    evaluation = event.evaluation
    if evaluation is None:
        return ()
    occurred_at = _event_time(event)
    requests: list[NotificationRequest] = []
    for result in evaluation.results:
        requests.append(
            NotificationRequest(
                category=NotificationCategory.BUSINESS_RULE_TRIGGERED,
                severity=result.severity,
                context=_result_context(result, occurred_at),
            )
        )
    if evaluation.failed_rule_ids:
        requests.append(
            NotificationRequest(
                category=NotificationCategory.BUSINESS_RULE_FAILURE,
                severity=Severity.HIGH,
                context=NotificationContext(
                    title="Business rules failed to evaluate",
                    summary=(
                        "The following rules raised while evaluating: "
                        + ", ".join(evaluation.failed_rule_ids)
                    ),
                    occurred_at=occurred_at,
                    severity=Severity.HIGH,
                    rule=", ".join(evaluation.failed_rule_ids),
                ),
            )
        )
    return tuple(requests)


def _translate_recommendation(
    event: RecommendationReported,
) -> tuple[NotificationRequest, ...]:
    report = event.report
    if report is None:
        return ()
    occurred_at = _event_time(event)
    requests: list[NotificationRequest] = []
    for rec in report.recommendations:
        if rec.severity.is_at_least(HIGH_SEVERITY_THRESHOLD):
            category = NotificationCategory.HIGH_SEVERITY_RECOMMENDATION
        else:
            category = NotificationCategory.RECOMMENDATION
        requests.append(
            NotificationRequest(
                category=category,
                severity=rec.severity,
                context=_recommendation_context(rec, occurred_at),
            )
        )
    return tuple(requests)


def _translate_runtime_health(
    event: RuntimeHealthChecked,
) -> tuple[NotificationRequest, ...]:
    report = event.report
    if report is None:
        return ()
    overall = report.overall
    if overall is ComponentStatus.HEALTHY or overall is ComponentStatus.UNKNOWN:
        return ()
    occurred_at = _event_time(event)
    severity = _STATUS_SEVERITY[overall]
    category = (
        NotificationCategory.RUNTIME_CRASHED
        if overall is ComponentStatus.UNHEALTHY
        else NotificationCategory.RUNTIME_HEALTH
    )
    detail = "; ".join(
        f"{c.name}={c.status.value}"
        for c in report.components
        if c.status is not ComponentStatus.HEALTHY
    )
    return (
        NotificationRequest(
            category=category,
            severity=severity,
            context=NotificationContext(
                title=f"Runtime health {overall.value}",
                summary=detail or "The runtime reported a degraded state.",
                occurred_at=occurred_at,
                severity=severity,
            ),
        ),
    )


def _translate_camera_health(
    event: CameraHealthChanged,
) -> tuple[NotificationRequest, ...]:
    return _component_health(
        event.component,
        event=event,
        category=NotificationCategory.CAMERA_OFFLINE,
        title="Camera offline",
    )


def _translate_processing_health(
    event: ProcessingHealthChanged,
) -> tuple[NotificationRequest, ...]:
    return _component_health(
        event.component,
        event=event,
        category=NotificationCategory.QUEUE_CONGESTION,
        title="Processing queue congestion",
    )


def _component_health(
    component: ComponentHealth | None,
    *,
    event: Event,
    category: NotificationCategory,
    title: str,
) -> tuple[NotificationRequest, ...]:
    if component is None or component.status is ComponentStatus.HEALTHY:
        return ()
    severity = _STATUS_SEVERITY.get(component.status, Severity.MEDIUM)
    return (
        NotificationRequest(
            category=category,
            severity=severity,
            context=NotificationContext(
                title=title,
                summary=component.detail,
                occurred_at=_event_time(event),
                severity=severity,
                camera=component.name,
            ),
        ),
    )


def _translate_video(event: VideoAnalysisCompleted) -> tuple[NotificationRequest, ...]:
    return (
        NotificationRequest(
            category=NotificationCategory.VIDEO_ANALYSIS_FINISHED,
            severity=Severity.INFO,
            context=NotificationContext(
                title=f"Video analysis {event.status}",
                summary=(
                    f"Analysis of {event.original_filename or event.video_id} "
                    f"finished with status {event.status}."
                ),
                occurred_at=_event_time(event),
                severity=Severity.INFO,
                project=event.project_id or None,
                extra=(
                    ("video_id", event.video_id),
                    ("frames_processed", str(event.frames_processed)),
                    ("events_published", str(event.events_published)),
                ),
            ),
        ),
    )


def _translate_started(event: PlatformStarted) -> tuple[NotificationRequest, ...]:
    return (
        NotificationRequest(
            category=NotificationCategory.PLATFORM_STARTED,
            severity=Severity.INFO,
            context=NotificationContext(
                title="Platform started",
                summary="The live platform finished starting up.",
                occurred_at=_event_time(event),
                severity=Severity.INFO,
            ),
        ),
    )


def _translate_stopped(event: PlatformStopped) -> tuple[NotificationRequest, ...]:
    return (
        NotificationRequest(
            category=NotificationCategory.PLATFORM_STOPPED,
            severity=Severity.INFO,
            context=NotificationContext(
                title="Platform stopped",
                summary="The live platform was gracefully stopped.",
                occurred_at=_event_time(event),
                severity=Severity.INFO,
            ),
        ),
    )


#: The event types the engine subscribes to, mapped to their translators.
def translate(event: Event) -> tuple[NotificationRequest, ...]:
    """Translate a platform bus ``event`` into zero or more requests."""
    if isinstance(event, BusinessRuleEvaluated):
        return _translate_business(event)
    if isinstance(event, RecommendationReported):
        return _translate_recommendation(event)
    if isinstance(event, RuntimeHealthChecked):
        return _translate_runtime_health(event)
    if isinstance(event, CameraHealthChanged):
        return _translate_camera_health(event)
    if isinstance(event, ProcessingHealthChanged):
        return _translate_processing_health(event)
    if isinstance(event, VideoAnalysisCompleted):
        return _translate_video(event)
    if isinstance(event, PlatformStarted):
        return _translate_started(event)
    if isinstance(event, PlatformStopped):
        return _translate_stopped(event)
    return ()


__all__ = ["NotificationRequest", "translate", "HIGH_SEVERITY_THRESHOLD"]
