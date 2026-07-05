"""
api/middleware/request_context.py
---------------------------------
A lightweight ASGI middleware that stamps every response with a correlation id
and its server-side processing time.

It performs no domain work — it is pure request/response plumbing — so it keeps
the routers focused solely on delegating to platform services. The correlation
id is read from the inbound ``X-Request-ID`` header when present (so a proxy's
id is preserved) or generated otherwise.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable

from starlette.requests import Request
from starlette.responses import Response
from starlette.middleware.base import BaseHTTPMiddleware

#: Header carrying the request correlation id (in and out).
REQUEST_ID_HEADER = "X-Request-ID"

#: Header carrying the server-side processing duration in milliseconds.
PROCESS_TIME_HEADER = "X-Process-Time-Ms"

_CallNext = Callable[[Request], Awaitable[Response]]


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach a request id and processing-time header to every response."""

    async def dispatch(self, request: Request, call_next: _CallNext) -> Response:
        request_id = request.headers.get(REQUEST_ID_HEADER) or uuid.uuid4().hex
        request.state.request_id = request_id

        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000.0

        response.headers[REQUEST_ID_HEADER] = request_id
        response.headers[PROCESS_TIME_HEADER] = f"{elapsed_ms:.3f}"
        return response


__all__ = [
    "RequestContextMiddleware",
    "REQUEST_ID_HEADER",
    "PROCESS_TIME_HEADER",
]
