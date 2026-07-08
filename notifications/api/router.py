"""
notifications/api/router.py
---------------------------
The notification endpoints: list/read the delivered history, inspect a
notification's delivery attempts, retry a failed delivery, send a test
notification, and list the configured templates and providers.

Every handler is a thin adapter: it authenticates the caller (bearer token),
enforces the relevant ``notification:*`` permission on the platform, delegates to
the request-scoped repositories or the shared
:class:`~notifications.engine.NotificationEngine`, and projects the result onto a
response schema. No business logic lives here — delivery, retry, and routing are
the engine's responsibility.

Authorization is platform-scoped (notifications are not owned by a project):
reading, attempts, template listing, and provider listing require
``notification:read``; retry requires ``notification:retry``; sending a test
requires ``notification:send``.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Query, status

from business import Severity
from identity_api.dependencies import ContainerDep, CurrentUser, UowDep

from notifications.api.dependencies import (
    NotificationContainerDep,
    NotificationEngineDep,
    NotificationRepositoryDep,
    authorize_notification,
)
from notifications.api.permissions import (
    NOTIFICATION_READ,
    NOTIFICATION_RETRY,
    NOTIFICATION_SEND,
)
from notifications.api.schemas import (
    DeliveryAttemptResponse,
    NotificationListResponse,
    NotificationResponse,
    ProviderResponse,
    TemplateResponse,
    TestNotificationRequest,
    TestNotificationResponse,
)
from notifications.domain import (
    NotificationCategory,
    NotificationChannel,
    NotificationContext,
    NotificationStatus,
)
from notifications.errors import NotificationNotFoundError
from notifications.translation import NotificationRequest

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get(
    "",
    response_model=NotificationListResponse,
    summary="List notifications",
    description=(
        "List the delivered notification history, newest first, with optional "
        "filters and pagination (requires notification read permission)."
    ),
)
def list_notifications(
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    notifications: NotificationRepositoryDep,
    status_filter: NotificationStatus | None = Query(
        default=None, alias="status", description="Filter by lifecycle status."
    ),
    severity: Severity | None = Query(
        default=None, description="Filter by severity."
    ),
    provider: NotificationChannel | None = Query(
        default=None,
        description="Filter by delivery channel/provider (console, email, ...).",
    ),
    category: NotificationCategory | None = Query(
        default=None, description="Filter by notification category."
    ),
    created_after: datetime | None = Query(
        default=None, description="Only notifications created at/after this instant."
    ),
    created_before: datetime | None = Query(
        default=None, description="Only notifications created at/before this instant."
    ),
    limit: int = Query(default=100, ge=1, le=500, description="Page size."),
    offset: int = Query(default=0, ge=0, description="Number of rows to skip."),
) -> NotificationListResponse:
    """List the notification history the caller may read."""
    authorize_notification(
        container, uow, user=user, permission=NOTIFICATION_READ
    )
    items = notifications.list(
        status=status_filter,
        category=category,
        channel=provider,
        severity=severity,
        created_after=created_after,
        created_before=created_before,
        limit=limit,
        offset=offset,
    )
    total = notifications.count(
        status=status_filter,
        category=category,
        channel=provider,
        severity=severity,
        created_after=created_after,
        created_before=created_before,
    )
    return NotificationListResponse(
        items=[NotificationResponse.from_domain(n) for n in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/test",
    response_model=TestNotificationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Send a test notification",
    description=(
        "Render, persist, and synchronously deliver a test notification "
        "(requires notification send permission). Targets the given provider "
        "when supplied, otherwise the platform's default routing."
    ),
)
def send_test_notification(
    body: TestNotificationRequest,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    notification_container: NotificationContainerDep,
    engine: NotificationEngineDep,
) -> TestNotificationResponse:
    """Send a test notification through the engine."""
    authorize_notification(
        container, uow, user=user, permission=NOTIFICATION_SEND
    )
    request = NotificationRequest(
        category=NotificationCategory.TEST,
        severity=body.severity,
        context=NotificationContext(
            title=body.title,
            summary=body.message,
            occurred_at=notification_container.identity.clock.now(),
            severity=body.severity,
        ),
    )
    if body.provider is not None:
        results = engine.send_via(request, body.provider)
    else:
        results = engine.send_now(request)
    return TestNotificationResponse.from_domain(results)


@router.get(
    "/templates",
    response_model=list[TemplateResponse],
    summary="List templates",
    description=(
        "List the effective notification templates — the built-in defaults "
        "layered with any persisted operator overrides (requires notification "
        "read permission)."
    ),
)
def list_templates(
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    notification_container: NotificationContainerDep,
) -> list[TemplateResponse]:
    """List the effective notification templates."""
    authorize_notification(
        container, uow, user=user, permission=NOTIFICATION_READ
    )
    effective = notification_container.effective_templates(uow.session)
    return [TemplateResponse.from_domain(t) for t in effective]


@router.get(
    "/providers",
    response_model=list[ProviderResponse],
    summary="List providers",
    description=(
        "List the registered delivery providers and their health (requires "
        "notification read permission)."
    ),
)
def list_providers(
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    engine: NotificationEngineDep,
) -> list[ProviderResponse]:
    """List the registered providers and their health."""
    authorize_notification(
        container, uow, user=user, permission=NOTIFICATION_READ
    )
    return [ProviderResponse.from_domain(info) for info in engine.provider_infos()]


@router.get(
    "/{notification_id}",
    response_model=NotificationResponse,
    summary="Get a notification",
    description="Fetch one notification (requires notification read permission).",
)
def get_notification(
    notification_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    notifications: NotificationRepositoryDep,
) -> NotificationResponse:
    """Fetch a single notification the caller may read."""
    authorize_notification(
        container, uow, user=user, permission=NOTIFICATION_READ
    )
    notification = notifications.get(notification_id)
    if notification is None:
        raise NotificationNotFoundError(
            f"no notification with id {notification_id}"
        )
    return NotificationResponse.from_domain(notification)


@router.get(
    "/{notification_id}/attempts",
    response_model=list[DeliveryAttemptResponse],
    summary="List delivery attempts",
    description=(
        "List a notification's delivery attempts in order (requires "
        "notification read permission)."
    ),
)
def list_attempts(
    notification_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    notifications: NotificationRepositoryDep,
) -> list[DeliveryAttemptResponse]:
    """List a notification's delivery attempts."""
    authorize_notification(
        container, uow, user=user, permission=NOTIFICATION_READ
    )
    notification = notifications.get(notification_id)
    if notification is None:
        raise NotificationNotFoundError(
            f"no notification with id {notification_id}"
        )
    return [
        DeliveryAttemptResponse.from_domain(a) for a in notification.attempts
    ]


@router.post(
    "/{notification_id}/retry",
    response_model=NotificationResponse,
    summary="Retry a notification",
    description=(
        "Re-deliver a failed (or dead-lettered) notification through its channel "
        "(requires notification retry permission). Retrying an already-delivered "
        "notification is a conflict."
    ),
)
def retry_notification(
    notification_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    notifications: NotificationRepositoryDep,
    engine: NotificationEngineDep,
) -> NotificationResponse:
    """Retry delivering a failed notification."""
    authorize_notification(
        container, uow, user=user, permission=NOTIFICATION_RETRY
    )
    notification = notifications.get(notification_id)
    if notification is None:
        raise NotificationNotFoundError(
            f"no notification with id {notification_id}"
        )
    return NotificationResponse.from_domain(engine.retry(notification))


__all__ = ["router"]
