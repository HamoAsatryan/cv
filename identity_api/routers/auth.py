"""
identity_api/routers/auth.py
----------------------------
The authentication endpoints: ``POST /auth/register``, ``/auth/login``,
``/auth/refresh``, and ``/auth/logout``.

Each is a thin adapter: it validates the request schema, delegates to the
:class:`~identity.services.authentication.AuthenticationService` bound to the
request's unit of work, and projects the result onto a response schema. The unit
of work commits automatically when the handler returns cleanly.
"""

from __future__ import annotations

from fastapi import APIRouter, status

from identity_api.dependencies import ContainerDep, UowDep
from identity_api.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
)
from identity_api.schemas.users import UserResponse

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user",
    description="Create a new active user account and return its public profile.",
)
def register(
    body: RegisterRequest, uow: UowDep, container: ContainerDep
) -> UserResponse:
    """Register a new user (email must be unique)."""
    user = container.authentication_service(uow.session).register(
        email=str(body.email),
        password=body.password,
        full_name=body.full_name,
    )
    return UserResponse.from_domain(user)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Log in",
    description=(
        "Verify credentials and issue a JWT access token plus a rotating "
        "refresh token."
    ),
)
def login(
    body: LoginRequest, uow: UowDep, container: ContainerDep
) -> TokenResponse:
    """Authenticate and issue a token pair."""
    session = container.authentication_service(uow.session).login(
        email=str(body.email), password=body.password
    )
    return TokenResponse.from_session(session)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Refresh tokens",
    description=(
        "Exchange a valid refresh token for a fresh access/refresh pair. The "
        "presented refresh token is rotated (revoked) in the process."
    ),
)
def refresh(
    body: RefreshRequest, uow: UowDep, container: ContainerDep
) -> TokenResponse:
    """Rotate a refresh token into a new session."""
    session = container.authentication_service(uow.session).refresh(
        refresh_token=body.refresh_token
    )
    return TokenResponse.from_session(session)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Log out",
    description="Revoke a refresh token (idempotent; always succeeds).",
)
def logout(body: LogoutRequest, uow: UowDep, container: ContainerDep) -> None:
    """Revoke the supplied refresh token."""
    container.authentication_service(uow.session).logout(
        refresh_token=body.refresh_token
    )


__all__ = ["router"]
