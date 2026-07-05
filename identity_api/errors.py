"""
identity_api/errors.py
----------------------
The Identity API's error surface: a uniform JSON envelope plus the handlers that
translate the Identity/Organizations/Projects domain exceptions into HTTP
responses.

Mapping rationale:

* **authentication failures** (bad credentials, disabled account, bad/expired
  token) → ``401 Unauthorized`` — "we could not identify you";
* **authorization failures** (:class:`~identity.errors.AuthorizationError`) →
  ``403 Forbidden`` — "we know who you are, but you may not do this";
* **not-found** (unknown user / organization / project / member) → ``404``;
* **conflicts** (duplicate email / slug / membership) → ``409``;
* **validation** (``ValueError`` from a value object, request-schema failures)
  → ``422``;
* **configuration** (:class:`~identity.errors.IdentityConfigurationError`) →
  ``500`` (a server misconfiguration, not the caller's fault);
* **anything unexpected** → ``500`` with a generic body.

As with the analytics API, caller-fault messages are echoed (they describe the
caller's own request and are safe), while server-fault details are logged and
replaced with a generic message so no internal detail leaks.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from identity.errors import (
    AuthenticationError,
    AuthorizationError,
    IdentityConfigurationError,
    IdentityError,
    TokenError,
    UserAlreadyExistsError,
    UserNotFoundError,
)
from organizations.errors import (
    DuplicateMembershipError,
    OrganizationAlreadyExistsError,
    OrganizationError,
    OrganizationMemberNotFoundError,
    OrganizationNotFoundError,
)
from projects.errors import (
    DuplicateProjectMembershipError,
    ProjectAlreadyExistsError,
    ProjectError,
    ProjectMemberNotFoundError,
    ProjectNotFoundError,
)

logger = logging.getLogger(__name__)

HTTP_422_UNPROCESSABLE: int = 422


class ErrorResponse(BaseModel):
    """Uniform JSON error body returned for every handled failure."""

    detail: str = Field(description="Human-readable error description.")
    error_type: str = Field(description="Machine-readable error category.")
    status_code: int = Field(description="HTTP status code.")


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


def _server_fault(
    request: Request, exc: Exception, client_detail: str, error_type: str
) -> JSONResponse:
    """Handle a server-fault error, logging the cause and sanitising the body."""
    logger.error(
        "%s serving %s %s: %s",
        type(exc).__name__,
        request.method,
        request.url.path,
        exc,
        exc_info=exc,
    )
    return _json_error(
        status.HTTP_500_INTERNAL_SERVER_ERROR, client_detail, error_type
    )


#: 401 — authentication failures (bad credentials / disabled account / token).
_UNAUTHORIZED: tuple[type[Exception], ...] = (AuthenticationError, TokenError)
#: 404 — a referenced resource does not exist.
_NOT_FOUND: tuple[type[Exception], ...] = (
    UserNotFoundError,
    OrganizationNotFoundError,
    OrganizationMemberNotFoundError,
    ProjectNotFoundError,
    ProjectMemberNotFoundError,
)
#: 409 — a uniqueness conflict.
_CONFLICT: tuple[type[Exception], ...] = (
    UserAlreadyExistsError,
    OrganizationAlreadyExistsError,
    DuplicateMembershipError,
    ProjectAlreadyExistsError,
    DuplicateProjectMembershipError,
)
#: 500 — any remaining domain error, sanitised.
_DOMAIN_BASES: tuple[type[Exception], ...] = (
    IdentityError,
    OrganizationError,
    ProjectError,
)


async def _handle_unauthorized(request: Request, exc: Exception) -> JSONResponse:
    return _client_fault(request, exc, status.HTTP_401_UNAUTHORIZED)


async def _handle_forbidden(request: Request, exc: Exception) -> JSONResponse:
    return _client_fault(request, exc, status.HTTP_403_FORBIDDEN)


async def _handle_not_found(request: Request, exc: Exception) -> JSONResponse:
    return _client_fault(request, exc, status.HTTP_404_NOT_FOUND)


async def _handle_conflict(request: Request, exc: Exception) -> JSONResponse:
    return _client_fault(request, exc, status.HTTP_409_CONFLICT)


async def _handle_value_error(request: Request, exc: Exception) -> JSONResponse:
    return _client_fault(request, exc, HTTP_422_UNPROCESSABLE)


async def _handle_request_validation(
    request: Request, exc: Exception
) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    detail = (
        "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}"
            for e in exc.errors()
        )
        or "request validation failed"
    )
    logger.info(
        "RequestValidationError serving %s %s: %s",
        request.method,
        request.url.path,
        detail,
    )
    return _json_error(HTTP_422_UNPROCESSABLE, detail, "RequestValidationError")


async def _handle_config(request: Request, exc: Exception) -> JSONResponse:
    return _server_fault(
        request, exc, "the identity service is misconfigured", "ConfigurationError"
    )


async def _handle_domain(request: Request, exc: Exception) -> JSONResponse:
    return _server_fault(
        request,
        exc,
        "the identity service encountered an unexpected error",
        type(exc).__name__,
    )


async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
    return _server_fault(
        request, exc, "an unexpected internal error occurred", "InternalServerError"
    )


def register_exception_handlers(app: FastAPI) -> None:
    """
    Install every domain-to-HTTP exception handler onto ``app``.

    More specific exceptions (not-found / conflict subclasses) are registered
    after their broader domain base so the precise mapping wins for them while
    the base handler catches everything else.
    """
    # Broad domain bases first (least specific), so subclass handlers override.
    for base in _DOMAIN_BASES:
        app.add_exception_handler(base, _handle_domain)
    app.add_exception_handler(IdentityConfigurationError, _handle_config)

    for exc_type in _UNAUTHORIZED:
        app.add_exception_handler(exc_type, _handle_unauthorized)
    app.add_exception_handler(AuthorizationError, _handle_forbidden)
    for exc_type in _NOT_FOUND:
        app.add_exception_handler(exc_type, _handle_not_found)
    for exc_type in _CONFLICT:
        app.add_exception_handler(exc_type, _handle_conflict)

    app.add_exception_handler(RequestValidationError, _handle_request_validation)
    app.add_exception_handler(ValueError, _handle_value_error)
    app.add_exception_handler(Exception, _handle_unexpected)


__all__ = ["ErrorResponse", "register_exception_handlers"]
