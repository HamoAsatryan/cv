"""
api/config.py
-------------
The REST API's immutable settings model and metadata constants.

The Application Layer (PLATFORM_ARCHITECTURE §1.6 "UI Layer", realised here as a
REST adapter) is a thin adapter over :class:`~composition.RetailIntelligencePlatform`.
This module holds only *presentation* configuration — the OpenAPI metadata and
the CORS toggle — plus the API's own version constants. It deliberately carries
no storage, analytics, business, or recommendation configuration: the platform
owns all of that, and the API never constructs a subsystem itself.

:class:`ApiSettings` is a frozen Pydantic v2 model so it validates its own
inputs and can be built from the environment via :meth:`ApiSettings.from_env`
without any global singleton — a fresh instance is injected wherever it is
needed (Dependency Injection).
"""

from __future__ import annotations

import os

from pydantic import BaseModel, ConfigDict, Field

#: Semantic version of the REST API contract itself (the surface this package
#: exposes), independent of the platform build it adapts.
API_VERSION: str = "1.0.0"

#: Version of the underlying Retail Intelligence Platform build being adapted.
PLATFORM_VERSION: str = "1.0.0"

#: The API's human-readable title, surfaced in the OpenAPI document.
DEFAULT_TITLE: str = "Retail Intelligence Platform API"

#: The API's OpenAPI description.
DEFAULT_DESCRIPTION: str = (
    "REST adapter over the Retail Intelligence Platform. Exposes the "
    "platform's dashboard, analytics, business-rule evaluation, and "
    "recommendation capabilities as read-only JSON endpoints. The API is a "
    "pure adapter: it computes no analytics, evaluates no rule, and generates "
    "no recommendation of its own — every response is produced by the platform."
)


class ApiSettings(BaseModel):
    """
    Immutable REST-API presentation settings.

    Attributes:
        title: OpenAPI document title.
        version: The API contract version (defaults to :data:`API_VERSION`).
        description: OpenAPI description.
        docs_url: Swagger UI path (``None`` disables it).
        redoc_url: ReDoc path (``None`` disables it).
        openapi_url: OpenAPI schema path.
        root_path: ASGI root path when served behind a proxy prefix.
        enable_cors: Whether to enable a permissive CORS middleware.
    """

    model_config = ConfigDict(frozen=True)

    title: str = DEFAULT_TITLE
    version: str = Field(default=API_VERSION)
    description: str = DEFAULT_DESCRIPTION
    docs_url: str | None = "/docs"
    redoc_url: str | None = "/redoc"
    openapi_url: str = "/openapi.json"
    root_path: str = ""
    enable_cors: bool = True

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> "ApiSettings":
        """
        Build settings from environment variables (prefix ``RIP_API_``).

        Recognised keys: ``RIP_API_TITLE``, ``RIP_API_DESCRIPTION``,
        ``RIP_API_ROOT_PATH``, ``RIP_API_ENABLE_CORS`` (``true``/``false``).
        Unset variables fall back to the model defaults.

        Args:
            environ: Environment mapping to read (defaults to ``os.environ``).

        Returns:
            A validated :class:`ApiSettings`.
        """
        env = environ if environ is not None else dict(os.environ)
        overrides: dict[str, object] = {}
        if "RIP_API_TITLE" in env:
            overrides["title"] = env["RIP_API_TITLE"]
        if "RIP_API_DESCRIPTION" in env:
            overrides["description"] = env["RIP_API_DESCRIPTION"]
        if "RIP_API_ROOT_PATH" in env:
            overrides["root_path"] = env["RIP_API_ROOT_PATH"]
        if "RIP_API_ENABLE_CORS" in env:
            overrides["enable_cors"] = env["RIP_API_ENABLE_CORS"].strip().lower() in (
                "1",
                "true",
                "yes",
                "on",
            )
        return cls.model_validate(overrides)


__all__ = [
    "API_VERSION",
    "PLATFORM_VERSION",
    "DEFAULT_TITLE",
    "DEFAULT_DESCRIPTION",
    "ApiSettings",
]
