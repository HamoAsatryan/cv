"""
notifications/repository.py
---------------------------
The SQLAlchemy adapters implementing the notification persistence ports, bound
to a request session and mapping ORM rows to the framework-free domain
aggregates (and back).

``SqlNotificationRepository`` keeps the ``notifications`` row and its
``notification_delivery_attempts`` children in sync: :meth:`add` inserts both,
and :meth:`update` re-writes the attempt rows from the aggregate (attempts only
ever grow, so a delete-and-reinsert is both correct and cheap).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import Select, delete, func, select
from sqlalchemy.orm import Session

from business import Severity
from identity.infrastructure.mapping import ensure_utc

from notifications.domain import (
    DeliveryAttempt,
    DeliveryStatus,
    Notification,
    NotificationCategory,
    NotificationChannel,
    NotificationStatus,
    TemplateFormat,
)
from notifications.orm import (
    DeliveryAttemptORM,
    NotificationORM,
    NotificationTemplateORM,
)
from notifications.ports import NotificationRepository, TemplateRepository
from notifications.templates import NotificationTemplate


def _attempt_to_domain(row: DeliveryAttemptORM) -> DeliveryAttempt:
    return DeliveryAttempt(
        attempt_number=row.attempt_number,
        channel=NotificationChannel(row.channel),
        provider_id=row.provider_id,
        status=DeliveryStatus(row.status),
        detail=row.detail,
        occurred_at=ensure_utc(row.occurred_at),
    )


def _to_domain(
    row: NotificationORM, attempts: tuple[DeliveryAttemptORM, ...]
) -> Notification:
    return Notification(
        notification_id=UUID(row.id),
        category=NotificationCategory(row.category),
        severity=Severity(row.severity),
        channel=NotificationChannel(row.channel),
        subject=row.subject,
        body=row.body,
        body_format=TemplateFormat(row.body_format),
        source=row.source,
        source_event_type=row.source_event_type,
        status=NotificationStatus(row.status),
        retry_count=row.retry_count,
        metadata=tuple(row.metadata_json.items()),
        last_error=row.last_error,
        created_at=ensure_utc(row.created_at),
        updated_at=ensure_utc(row.updated_at),
        delivered_at=(
            ensure_utc(row.delivered_at) if row.delivered_at is not None else None
        ),
        attempts=tuple(
            _attempt_to_domain(attempt)
            for attempt in sorted(attempts, key=lambda a: a.attempt_number)
        ),
    )


class SqlNotificationRepository(NotificationRepository):
    """A SQLAlchemy-backed notification repository."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def _row_values(self, notification: Notification) -> dict[str, object]:
        return {
            "id": str(notification.notification_id),
            "category": notification.category.value,
            "severity": notification.severity.value,
            "channel": notification.channel.value,
            "subject": notification.subject,
            "body": notification.body,
            "body_format": notification.body_format.value,
            "source": notification.source,
            "source_event_type": notification.source_event_type,
            "status": notification.status.value,
            "retry_count": notification.retry_count,
            "metadata_json": notification.metadata_map,
            "last_error": notification.last_error,
            "created_at": notification.created_at,
            "updated_at": notification.updated_at,
            "delivered_at": notification.delivered_at,
        }

    def _write_attempts(self, notification: Notification) -> None:
        self._session.execute(
            delete(DeliveryAttemptORM).where(
                DeliveryAttemptORM.notification_id
                == str(notification.notification_id)
            )
        )
        for attempt in notification.attempts:
            self._session.add(
                DeliveryAttemptORM(
                    notification_id=str(notification.notification_id),
                    attempt_number=attempt.attempt_number,
                    channel=attempt.channel.value,
                    provider_id=attempt.provider_id,
                    status=attempt.status.value,
                    detail=attempt.detail,
                    occurred_at=attempt.occurred_at,
                )
            )

    def add(self, notification: Notification) -> None:
        self._session.add(NotificationORM(**self._row_values(notification)))
        self._session.flush()
        self._write_attempts(notification)
        self._session.flush()

    def update(self, notification: Notification) -> None:
        row = self._session.get(NotificationORM, str(notification.notification_id))
        if row is None:
            self.add(notification)
            return
        for key, value in self._row_values(notification).items():
            setattr(row, key, value)
        self._write_attempts(notification)
        self._session.flush()

    def _attempts_for(
        self, notification_id: str
    ) -> tuple[DeliveryAttemptORM, ...]:
        stmt = select(DeliveryAttemptORM).where(
            DeliveryAttemptORM.notification_id == notification_id
        )
        return tuple(self._session.execute(stmt).scalars())

    def get(self, notification_id: UUID) -> Optional[Notification]:
        row = self._session.get(NotificationORM, str(notification_id))
        if row is None:
            return None
        return _to_domain(row, self._attempts_for(str(notification_id)))

    def _apply_filters(
        self,
        stmt: "Select[Any]",
        *,
        status: Optional[NotificationStatus],
        category: Optional[NotificationCategory],
        channel: Optional[NotificationChannel],
        severity: Optional[Severity],
        created_after: Optional[datetime],
        created_before: Optional[datetime],
    ) -> "Select[Any]":
        if status is not None:
            stmt = stmt.where(NotificationORM.status == status.value)
        if category is not None:
            stmt = stmt.where(NotificationORM.category == category.value)
        if channel is not None:
            stmt = stmt.where(NotificationORM.channel == channel.value)
        if severity is not None:
            stmt = stmt.where(NotificationORM.severity == severity.value)
        if created_after is not None:
            stmt = stmt.where(NotificationORM.created_at >= created_after)
        if created_before is not None:
            stmt = stmt.where(NotificationORM.created_at <= created_before)
        return stmt

    def list(
        self,
        *,
        status: Optional[NotificationStatus] = None,
        category: Optional[NotificationCategory] = None,
        channel: Optional[NotificationChannel] = None,
        severity: Optional[Severity] = None,
        created_after: Optional[datetime] = None,
        created_before: Optional[datetime] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Notification]:
        stmt = self._apply_filters(
            select(NotificationORM),
            status=status,
            category=category,
            channel=channel,
            severity=severity,
            created_after=created_after,
            created_before=created_before,
        )
        stmt = (
            stmt.order_by(NotificationORM.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = tuple(self._session.execute(stmt).scalars())
        return [
            _to_domain(row, self._attempts_for(row.id)) for row in rows
        ]

    def count(
        self,
        *,
        status: Optional[NotificationStatus] = None,
        category: Optional[NotificationCategory] = None,
        channel: Optional[NotificationChannel] = None,
        severity: Optional[Severity] = None,
        created_after: Optional[datetime] = None,
        created_before: Optional[datetime] = None,
    ) -> int:
        stmt = self._apply_filters(
            select(func.count()).select_from(NotificationORM),
            status=status,
            category=category,
            channel=channel,
            severity=severity,
            created_after=created_after,
            created_before=created_before,
        )
        return int(self._session.execute(stmt).scalar_one())


def _template_to_domain(row: NotificationTemplateORM) -> NotificationTemplate:
    return NotificationTemplate(
        template_id=row.id,
        name=row.name,
        body_format=TemplateFormat(row.body_format),
        subject_template=row.subject_template,
        body_template=row.body_template,
        category=(
            NotificationCategory(row.category) if row.category is not None else None
        ),
        created_at=ensure_utc(row.created_at),
        updated_at=ensure_utc(row.updated_at),
    )


class SqlTemplateRepository(TemplateRepository):
    """A SQLAlchemy-backed notification-template repository."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, template: NotificationTemplate) -> None:
        self._session.add(
            NotificationTemplateORM(
                id=template.template_id,
                name=template.name,
                body_format=template.body_format.value,
                subject_template=template.subject_template,
                body_template=template.body_template,
                category=(
                    template.category.value
                    if template.category is not None
                    else None
                ),
                created_at=template.created_at,
                updated_at=template.updated_at,
            )
        )
        self._session.flush()

    def get(self, template_id: str) -> Optional[NotificationTemplate]:
        row = self._session.get(NotificationTemplateORM, template_id)
        return _template_to_domain(row) if row is not None else None

    def update(self, template: NotificationTemplate) -> None:
        row = self._session.get(NotificationTemplateORM, template.template_id)
        if row is None:
            self.add(template)
            return
        row.name = template.name
        row.body_format = template.body_format.value
        row.subject_template = template.subject_template
        row.body_template = template.body_template
        row.category = (
            template.category.value if template.category is not None else None
        )
        row.updated_at = template.updated_at
        self._session.flush()

    def remove(self, template_id: str) -> None:
        self._session.execute(
            delete(NotificationTemplateORM).where(
                NotificationTemplateORM.id == template_id
            )
        )

    def list(self) -> list[NotificationTemplate]:
        stmt = select(NotificationTemplateORM).order_by(NotificationTemplateORM.id)
        return [
            _template_to_domain(row)
            for row in self._session.execute(stmt).scalars()
        ]


__all__ = ["SqlNotificationRepository", "SqlTemplateRepository"]
