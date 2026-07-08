"""
notifications/domain.py
-----------------------
The Notification & Automation Platform's framework-free domain: the channel /
category / status enumerations, the :class:`NotificationContext` that carries the
template variables, the :class:`RenderedMessage` a provider delivers, the
:class:`DeliveryAttempt` value object, and the :class:`Notification` aggregate
itself.

Design intent (mirrors the Business / Recommendation / Video-Analysis domains):

* **Immutable & thread-safe** — every model is a frozen, slotted dataclass; the
  :class:`Notification` aggregate's lifecycle methods return **new** instances
  rather than mutating in place, so a notification is a value with a small,
  explicit state machine (see :class:`NotificationStatus`). This matters because
  a notification is produced and mutated on the synchronous EventBus dispatch
  thread and simultaneously read by the REST layer.
* **Backend-neutral** — the models reference only :class:`~business.Severity`
  (reused, never re-invented) and standard-library types. No SMTP, HTTP,
  database, or event-bus type appears here.
* **Deterministic** — collections are normalised to tuples so equality and
  ordering are stable across runs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import Enum
from typing import Optional
from uuid import UUID, uuid4

from business import Severity


class NotificationChannel(str, Enum):
    """A delivery channel a notification can be routed to."""

    CONSOLE = "console"
    WEBHOOK = "webhook"
    EMAIL = "email"
    TELEGRAM = "telegram"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


class NotificationCategory(str, Enum):
    """
    The semantic kind of a notification — the key a routing policy maps to one
    or more channels.

    The built-in categories cover the platform's event sources and the example
    policies in the specification (queue congestion → Telegram, camera offline →
    email, and so on). ``TEST`` backs the manual "send a test notification"
    endpoint.
    """

    QUEUE_CONGESTION = "queue_congestion"
    CAMERA_OFFLINE = "camera_offline"
    RUNTIME_CRASHED = "runtime_crashed"
    HIGH_SEVERITY_RECOMMENDATION = "high_severity_recommendation"
    VIDEO_ANALYSIS_FINISHED = "video_analysis_finished"
    BUSINESS_RULE_FAILURE = "business_rule_failure"
    BUSINESS_RULE_TRIGGERED = "business_rule_triggered"
    RECOMMENDATION = "recommendation"
    RUNTIME_HEALTH = "runtime_health"
    PLATFORM_STARTED = "platform_started"
    PLATFORM_STOPPED = "platform_stopped"
    TEST = "test"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


class NotificationStatus(str, Enum):
    """
    The lifecycle state of a persisted notification.

    ::

        CREATED ──deliver ok──▶ DELIVERED
           │
           ├──deliver fails, retries remain──▶ FAILED ──retry──▶ (CREATED)
           └──retries exhausted─────────────▶ DEAD_LETTER
    """

    CREATED = "created"
    DELIVERED = "delivered"
    FAILED = "failed"
    DEAD_LETTER = "dead_letter"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value

    @property
    def is_terminal(self) -> bool:
        """Whether the status is a resting state (no further delivery expected)."""
        return self in (NotificationStatus.DELIVERED, NotificationStatus.DEAD_LETTER)


class DeliveryStatus(str, Enum):
    """The outcome of a single delivery attempt."""

    SUCCESS = "success"
    FAILURE = "failure"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


class TemplateFormat(str, Enum):
    """The rendered body format a provider transmits."""

    PLAIN = "plain"
    HTML = "html"
    MARKDOWN = "markdown"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


@dataclass(frozen=True, slots=True)
class NotificationContext:
    """
    The immutable variables a template renders against.

    Carries the specification's template variables — ``camera``, ``project``,
    ``organization``, ``rule``, ``recommendation``, ``severity``, ``time``,
    ``metrics`` — plus a headline ``title`` / ``summary`` and free-form
    ``extra`` pairs. All fields are optional so a context can be built from any
    event source.

    Attributes:
        title: Short headline for the notification.
        summary: Human-readable description of what happened.
        occurred_at: Timezone-aware UTC instant the source event occurred.
        severity: The :class:`~business.Severity`, if applicable.
        camera: The camera / source identifier, if applicable.
        project: The owning project, if applicable.
        organization: The owning organization, if applicable.
        rule: The business rule id / name, if applicable.
        recommendation: The recommendation id / title, if applicable.
        metrics: Ascending ``(name, value)`` numeric evidence pairs.
        extra: Ascending ``(key, value)`` free-form string pairs.
    """

    title: str
    summary: str
    occurred_at: datetime
    severity: Optional[Severity] = None
    camera: Optional[str] = None
    project: Optional[str] = None
    organization: Optional[str] = None
    rule: Optional[str] = None
    recommendation: Optional[str] = None
    metrics: tuple[tuple[str, float], ...] = ()
    extra: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "metrics",
            tuple(
                sorted(
                    ((str(name), float(value)) for name, value in self.metrics),
                    key=lambda pair: pair[0],
                )
            ),
        )
        object.__setattr__(
            self,
            "extra",
            tuple(
                sorted(
                    ((str(key), str(value)) for key, value in self.extra),
                    key=lambda pair: pair[0],
                )
            ),
        )
        if not self.title:
            raise ValueError("title must be a non-empty string")
        if self.occurred_at.tzinfo is None:
            raise ValueError("occurred_at must be timezone-aware")
        for name, value in self.metrics:
            if not math.isfinite(value):
                raise ValueError(f"metric {name!r} must be finite")

    def _metrics_text(self) -> str:
        """Render the metrics as a compact ``name=value`` list."""
        return ", ".join(f"{name}={value:g}" for name, value in self.metrics)

    def variables(self) -> dict[str, str]:
        """
        Project onto the ``{name: value}`` mapping templates substitute against.

        Every variable is a string (missing values render as an empty string),
        so a template never fails on an absent field.
        """
        variables: dict[str, str] = {
            "title": self.title,
            "summary": self.summary,
            "time": self.occurred_at.isoformat(),
            "severity": self.severity.value if self.severity is not None else "",
            "camera": self.camera or "",
            "project": self.project or "",
            "organization": self.organization or "",
            "rule": self.rule or "",
            "recommendation": self.recommendation or "",
            "metrics": self._metrics_text(),
        }
        for key, value in self.extra:
            variables.setdefault(key, value)
        return variables


@dataclass(frozen=True, slots=True)
class RenderedMessage:
    """
    A fully-rendered message ready to hand to a provider.

    Attributes:
        channel: The :class:`NotificationChannel` this message targets.
        subject: The rendered subject / title line.
        body: The rendered body.
        body_format: The :class:`TemplateFormat` the body is in.
    """

    channel: NotificationChannel
    subject: str
    body: str
    body_format: TemplateFormat


@dataclass(frozen=True, slots=True)
class DeliveryAttempt:
    """
    An immutable record of one attempt to deliver a notification.

    Attributes:
        attempt_number: 1-based index of the attempt within a notification.
        channel: The channel the attempt was made over.
        provider_id: The provider that made the attempt.
        status: Whether the attempt succeeded or failed.
        detail: A short human-readable outcome / failure reason.
        occurred_at: Timezone-aware UTC instant of the attempt.
    """

    attempt_number: int
    channel: NotificationChannel
    provider_id: str
    status: DeliveryStatus
    detail: str
    occurred_at: datetime

    def __post_init__(self) -> None:
        if self.attempt_number < 1:
            raise ValueError("attempt_number must be >= 1")
        if self.occurred_at.tzinfo is None:
            raise ValueError("occurred_at must be timezone-aware")

    @property
    def is_success(self) -> bool:
        """Whether this attempt delivered successfully."""
        return self.status is DeliveryStatus.SUCCESS


@dataclass(frozen=True, slots=True)
class Notification:
    """
    The notification aggregate: one message routed to one channel, with its
    delivery lifecycle and attempt history.

    A category that routes to several channels produces several notifications
    (one per channel), each tracking its own status, retry count, and attempts.

    Lifecycle methods return copies rather than mutating, so the aggregate stays
    a value with the :class:`NotificationStatus` state machine.

    Attributes:
        notification_id: Stable unique identity (UUID).
        category: The :class:`NotificationCategory` that triggered it.
        severity: The :class:`~business.Severity` of the underlying event.
        channel: The target :class:`NotificationChannel`.
        subject: The rendered subject line.
        body: The rendered body.
        body_format: The :class:`TemplateFormat` of ``body``.
        status: The current :class:`NotificationStatus`.
        retry_count: Number of *retries* made so far (0 on the first attempt).
        source: The originating event ``source`` string.
        source_event_type: The originating event ``event_type`` string.
        metadata: Ascending ``(key, value)`` context pairs (the rendered
            template variables), preserved for the history view.
        last_error: The most recent failure reason, if any.
        created_at: UTC time the notification was created.
        updated_at: UTC time of the last mutation.
        delivered_at: UTC time it was delivered, if ever.
        attempts: The :class:`DeliveryAttempt` history, in order.
    """

    notification_id: UUID
    category: NotificationCategory
    severity: Severity
    channel: NotificationChannel
    subject: str
    body: str
    body_format: TemplateFormat
    source: str
    source_event_type: str
    status: NotificationStatus = NotificationStatus.CREATED
    retry_count: int = 0
    metadata: tuple[tuple[str, str], ...] = ()
    last_error: Optional[str] = None
    created_at: datetime = field(default_factory=lambda: datetime.min)
    updated_at: datetime = field(default_factory=lambda: datetime.min)
    delivered_at: Optional[datetime] = None
    attempts: tuple[DeliveryAttempt, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "attempts", tuple(self.attempts))
        object.__setattr__(
            self,
            "metadata",
            tuple(
                sorted(
                    ((str(key), str(value)) for key, value in self.metadata),
                    key=lambda pair: pair[0],
                )
            ),
        )
        if not self.subject:
            raise ValueError("subject must be a non-empty string")
        if self.retry_count < 0:
            raise ValueError("retry_count must not be negative")

    # ── Derived views ─────────────────────────────────────────────────────
    @property
    def metadata_map(self) -> dict[str, str]:
        """The metadata as a plain ``{key: value}`` dict (a fresh copy)."""
        return {key: value for key, value in self.metadata}

    @property
    def is_delivered(self) -> bool:
        """Whether the notification reached the ``DELIVERED`` state."""
        return self.status is NotificationStatus.DELIVERED

    def message(self) -> RenderedMessage:
        """Return the rendered message this notification would deliver."""
        return RenderedMessage(
            channel=self.channel,
            subject=self.subject,
            body=self.body,
            body_format=self.body_format,
        )

    # ── Lifecycle transitions ─────────────────────────────────────────────
    def with_attempt(
        self, attempt: DeliveryAttempt, *, now: datetime
    ) -> "Notification":
        """
        Return a copy that records ``attempt``.

        The retry counter tracks *retries*: it stays 0 on the first attempt and
        increments on each subsequent one.
        """
        return replace(
            self,
            attempts=(*self.attempts, attempt),
            retry_count=max(0, len(self.attempts)),
            updated_at=now,
        )

    def mark_delivered(self, *, now: datetime) -> "Notification":
        """Return a copy in the ``DELIVERED`` state."""
        return replace(
            self,
            status=NotificationStatus.DELIVERED,
            last_error=None,
            delivered_at=now,
            updated_at=now,
        )

    def mark_failed(self, reason: str, *, now: datetime) -> "Notification":
        """Return a copy in the (retryable) ``FAILED`` state carrying ``reason``."""
        return replace(
            self,
            status=NotificationStatus.FAILED,
            last_error=reason,
            updated_at=now,
        )

    def mark_dead_letter(self, reason: str, *, now: datetime) -> "Notification":
        """Return a copy in the terminal ``DEAD_LETTER`` state (retries spent)."""
        return replace(
            self,
            status=NotificationStatus.DEAD_LETTER,
            last_error=reason,
            updated_at=now,
        )


def new_notification_id() -> UUID:
    """Generate a fresh notification identifier."""
    return uuid4()


__all__ = [
    "NotificationChannel",
    "NotificationCategory",
    "NotificationStatus",
    "DeliveryStatus",
    "TemplateFormat",
    "NotificationContext",
    "RenderedMessage",
    "DeliveryAttempt",
    "Notification",
    "new_notification_id",
]
