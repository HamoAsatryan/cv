"""
cameras/api/errors.py
---------------------
The Camera API's error surface.

It reuses the Identity API's handlers verbatim (so authentication → ``401``,
authorization → ``403``, unknown user/organization/project → ``404``, conflicts
→ ``409``, ``ValueError`` → ``422``, and the sanitised ``500`` catch-all all
behave identically) and then layers the Cameras context's own mappings on top:

* :class:`~cameras.errors.CameraNotFoundError` → ``404 Not Found``;
* :class:`~cameras.errors.CameraAlreadyExistsError` → ``409 Conflict``;
* :class:`~cameras.errors.CameraStateError` → ``409 Conflict`` (an illegal
  lifecycle transition, e.g. starting a disabled camera);
* any remaining :class:`~cameras.errors.CameraError` → ``500`` (sanitised).

Because Starlette resolves an exception to the most specific registered handler
by walking its MRO, the precise camera handlers win over the identity base
handlers and the generic catch-all.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from cameras.errors import (
    CameraAlreadyExistsError,
    CameraError,
    CameraNotFoundError,
    CameraStateError,
)
from identity_api.errors import ErrorResponse
from identity_api.errors import (
    register_exception_handlers as register_identity_handlers,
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


async def _handle_camera_domain(request: Request, exc: Exception) -> JSONResponse:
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
        "the camera service encountered an unexpected error",
        type(exc).__name__,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Install the identity handlers plus the camera-specific mappings."""
    register_identity_handlers(app)
    # Broad camera base first, then the precise subclasses override it.
    app.add_exception_handler(CameraError, _handle_camera_domain)
    app.add_exception_handler(CameraNotFoundError, _handle_not_found)
    app.add_exception_handler(CameraAlreadyExistsError, _handle_conflict)
    app.add_exception_handler(CameraStateError, _handle_conflict)


__all__ = ["register_exception_handlers"]
