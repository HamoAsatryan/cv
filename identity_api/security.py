"""
identity_api/security.py
------------------------
The HTTP bearer-token scheme for the Identity API.

Uses FastAPI's :class:`~fastapi.security.HTTPBearer` with ``auto_error=False`` so
a missing/blank ``Authorization`` header surfaces as the Identity layer's own
:class:`~identity.errors.InvalidTokenError` (mapped to ``401``) rather than
FastAPI's default ``403`` — keeping authentication failures uniformly ``401``.
The scheme object also documents the bearer requirement in the OpenAPI spec.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from identity.errors import InvalidTokenError

#: The OpenAPI-documented bearer scheme (non-erroring so we own the 401 path).
bearer_scheme = HTTPBearer(auto_error=False, description="JWT access token.")

BearerCredentials = Annotated[
    HTTPAuthorizationCredentials | None, Depends(bearer_scheme)
]


def get_bearer_token(credentials: BearerCredentials) -> str:
    """
    Extract the raw bearer token, or raise if the header is absent/malformed.

    Raises:
        InvalidTokenError: No ``Authorization: Bearer <token>`` header present.
    """
    if credentials is None or not credentials.credentials:
        raise InvalidTokenError("missing bearer token")
    return credentials.credentials


__all__ = ["bearer_scheme", "BearerCredentials", "get_bearer_token"]
