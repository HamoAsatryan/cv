"""
identity_api/routers/users.py
-----------------------------
The user endpoints: ``GET /users/me``, ``PATCH /users/me``, and
``POST /users/me/password``.

All three require a valid access token; the authenticated user is resolved by
the :func:`~identity_api.dependencies.get_current_user` dependency.
"""

from __future__ import annotations

from fastapi import APIRouter, status

from identity_api.dependencies import ContainerDep, CurrentUser, UowDep
from identity_api.schemas.users import (
    ChangePasswordRequest,
    UpdateProfileRequest,
    UserResponse,
)

router = APIRouter(prefix="/users", tags=["users"])


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get my profile",
    description="Return the authenticated user's own profile.",
)
def get_me(user: CurrentUser) -> UserResponse:
    """Return the current user's profile."""
    return UserResponse.from_domain(user)


@router.patch(
    "/me",
    response_model=UserResponse,
    summary="Update my profile",
    description="Update the authenticated user's display name.",
)
def update_me(
    body: UpdateProfileRequest,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
) -> UserResponse:
    """Update the current user's profile."""
    updated = container.user_service(uow.session).update_profile(
        user.user_id, full_name=body.full_name
    )
    return UserResponse.from_domain(updated)


@router.post(
    "/me/password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Change my password",
    description=(
        "Change the authenticated user's password after verifying the current "
        "one."
    ),
)
def change_password(
    body: ChangePasswordRequest,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
) -> None:
    """Change the current user's password."""
    container.user_service(uow.session).change_password(
        user.user_id,
        current_password=body.current_password,
        new_password=body.new_password,
    )


__all__ = ["router"]
