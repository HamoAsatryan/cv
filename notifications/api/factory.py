"""
notifications/api/factory.py
----------------------------
The Notification API application factory.

:func:`create_notification_app` assembles a fully-wired :class:`~fastapi.FastAPI`
app that exposes the Notification Platform surface **and** mounts the Identity &
Multi-Tenant Foundation routers (auth, users, organizations, projects), so a
single deployment offers authentication, tenancy, and notifications. It is a
separate surface from the frozen analytics ``api`` package and the other API
packages — it imports no other app factory — and reuses the Identity API's
public routers and error handlers without changing them.

Like the other factories it owns the lifecycle of its backing
:class:`~notifications.api.container.NotificationContainer` through a FastAPI
*lifespan*: the container is built (and its schema created) on startup and
disposed on shutdown, and stored on ``app.state`` for the dependency providers.
There is no module-level singleton — every call produces an independent app, so
tests inject their own container.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from identity.config import IdentityConfig
from identity_api.config import IdentityApiSettings
from identity_api.dependencies import STATE_CONTAINER, STATE_SETTINGS
from identity_api.routers import ALL_ROUTERS as IDENTITY_ROUTERS

from notifications.api.config import NotificationApiSettings
from notifications.api.container import (
    NotificationContainer,
    build_notification_container,
)
from notifications.api.dependencies import STATE_NOTIFICATION_CONTAINER
from notifications.api.errors import register_exception_handlers
from notifications.api.router import router as notification_router

#: OpenAPI tag descriptions surfaced in the generated documentation.
TAGS_METADATA: list[dict[str, str]] = [
    {"name": "auth", "description": "Registration, login, logout, token refresh."},
    {"name": "users", "description": "The authenticated user's own profile."},
    {"name": "organizations", "description": "Organizations (tenants) and members."},
    {"name": "projects", "description": "Projects within an organization and members."},
    {
        "name": "notifications",
        "description": (
            "The Notification & Automation Platform: browse the delivered "
            "notification history and delivery attempts, retry failed "
            "deliveries, send a test notification, and list templates and "
            "providers."
        ),
    },
]


def create_notification_app(
    *,
    settings: NotificationApiSettings | None = None,
    container: NotificationContainer | None = None,
    config: IdentityConfig | None = None,
) -> FastAPI:
    """
    Build a fully-wired Notification FastAPI application.

    Args:
        settings: Presentation settings (defaults to
            :meth:`NotificationApiSettings.from_env`).
        container: An already-built notification container to adopt. When
            supplied, the caller owns its lifecycle — the app uses it but does
            not dispose it on shutdown. Intended for tests and embedding.
        config: Identity configuration used to build and *own* a container when
            none is injected. ``None`` uses :meth:`IdentityConfig.from_env`.

    Returns:
        A configured :class:`~fastapi.FastAPI` app whose lifespan builds the
        container on startup and disposes an owned container on shutdown.
    """
    resolved_settings = (
        settings if settings is not None else NotificationApiSettings.from_env()
    )
    owns_container = container is None

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        active = (
            container
            if container is not None
            else build_notification_container(config)
        )
        app.state.__setattr__(STATE_NOTIFICATION_CONTAINER, active)
        app.state.__setattr__(STATE_CONTAINER, active.identity)
        try:
            yield
        finally:
            if owns_container:
                active.close()
            app.state.__setattr__(STATE_NOTIFICATION_CONTAINER, None)
            app.state.__setattr__(STATE_CONTAINER, None)

    app = FastAPI(
        title=resolved_settings.title,
        version=resolved_settings.version,
        description=resolved_settings.description,
        docs_url=resolved_settings.docs_url,
        redoc_url=resolved_settings.redoc_url,
        openapi_url=resolved_settings.openapi_url,
        root_path=resolved_settings.root_path,
        openapi_tags=TAGS_METADATA,
        lifespan=lifespan,
    )

    # The mounted identity dependencies read their own presentation settings.
    app.state.__setattr__(STATE_SETTINGS, IdentityApiSettings())

    if resolved_settings.enable_cors:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    register_exception_handlers(app)

    for identity_router in IDENTITY_ROUTERS:
        app.include_router(identity_router)
    app.include_router(notification_router)

    return app


__all__ = ["create_notification_app", "TAGS_METADATA"]
