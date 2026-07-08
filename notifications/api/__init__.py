"""
notifications.api
-----------------
The Notification & Automation Platform REST API — a thin FastAPI adapter over
the Phase-1 :class:`~notifications.engine.NotificationEngine` and its persistence.

The surface mirrors the identity, camera, and processing API packages exactly:

* :mod:`~notifications.api.config` — presentation settings (OpenAPI metadata, CORS).
* :mod:`~notifications.api.permissions` — the ``notification:*`` RBAC vocabulary.
* :mod:`~notifications.api.container` — the composition root wrapping the Identity
  container and owning the notification engine.
* :mod:`~notifications.api.schemas` — the Pydantic v2 wire models.
* :mod:`~notifications.api.dependencies` — DI providers and the platform-scoped
  authorization helper.
* :mod:`~notifications.api.errors` — domain-exception -> HTTP mappings.
* :mod:`~notifications.api.router` — the endpoints (thin adapters, no business logic).
* :mod:`~notifications.api.factory` / :mod:`~notifications.api.app` — the app
  factory and ASGI entry point.

The API contains **no business logic**: it authenticates, authorizes, delegates
to the engine / repositories, and projects domain values onto response schemas.
"""

from __future__ import annotations

from notifications.api.config import NotificationApiSettings
from notifications.api.container import (
    NotificationContainer,
    build_notification_container,
)
from notifications.api.factory import create_notification_app

__all__ = [
    "NotificationApiSettings",
    "NotificationContainer",
    "build_notification_container",
    "create_notification_app",
]
