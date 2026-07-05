"""
runtime/api/dependencies.py
---------------------------
FastAPI dependency-injection providers for the Runtime control-plane API.

The authenticated user, unit of work, and container are reused verbatim from
:mod:`identity_api.dependencies` (the identity/auth persistence the app owns is
independent of the live runtime, so authentication keeps working even while the
platform is stopped). This module adds only:

* resolving the :class:`~runtime.platform_runtime.PlatformRuntime` from
  ``app.state``; and
* a super-admin gate for the mutating lifecycle endpoints — controlling the whole
  platform is a global operation, so it is reserved for the super admin.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from identity.domain.entities import User
from identity.errors import AuthorizationError, IdentityError
from identity_api.dependencies import CurrentUser

from runtime.platform_runtime import PlatformRuntime

#: ``app.state`` attribute name for the platform runtime.
STATE_RUNTIME = "platform_runtime"


def get_runtime(request: Request) -> PlatformRuntime:
    """Return the platform runtime stored on the application state."""
    runtime = getattr(request.app.state, STATE_RUNTIME, None)
    if not isinstance(runtime, PlatformRuntime):
        raise IdentityError("the platform runtime is not initialised")
    return runtime


RuntimeDep = Annotated[PlatformRuntime, Depends(get_runtime)]


def require_super_admin(user: CurrentUser) -> User:
    """
    Enforce that the caller is the global super admin.

    Raises:
        AuthorizationError: The caller is not a super admin (→ 403).
    """
    if not user.is_super_admin:
        raise AuthorizationError(
            "controlling the platform runtime requires the super-admin role"
        )
    return user


SuperAdmin = Annotated[User, Depends(require_super_admin)]


__all__ = [
    "STATE_RUNTIME",
    "get_runtime",
    "require_super_admin",
    "RuntimeDep",
    "SuperAdmin",
]
