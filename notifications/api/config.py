"""
notifications/api/config.py
---------------------------
Presentation settings for the Notification Platform REST API.

Mirrors the shape of the identity, camera, and processing API settings (frozen
Pydantic v2, built via ``from_env``, no global singleton) but is an entirely
separate surface. It carries only presentation concerns — OpenAPI metadata and
the CORS toggle. Domain configuration (secrets, database URL) lives in
:class:`~identity.config.IdentityConfig`; notification wiring (providers, routing,
retry) lives in :class:`~notifications.config.NotificationConfig`; both are
injected separately.
"""

from __future__ import annotations

import os

from pydantic import BaseModel, ConfigDict, Field

#: Version of the Notification Platform REST API contract.
NOTIFICATION_API_VERSION: str = "1.0.0"

DEFAULT_TITLE: str = "Retail Intelligence Notification API"

DEFAULT_DESCRIPTION: str = (
    "Notification & Automation Platform for the Retail Intelligence Platform: "
    "browse the delivered notification history, inspect per-notification "
    "delivery attempts, retry failed deliveries, send a test notification, and "
    "list the configured templates and providers. Exposes JWT authentication "
    "and role-based access control. This surface also mounts the Identity & "
    "Multi-Tenant Foundation endpoints so a single deployment offers "
    "authentication, organizations, projects, and notifications. It is a thin "
    "adapter over the Notification Engine and contains no business logic."
)


class NotificationApiSettings(BaseModel):
    """
    Immutable presentation settings for the Notification API.

    Attributes:
        title: OpenAPI document title.
        version: The API contract version.
        description: OpenAPI description.
        docs_url: Swagger UI path (``None`` disables it).
        redoc_url: ReDoc path (``None`` disables it).
        openapi_url: OpenAPI schema path.
        root_path: ASGI root path when served behind a proxy prefix.
        enable_cors: Whether to enable a permissive CORS middleware.
    """

    model_config = ConfigDict(frozen=True)

    title: str = DEFAULT_TITLE
    version: str = Field(default=NOTIFICATION_API_VERSION)
    description: str = DEFAULT_DESCRIPTION
    docs_url: str | None = "/docs"
    redoc_url: str | None = "/redoc"
    openapi_url: str = "/openapi.json"
    root_path: str = ""
    enable_cors: bool = True

    @classmethod
    def from_env(
        cls, environ: dict[str, str] | None = None
    ) -> "NotificationApiSettings":
        """Build settings from environment variables (prefix ``RIP_NOTIFICATION_API_``)."""
        env = environ if environ is not None else dict(os.environ)
        overrides: dict[str, object] = {}
        if "RIP_NOTIFICATION_API_TITLE" in env:
            overrides["title"] = env["RIP_NOTIFICATION_API_TITLE"]
        if "RIP_NOTIFICATION_API_ROOT_PATH" in env:
            overrides["root_path"] = env["RIP_NOTIFICATION_API_ROOT_PATH"]
        if "RIP_NOTIFICATION_API_ENABLE_CORS" in env:
            overrides["enable_cors"] = env[
                "RIP_NOTIFICATION_API_ENABLE_CORS"
            ].strip().lower() in ("1", "true", "yes", "on")
        return cls.model_validate(overrides)


__all__ = [
    "NOTIFICATION_API_VERSION",
    "DEFAULT_TITLE",
    "DEFAULT_DESCRIPTION",
    "NotificationApiSettings",
]
