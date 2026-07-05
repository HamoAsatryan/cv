"""
processing/api/errors.py
------------------------
The Processing API's error surface.

It reuses the Camera API's handlers (which in turn reuse the Identity API's), so
authentication → ``401``, authorization → ``403``, unknown
user/organization/project/**camera** → ``404``, conflicts → ``409``,
``ValueError`` → ``422``, and the sanitised ``500`` catch-all all behave
identically. It then layers the Processing context's own mappings on top:

* :class:`~processing.errors.ProcessingJobNotFoundError` → ``404 Not Found``;
* :class:`~processing.errors.ProcessingJobAlreadyExistsError` → ``409 Conflict``;
* :class:`~processing.errors.ProcessingStateError` → ``409 Conflict`` (an illegal
  lifecycle transition, e.g. pausing a stopped job);
* any remaining :class:`~processing.errors.ProcessingError` → ``500`` (sanitised).

Because Starlette resolves an exception to the most specific registered handler
by walking its MRO, the precise processing handlers win over the reused base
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

from processing.errors import (
    ProcessingError,
    ProcessingJobAlreadyExistsError,
    ProcessingJobNotFoundError,
    ProcessingStateError,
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


async def _handle_processing_domain(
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
        "the processing service encountered an unexpected error",
        type(exc).__name__,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Install the identity + camera handlers plus the processing mappings."""
    register_camera_handlers(app)
    # Broad processing base first, then the precise subclasses override it.
    app.add_exception_handler(ProcessingError, _handle_processing_domain)
    app.add_exception_handler(ProcessingJobNotFoundError, _handle_not_found)
    app.add_exception_handler(ProcessingJobAlreadyExistsError, _handle_conflict)
    app.add_exception_handler(ProcessingStateError, _handle_conflict)


__all__ = ["register_exception_handlers"]
