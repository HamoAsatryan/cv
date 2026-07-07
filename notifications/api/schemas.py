"""
notifications/api/schemas.py
----------------------------
Request/response schemas for the notification endpoints.

These Pydantic v2 models are the wire representation of the framework-free
:mod:`notifications.domain` value objects (and the
:class:`~notifications.templates.NotificationTemplate` /
:class:`~notifications.ports.ProviderInfo` descriptors). Each response schema
carries a ``from_domain`` adapter that projects a domain object onto its JSON
shape verbatim; the API mutates or recomputes nothing.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from business import Severity

from notifications.domain import (
    DeliveryAttempt,
    DeliveryStatus,
    Notification,
    NotificationCategory,
    NotificationChannel,
    NotificationStatus,
    TemplateFormat,
)
from notifications.ports import ProviderInfo
from notifications.templates import NotificationTemplate


class DeliveryAttemptResponse(BaseModel):
    """The public projection of a :class:`~notifications.domain.DeliveryAttempt`."""

    model_config = ConfigDict(frozen=True)

    attempt_number: int = Field(description="1-based index of the attempt.")
    channel: NotificationChannel = Field(description="Channel the attempt used.")
    provider_id: str = Field(description="Provider that made the attempt.")
    status: DeliveryStatus = Field(description="Whether the attempt succeeded.")
    detail: str = Field(description="Short outcome / failure reason.")
    occurred_at: datetime = Field(description="When the attempt was made (UTC).")
    is_success: bool = Field(description="Whether the attempt delivered.")

    @classmethod
    def from_domain(cls, attempt: DeliveryAttempt) -> "DeliveryAttemptResponse":
        """Project a domain :class:`DeliveryAttempt`."""
        return cls(
            attempt_number=attempt.attempt_number,
            channel=attempt.channel,
            provider_id=attempt.provider_id,
            status=attempt.status,
            detail=attempt.detail,
            occurred_at=attempt.occurred_at,
            is_success=attempt.is_success,
        )


class NotificationResponse(BaseModel):
    """The public projection of a :class:`~notifications.domain.Notification`."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    category: NotificationCategory
    severity: Severity
    channel: NotificationChannel
    subject: str
    body: str
    body_format: TemplateFormat
    status: NotificationStatus
    retry_count: int
    source: str
    source_event_type: str
    metadata: dict[str, str]
    last_error: Optional[str]
    is_delivered: bool
    created_at: datetime
    updated_at: datetime
    delivered_at: Optional[datetime]

    @classmethod
    def from_domain(cls, notification: Notification) -> "NotificationResponse":
        """Project a domain :class:`Notification` (without its attempt history)."""
        return cls(
            id=notification.notification_id,
            category=notification.category,
            severity=notification.severity,
            channel=notification.channel,
            subject=notification.subject,
            body=notification.body,
            body_format=notification.body_format,
            status=notification.status,
            retry_count=notification.retry_count,
            source=notification.source,
            source_event_type=notification.source_event_type,
            metadata=notification.metadata_map,
            last_error=notification.last_error,
            is_delivered=notification.is_delivered,
            created_at=notification.created_at,
            updated_at=notification.updated_at,
            delivered_at=notification.delivered_at,
        )


class NotificationListResponse(BaseModel):
    """A paginated page of notifications."""

    model_config = ConfigDict(frozen=True)

    items: list[NotificationResponse] = Field(
        description="The notifications on this page, newest first."
    )
    total: int = Field(description="Total notifications matching the filters.")
    limit: int = Field(description="The page size that was applied.")
    offset: int = Field(description="The offset that was applied.")


class TestNotificationRequest(BaseModel):
    """Body for ``POST /notifications/test``."""

    model_config = ConfigDict(frozen=True)

    title: str = Field(
        min_length=1, max_length=1024, description="Notification headline."
    )
    message: str = Field(
        min_length=1, description="Human-readable notification body."
    )
    provider: Optional[NotificationChannel] = Field(
        default=None,
        description=(
            "Channel to deliver the test through. Omit to use the platform's "
            "default routing for the test category."
        ),
    )
    severity: Severity = Field(
        default=Severity.INFO,
        description="Severity of the test notification.",
    )


class TestNotificationResponse(BaseModel):
    """The result of sending a test notification."""

    model_config = ConfigDict(frozen=True)

    notifications: list[NotificationResponse] = Field(
        description="The notifications that were created and delivered."
    )
    count: int = Field(description="How many notifications were produced.")

    @classmethod
    def from_domain(
        cls, notifications: tuple[Notification, ...]
    ) -> "TestNotificationResponse":
        """Project the engine's delivery result."""
        items = [NotificationResponse.from_domain(n) for n in notifications]
        return cls(notifications=items, count=len(items))


class TemplateResponse(BaseModel):
    """The public projection of a :class:`~notifications.templates.NotificationTemplate`."""

    model_config = ConfigDict(frozen=True)

    template_id: str
    name: str
    body_format: TemplateFormat
    subject_template: str
    body_template: str
    category: Optional[NotificationCategory]
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_domain(cls, template: NotificationTemplate) -> "TemplateResponse":
        """Project a domain :class:`NotificationTemplate`."""
        return cls(
            template_id=template.template_id,
            name=template.name,
            body_format=template.body_format,
            subject_template=template.subject_template,
            body_template=template.body_template,
            category=template.category,
            created_at=template.created_at,
            updated_at=template.updated_at,
        )


class ProviderResponse(BaseModel):
    """The public projection of a registered provider and its health."""

    model_config = ConfigDict(frozen=True)

    provider_id: str
    channel: NotificationChannel
    description: str
    healthy: bool = Field(description="Whether the provider is registered/available.")
    detail: str = Field(description="Short human-readable health detail.")

    @classmethod
    def from_domain(cls, info: ProviderInfo) -> "ProviderResponse":
        """
        Project a :class:`~notifications.ports.ProviderInfo`.

        A registered provider is reported healthy: it has been configured and is
        wired into the engine's routing. (Live remote reachability is not probed
        here — that would require contacting the external channel.)
        """
        return cls(
            provider_id=info.provider_id,
            channel=info.channel,
            description=info.description,
            healthy=True,
            detail="registered",
        )


__all__ = [
    "DeliveryAttemptResponse",
    "NotificationResponse",
    "NotificationListResponse",
    "TestNotificationRequest",
    "TestNotificationResponse",
    "TemplateResponse",
    "ProviderResponse",
]
