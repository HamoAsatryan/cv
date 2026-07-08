"""
notifications/api/dependencies.py
---------------------------------
FastAPI dependency-injection providers for the Notification API.

Authentication, the request-scoped unit of work, and the current user are reused
verbatim from :mod:`identity_api.dependencies` — the notification app stores the
wrapped :class:`~identity_api.container.IdentityContainer` on ``app.state`` under
the same key those providers read, so one transaction spans authentication,
authorization, and the request. This module adds only the notification-specific
pieces: resolving the
:class:`~notifications.api.container.NotificationContainer`, the session-bound
repositories, the shared :class:`~notifications.engine.NotificationEngine`, and a
platform-scoped authorization helper.

Notifications are a **platform-wide** resource — they are not owned by a single
project or organization — so authorization is resolved against every role the
caller holds across their organization memberships (plus the global super-admin
bypass), and the notification permission grants (see
:mod:`notifications.api.permissions`) decide the outcome.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from identity.domain.entities import User
from identity.domain.enums import Role
from identity.domain.permissions import Permission
from identity.errors import IdentityError
from identity_api.dependencies import ContainerDep, UowDep

from notifications.api.container import NotificationContainer
from notifications.engine import NotificationEngine
from notifications.repository import (
    SqlNotificationRepository,
    SqlTemplateRepository,
)

#: ``app.state`` attribute name for the notification container.
STATE_NOTIFICATION_CONTAINER = "notification_container"


def get_notification_container(request: Request) -> NotificationContainer:
    """Return the notification container stored on the application state."""
    container = getattr(request.app.state, STATE_NOTIFICATION_CONTAINER, None)
    if not isinstance(container, NotificationContainer):
        raise IdentityError("the notification container is not initialised")
    return container


NotificationContainerDep = Annotated[
    NotificationContainer, Depends(get_notification_container)
]


def get_notification_repository(
    notification_container: NotificationContainerDep, uow: UowDep
) -> SqlNotificationRepository:
    """Build the request-scoped notification repository bound to the unit of work."""
    return notification_container.notification_repository(uow.session)


NotificationRepositoryDep = Annotated[
    SqlNotificationRepository, Depends(get_notification_repository)
]


def get_template_repository(
    notification_container: NotificationContainerDep, uow: UowDep
) -> SqlTemplateRepository:
    """Build the request-scoped template repository bound to the unit of work."""
    return notification_container.template_repository(uow.session)


TemplateRepositoryDep = Annotated[
    SqlTemplateRepository, Depends(get_template_repository)
]


def get_notification_engine(
    notification_container: NotificationContainerDep,
) -> NotificationEngine:
    """Return the shared, long-lived notification engine."""
    return notification_container.engine


NotificationEngineDep = Annotated[
    NotificationEngine, Depends(get_notification_engine)
]


def authorize_notification(
    container: ContainerDep,
    uow: UowDep,
    *,
    user: User,
    permission: Permission,
) -> None:
    """
    Enforce that ``user`` holds ``permission`` on the notification platform.

    Notifications are platform-wide, so the caller's effective roles are the
    roles they hold across *all* their organization memberships. The decision is
    delegated to the authorization service (the global super admin bypasses the
    scope check entirely).
    """
    organizations = container.organization_service(uow.session)
    roles: list[Role] = []
    for organization in organizations.list_for_user(user.user_id):
        role = organizations.role_of(organization.organization_id, user.user_id)
        if role is not None:
            roles.append(role)
    container.authorization_service().require(
        permission, roles=roles, is_super_admin=user.is_super_admin
    )


__all__ = [
    "STATE_NOTIFICATION_CONTAINER",
    "get_notification_container",
    "get_notification_repository",
    "get_template_repository",
    "get_notification_engine",
    "authorize_notification",
    "NotificationContainerDep",
    "NotificationRepositoryDep",
    "TemplateRepositoryDep",
    "NotificationEngineDep",
]
