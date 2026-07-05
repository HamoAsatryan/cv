"""
zones/api/errors.py
-------------------
The Zone API's error surface.

It reuses the Camera API's handlers verbatim (which themselves reuse the Identity
handlers, so authentication → ``401``, authorization → ``403``, unknown
user/organization/project/camera → ``404``, conflicts → ``409``, ``ValueError``
→ ``422`` for invalid geometry/coordinates, and the sanitised ``500`` catch-all
all behave identically) and then layers the Zones context's own mappings on top:

* :class:`~zones.errors.ZoneNotFoundError` → ``404 Not Found``;
* :class:`~zones.errors.ZoneAlreadyExistsError` → ``409 Conflict``;
* any remaining :class:`~zones.errors.ZoneError` → ``500`` (sanitised).

Because Starlette resolves an exception to the most specific registered handler
by walking its MRO, the precise zone handlers win over the camera/identity base
handlers and the generic catch-all.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from cameras.api.errors import (
    register_exception_handlers as register_camera_handlers,
)
from identity_api.errors import ErrorResponse

from zones.errors import (
    ZoneAlreadyExistsError,
    ZoneError,
    ZoneNotFoundError,
)

logger = logging.getLogger(__name__)


def _json_error(status_code: int, detail: str, error_type: str) -> JSONResponse:
    body = ErrorResponse(
        detail=detail, error_type=error_type, status_code=status_code
    )
    return JSONResponse(status_code=status_code, content=jsonable_encoder(body))


def _client_fault(request: Request, exc: Exception, status_code: int) -> JSONResponse:
    """Handle a caller-fault error whose message is safe to echo."""
    logger.info(
        "%s serving %s %s: %s",
        type(exc).__name__,
        request.method,
        request.url.path,
        exc,
    )
    return _json_error(status_code, str(exc), type(exc).__name__)


async def _handle_not_found(request: Request, exc: Exception) -> JSONResponse:
    return _client_fault(request, exc, status.HTTP_404_NOT_FOUND)


async def _handle_conflict(request: Request, exc: Exception) -> JSONResponse:
    return _client_fault(request, exc, status.HTTP_409_CONFLICT)


async def _handle_zone_domain(request: Request, exc: Exception) -> JSONResponse:
    logger.error(
        "%s serving %s %s: %s",
        type(exc).__name__,
        request.method,
        request.url.path,
        exc,
        exc_info=exc,
    )
    return _json_error(
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        "the zone service encountered an unexpected error",
        type(exc).__name__,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Install the camera/identity handlers plus the zone-specific mappings."""
    register_camera_handlers(app)
    # Broad zone base first, then the precise subclasses override it.
    app.add_exception_handler(ZoneError, _handle_zone_domain)
    app.add_exception_handler(ZoneNotFoundError, _handle_not_found)
    app.add_exception_handler(ZoneAlreadyExistsError, _handle_conflict)


__all__ = ["register_exception_handlers"]
