"""
identity_api/factory.py
-----------------------
The Identity API application factory.

:func:`create_identity_app` assembles a fully-wired :class:`~fastapi.FastAPI`
app for the Identity & Multi-Tenant Foundation. It is a *separate* surface from
the frozen analytics ``api`` package — it imports neither and modifies neither.

Like the analytics factory, it owns the lifecycle of its backing
:class:`~identity_api.container.IdentityContainer` through a FastAPI *lifespan*:
a container is built (and its SQLite schema created) on startup and disposed on
shutdown, and stored on ``app.state`` for the dependency providers. There is no
module-level singleton — every call produces an independent app, so tests inject
their own container.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from identity.config import IdentityConfig

from identity_api.config import IdentityApiSettings
from identity_api.container import IdentityContainer, build_container
from identity_api.dependencies import STATE_CONTAINER, STATE_SETTINGS
from identity_api.errors import register_exception_handlers
from identity_api.routers import ALL_ROUTERS

#: OpenAPI tag descriptions surfaced in the generated documentation.
TAGS_METADATA: list[dict[str, str]] = [
    {"name": "auth", "description": "Registration, login, logout, token refresh."},
    {"name": "users", "description": "The authenticated user's own profile."},
    {"name": "organizations", "description": "Organizations (tenants) and members."},
    {"name": "projects", "description": "Projects within an organization and members."},
]


def create_identity_app(
    *,
    settings: IdentityApiSettings | None = None,
    container: IdentityContainer | None = None,
    config: IdentityConfig | None = None,
) -> FastAPI:
    """
    Build a fully-wired Identity FastAPI application.

    Args:
        settings: Presentation settings (defaults to
            :meth:`IdentityApiSettings.from_env`).
        container: An already-built container to adopt. When supplied, the
            caller owns its lifecycle — the app uses it but does not dispose it
            on shutdown. Intended for tests and embedding.
        config: Identity configuration used to build and *own* a container when
            none is injected. ``None`` uses :meth:`IdentityConfig.from_env`.

    Returns:
        A configured :class:`~fastapi.FastAPI` app whose lifespan builds/starts
        the container on startup and disposes an owned container on shutdown.
    """
    resolved_settings = (
        settings if settings is not None else IdentityApiSettings.from_env()
    )
    owns_container = container is None

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        active = container if container is not None else build_container(config)
        app.state.__setattr__(STATE_CONTAINER, active)
        try:
            yield
        finally:
            if owns_container:
                active.close()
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

    app.state.__setattr__(STATE_SETTINGS, resolved_settings)

    if resolved_settings.enable_cors:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    register_exception_handlers(app)

    for router in ALL_ROUTERS:
        app.include_router(router)

    return app


__all__ = ["create_identity_app", "TAGS_METADATA"]
