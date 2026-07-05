"""
api.middleware
--------------
Cross-cutting request/response plumbing. Middleware performs no domain work; it
keeps the routers focused on delegating to platform services.
"""

from __future__ import annotations

from api.middleware.request_context import (
    PROCESS_TIME_HEADER,
    REQUEST_ID_HEADER,
    RequestContextMiddleware,
)

__all__ = [
    "RequestContextMiddleware",
    "REQUEST_ID_HEADER",
    "PROCESS_TIME_HEADER",
]
