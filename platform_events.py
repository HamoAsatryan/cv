"""
platform_events.py
-------------------
The platform's *higher-level* event vocabulary, published onto the same
:class:`~event_bus.EventBus` the CV pipeline already uses.

``event_types.py`` defines the low-level computer-vision events
(``EntryEvent`` / ``ExitEvent`` / ``PurchaseEvent``). This module adds the
*business- and lifecycle-level* events that other subsystems already produce as
synchronous return values — a business rule evaluation, a recommendation report,
a runtime/camera/processing health check, a finished offline video analysis, and
the platform's own startup/shutdown — so that a downstream consumer (the
Notification & Automation Platform) can react to them purely off the bus, with
no polling.

Design intent:

* **Neutral & dependency-light** — this module lives at the repository root
  alongside ``event.py`` / ``event_types.py`` so that *any* layer may publish
  these events without importing a higher layer. The rich domain objects each
  event carries (``RuleEvaluation``, ``RecommendationReport``, ``HealthReport``,
  ``ComponentHealth``) are referenced **only** under ``TYPE_CHECKING``: with
  ``from __future__ import annotations`` the field annotations are never
  evaluated at runtime, so importing this module pulls in nothing but
  :class:`~event.Event` and can never create an import cycle with the
  subsystems that emit these events.
* **In-process** — like every bus event these are dispatched synchronously and
  in-process; the carried domain objects are frozen value objects, so handing
  one to a subscriber is safe. These events are deliberately *not* persisted by
  the storage bridge (which only mirrors CV events).
* **Additive** — introducing these types changes no existing behaviour; the
  frozen subsystems publish them as an extra, side-effect-free step.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from event import Event

if TYPE_CHECKING:
    from business import RuleEvaluation
    from recommendation import RecommendationReport
    from runtime.models import ComponentHealth, HealthReport


class PlatformEventType:
    """The ``event_type`` string constants for the platform-level events."""

    PLATFORM_STARTED = "platform.started"
    PLATFORM_STOPPED = "platform.stopped"
    BUSINESS_RULE_EVALUATED = "business.rule_evaluated"
    RECOMMENDATION_REPORTED = "recommendation.reported"
    RUNTIME_HEALTH_CHECKED = "runtime.health_checked"
    CAMERA_HEALTH_CHANGED = "camera.health_changed"
    PROCESSING_HEALTH_CHANGED = "processing.health_changed"
    VIDEO_ANALYSIS_COMPLETED = "video_analysis.completed"


@dataclass(slots=True, frozen=True, kw_only=True)
class PlatformStarted(Event):
    """The live platform finished starting up and is ready to serve."""

    event_type: str = PlatformEventType.PLATFORM_STARTED


@dataclass(slots=True, frozen=True, kw_only=True)
class PlatformStopped(Event):
    """The live platform was gracefully stopped."""

    event_type: str = PlatformEventType.PLATFORM_STOPPED


@dataclass(slots=True, frozen=True, kw_only=True)
class BusinessRuleEvaluated(Event):
    """
    The Business Rule Engine produced a :class:`~business.RuleEvaluation`.

    Attributes:
        evaluation: The immutable evaluation the engine returned this pass.
    """

    event_type: str = PlatformEventType.BUSINESS_RULE_EVALUATED
    evaluation: Optional["RuleEvaluation"] = None


@dataclass(slots=True, frozen=True, kw_only=True)
class RecommendationReported(Event):
    """
    The Recommendation Engine produced a :class:`~recommendation.RecommendationReport`.

    Attributes:
        report: The immutable recommendation report the engine returned.
    """

    event_type: str = PlatformEventType.RECOMMENDATION_REPORTED
    report: Optional["RecommendationReport"] = None


@dataclass(slots=True, frozen=True, kw_only=True)
class RuntimeHealthChecked(Event):
    """
    A runtime health supervision pass produced a :class:`~runtime.models.HealthReport`.

    Attributes:
        report: The fused health of every supervised component.
    """

    event_type: str = PlatformEventType.RUNTIME_HEALTH_CHECKED
    report: Optional["HealthReport"] = None


@dataclass(slots=True, frozen=True, kw_only=True)
class CameraHealthChanged(Event):
    """
    The cameras component's health transitioned to a new state.

    Attributes:
        component: The cameras :class:`~runtime.models.ComponentHealth`.
    """

    event_type: str = PlatformEventType.CAMERA_HEALTH_CHANGED
    component: Optional["ComponentHealth"] = None


@dataclass(slots=True, frozen=True, kw_only=True)
class ProcessingHealthChanged(Event):
    """
    The processing component's health transitioned to a new state.

    Attributes:
        component: The processing :class:`~runtime.models.ComponentHealth`.
    """

    event_type: str = PlatformEventType.PROCESSING_HEALTH_CHANGED
    component: Optional["ComponentHealth"] = None


@dataclass(slots=True, frozen=True, kw_only=True)
class VideoAnalysisCompleted(Event):
    """
    An offline video analysis reached a terminal (completed) state.

    Carries only primitive fields (never the ``video_analysis`` aggregate) so
    this neutral module never imports the Video Analysis context.

    Attributes:
        video_id: The uploaded video's identifier (string form).
        project_id: The owning project's identifier (string form).
        original_filename: The client-supplied filename, for display.
        status: The terminal status string (``"completed"`` / ``"failed"`` …).
        frames_processed: Frames processed by the run.
        events_published: Events published by the run.
    """

    event_type: str = PlatformEventType.VIDEO_ANALYSIS_COMPLETED
    video_id: str = ""
    project_id: str = ""
    original_filename: str = ""
    status: str = ""
    frames_processed: int = 0
    events_published: int = 0


__all__ = [
    "PlatformEventType",
    "PlatformStarted",
    "PlatformStopped",
    "BusinessRuleEvaluated",
    "RecommendationReported",
    "RuntimeHealthChecked",
    "CameraHealthChanged",
    "ProcessingHealthChanged",
    "VideoAnalysisCompleted",
]
