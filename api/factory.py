"""
api/factory.py
--------------
The application factory: assembles a fully-wired :class:`~fastapi.FastAPI` app.

This is the API layer's own small composition root. It owns exactly one thing
the routers must never touch: the lifecycle of the underlying
:class:`~composition.RetailIntelligencePlatform`. A FastAPI *lifespan* builds and
starts the platform on startup and gracefully closes it on shutdown (flushing
buffered events), storing it on ``app.state`` for the dependency providers to
read. There is no module-level singleton — every call to :func:`create_app`
produces an independent app, which is what lets tests inject their own platform.

The API never constructs a subsystem itself: it either builds the whole platform
through the ``composition`` public entry point (:func:`~composition.build_platform`)
or adopts a platform the caller injected. Everything downstream is reached only
through the platform's public accessors.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from composition import (
    PlatformConfig,
    RetailIntelligencePlatform,
    build_platform,
)

from api.config import ApiSettings
from api.dependencies import (
    STATE_PLATFORM,
    STATE_SETTINGS,
    STATE_STARTED_MONOTONIC,
)
from api.errors import register_exception_handlers
from api.middleware import RequestContextMiddleware
from api.routers import ALL_ROUTERS

#: OpenAPI tag descriptions, surfaced in the generated documentation.
TAGS_METADATA: list[dict[str, str]] = [
    {"name": "health", "description": "Liveness and component-health probes."},
    {"name": "dashboard", "description": "Aggregated dashboard snapshots."},
    {"name": "analytics", "description": "Conversion, dwell, heatmap, zone, realtime."},
    {"name": "business", "description": "Business rule evaluation."},
    {"name": "recommendations", "description": "Actionable recommendations."},
    {"name": "system", "description": "Platform build info and lifecycle status."},
]


def create_app(
    *,
    settings: ApiSettings | None = None,
    platform: RetailIntelligencePlatform | None = None,
    platform_config: PlatformConfig | None = None,
) -> FastAPI:
    """
    Build a fully-wired FastAPI application.

    Args:
        settings: Presentation settings (defaults to :meth:`ApiSettings.from_env`).
        platform: An already-constructed platform to adopt. When supplied, the
            caller owns its lifecycle — the app starts it (idempotently) but does
            not close it on shutdown. Intended for tests and embedding.
        platform_config: Configuration used to build and *own* a platform when
            none is injected. ``None`` uses the all-defaults
            :class:`~composition.PlatformConfig`.

    Returns:
        A configured :class:`~fastapi.FastAPI` app. Its lifespan builds/starts
        the platform on startup and closes an owned platform on shutdown.
    """
    resolved_settings = settings if settings is not None else ApiSettings.from_env()
    owns_platform = platform is None

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # ── startup ────────────────────────────────────────────────────────
        if platform is not None:
            active = platform.start()  # idempotent if already running
        else:
            active = build_platform(platform_config, start=True)
        app.state.__setattr__(STATE_PLATFORM, active)
        app.state.__setattr__(STATE_STARTED_MONOTONIC, time.monotonic())
        try:
            yield
        finally:
            # ── shutdown ─────────────────────────────────────────────────────
            if owns_platform:
                active.close()
            app.state.__setattr__(STATE_PLATFORM, None)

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

    # Presentation settings are always available (even before the lifespan runs)
    # so dependency providers can read them deterministically.
    app.state.__setattr__(STATE_SETTINGS, resolved_settings)
    app.state.__setattr__(STATE_STARTED_MONOTONIC, time.monotonic())

    if resolved_settings.enable_cors:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=False,
            allow_methods=["GET"],
            allow_headers=["*"],
        )
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)

    for router in ALL_ROUTERS:
        app.include_router(router)

    return app


__all__ = ["create_app", "TAGS_METADATA"]
