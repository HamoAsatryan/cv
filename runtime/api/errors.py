"""
runtime/api/errors.py
---------------------
The Runtime API's error surface.

It reuses the Processing API's handlers (which chain the Camera and Identity
handlers), so authentication → ``401``, authorization → ``403``, unknown
resources → ``404``, conflicts → ``409``, ``ValueError`` → ``422``, and the
sanitised ``500`` catch-all all behave identically. It then layers the Runtime
layer's own mappings on top:

* :class:`~runtime.errors.RuntimeLifecycleError` → ``409 Conflict`` (a lifecycle
  operation in an invalid state);
* any remaining :class:`~runtime.errors.PlatformRuntimeError` (including
  :class:`~runtime.errors.RuntimeStartupError`) → ``500`` (sanitised).
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from identity_api.errors import ErrorResponse
from processing.api.errors import (
    register_exception_handlers as register_processing_handlers,
)

from runtime.errors import PlatformRuntimeError, RuntimeLifecycleError

logger = logging.getLogger(__name__)


def _json_error(status_code: int, detail: str, error_type: str) -> JSONResponse:
    body = ErrorResponse(
        detail=detail, error_type=error_type, status_code=status_code
    )
    return JSONResponse(status_code=status_code, content=jsonable_encoder(body))


async def _handle_lifecycle(request: Request, exc: Exception) -> JSONResponse:
    logger.info(
        "%s serving %s %s: %s",
        type(exc).__name__,
        request.method,
        request.url.path,
        exc,
    )
    return _json_error(
        status.HTTP_409_CONFLICT, str(exc), type(exc).__name__
    )


async def _handle_runtime_domain(
    request: Request, exc: Exception
) -> JSONResponse:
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
        "the platform runtime encountered an unexpected error",
        type(exc).__name__,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Install the processing/camera/identity handlers plus the runtime mappings."""
    register_processing_handlers(app)
    # Broad runtime base first, then the precise subclass overrides it.
    app.add_exception_handler(PlatformRuntimeError, _handle_runtime_domain)
    app.add_exception_handler(RuntimeLifecycleError, _handle_lifecycle)


__all__ = ["register_exception_handlers"]
