"""
api/errors.py
-------------
The REST layer's error surface: a JSON error envelope and the handlers that
translate the platform's *domain-typed* exceptions into proper HTTP responses.

The API is an adapter, so it never invents its own failure semantics: every
subsystem already raises a domain-typed error hierarchy
(``PlatformError`` / ``AnalyticsError`` / ``DashboardError`` / ``BusinessError``
/ ``RecommendationError`` / ``StorageError``). This module maps each of those to
the most appropriate HTTP status code, returns a single, uniform JSON body, and
never leaks a raw traceback or a driver exception to the client.

Mapping rationale:

* **configuration errors** (an unknown rule id, a bad recommendation config) are
  the *caller's* fault → ``400 Bad Request``;
* **validation errors** (``ValueError`` from a value object, request-schema
  failures) → ``422 Unprocessable Entity``;
* **a disabled or not-yet-running subsystem** (``PlatformLifecycleError``) means
  the capability is unavailable in this deployment → ``503 Service Unavailable``;
* **data-access / generation failures** in a subsystem → ``503 Service
  Unavailable`` (the platform is up but a downstream read failed);
* **anything unexpected** → ``500 Internal Server Error`` with a generic body.

Client-facing sanitisation
--------------------------
The full exception (type, message, and — for server-side faults — the stack) is
always logged server-side for diagnosis. What is returned *to the client* is
deliberately narrower:

* **caller-fault** responses (``400`` configuration, ``422`` validation) echo the
  specific message, because it describes the caller's own request/selector and
  is safe and actionable;
* **availability** responses (``503`` lifecycle) echo the platform's authored
  "subsystem disabled / not running" message, which is intentionally
  client-facing and carries no internals;
* **server-fault** responses (``503`` subsystem read/generation failures and the
  ``500`` catch-all) return a *generic* message, so a wrapped driver / SQL /
  filesystem detail can never leak to a client. The stable ``error_type`` (the
  exception class name) is still returned as a machine-readable category.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from analytics import AnalyticsError
from business import BusinessError, RuleConfigurationError
from composition import PlatformConfigurationError, PlatformError, PlatformLifecycleError
from dashboard import DashboardConfigurationError, DashboardError
from recommendation import RecommendationConfigurationError, RecommendationError
from storage import StorageError

logger = logging.getLogger(__name__)

#: 422 status code. Referenced as a literal to avoid the Starlette deprecation
#: of the ``HTTP_422_UNPROCESSABLE_ENTITY`` constant name.
HTTP_422_UNPROCESSABLE: int = 422


class ErrorResponse(BaseModel):
    """
    Uniform JSON error body returned for every handled failure.

    Attributes:
        detail: Human-readable description of what went wrong.
        error_type: Stable machine-readable category (the exception class name).
        status_code: The HTTP status code, echoed for convenience.
    """

    detail: str = Field(description="Human-readable error description.")
    error_type: str = Field(description="Machine-readable error category.")
    status_code: int = Field(description="HTTP status code.")


def _json_error(status_code: int, detail: str, error_type: str) -> JSONResponse:
    """Build a :class:`JSONResponse` carrying an :class:`ErrorResponse` body."""
    body = ErrorResponse(
        detail=detail, error_type=error_type, status_code=status_code
    )
    return JSONResponse(status_code=status_code, content=jsonable_encoder(body))


def _client_fault(request: Request, exc: Exception, status_code: int) -> JSONResponse:
    """
    Handle a *caller-fault* error (bad request / validation / config).

    The message describes the caller's own input or selector, so it is safe to
    echo verbatim. The full exception is still logged (without a stack, since it
    is not a server bug) for observability.
    """
    logger.info(
        "%s serving %s %s: %s",
        type(exc).__name__,
        request.method,
        request.url.path,
        exc,
    )
    return _json_error(status_code, str(exc), type(exc).__name__)


def _availability(request: Request, exc: Exception, detail: str) -> JSONResponse:
    """
    Handle a ``503`` availability error whose message is safe to expose.

    Used for the platform's authored lifecycle messages ("subsystem disabled /
    not running"), which carry no internal detail. Logged at ``WARNING``.
    """
    logger.warning(
        "%s serving %s %s: %s",
        type(exc).__name__,
        request.method,
        request.url.path,
        exc,
    )
    return _json_error(status.HTTP_503_SERVICE_UNAVAILABLE, detail, type(exc).__name__)


def _server_fault(
    request: Request,
    exc: Exception,
    status_code: int,
    client_detail: str,
    *,
    error_type: str | None = None,
) -> JSONResponse:
    """
    Handle a *server-fault* error, sanitising the client response.

    The full exception and its stack are logged server-side; the client receives
    only the generic ``client_detail`` (never ``str(exc)``, which may wrap a
    driver / SQL / filesystem detail) plus a stable ``error_type`` category
    (the domain exception class name, or ``error_type`` when overridden — e.g.
    the ``500`` catch-all uses a synthetic category so an arbitrary internal
    exception class is not exposed either).
    """
    logger.error(
        "%s serving %s %s: %s",
        type(exc).__name__,
        request.method,
        request.url.path,
        exc,
        exc_info=exc,
    )
    return _json_error(
        status_code, client_detail, error_type or type(exc).__name__
    )


def register_exception_handlers(app: FastAPI) -> None:
    """
    Install every domain-to-HTTP exception handler onto ``app``.

    Ordering follows exception specificity: configuration subclasses are
    registered before their broader bases so the more precise mapping wins.
    """

    # ── 400: caller supplied an invalid selector / configuration ───────────
    @app.exception_handler(RuleConfigurationError)
    async def _rule_config(
        request: Request, exc: RuleConfigurationError
    ) -> JSONResponse:
        return _client_fault(request, exc, status.HTTP_400_BAD_REQUEST)

    @app.exception_handler(RecommendationConfigurationError)
    async def _rec_config(
        request: Request, exc: RecommendationConfigurationError
    ) -> JSONResponse:
        return _client_fault(request, exc, status.HTTP_400_BAD_REQUEST)

    @app.exception_handler(DashboardConfigurationError)
    async def _dash_config(
        request: Request, exc: DashboardConfigurationError
    ) -> JSONResponse:
        return _client_fault(request, exc, status.HTTP_400_BAD_REQUEST)

    @app.exception_handler(PlatformConfigurationError)
    async def _platform_config(
        request: Request, exc: PlatformConfigurationError
    ) -> JSONResponse:
        return _client_fault(request, exc, status.HTTP_400_BAD_REQUEST)

    # ── 422: value-object validation / request validation ──────────────────
    @app.exception_handler(RequestValidationError)
    async def _request_validation(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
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
        return _json_error(
            HTTP_422_UNPROCESSABLE, detail, "RequestValidationError"
        )

    @app.exception_handler(ValueError)
    async def _value_error(request: Request, exc: ValueError) -> JSONResponse:
        return _client_fault(request, exc, HTTP_422_UNPROCESSABLE)

    # ── 503: subsystem disabled/not-running (authored, safe to expose) ─────
    @app.exception_handler(PlatformLifecycleError)
    async def _lifecycle(
        request: Request, exc: PlatformLifecycleError
    ) -> JSONResponse:
        return _availability(request, exc, str(exc))

    # ── 503: a downstream subsystem read/generation failed (sanitised) ─────
    @app.exception_handler(AnalyticsError)
    async def _analytics(request: Request, exc: AnalyticsError) -> JSONResponse:
        return _server_fault(
            request,
            exc,
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "the analytics subsystem is temporarily unavailable",
        )

    @app.exception_handler(DashboardError)
    async def _dashboard(request: Request, exc: DashboardError) -> JSONResponse:
        return _server_fault(
            request,
            exc,
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "the dashboard subsystem is temporarily unavailable",
        )

    @app.exception_handler(BusinessError)
    async def _business(request: Request, exc: BusinessError) -> JSONResponse:
        return _server_fault(
            request,
            exc,
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "the business-rule subsystem is temporarily unavailable",
        )

    @app.exception_handler(RecommendationError)
    async def _recommendation(
        request: Request, exc: RecommendationError
    ) -> JSONResponse:
        return _server_fault(
            request,
            exc,
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "the recommendation subsystem is temporarily unavailable",
        )

    @app.exception_handler(StorageError)
    async def _storage(request: Request, exc: StorageError) -> JSONResponse:
        return _server_fault(
            request,
            exc,
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "the storage subsystem is temporarily unavailable",
        )

    @app.exception_handler(PlatformError)
    async def _platform(request: Request, exc: PlatformError) -> JSONResponse:
        return _server_fault(
            request,
            exc,
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "the platform is temporarily unavailable",
        )

    # ── 500: last-resort catch-all (never leak a traceback) ────────────────
    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        return _server_fault(
            request,
            exc,
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "an unexpected internal error occurred",
            error_type="InternalServerError",
        )


__all__ = ["ErrorResponse", "register_exception_handlers"]
