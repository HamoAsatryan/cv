"""
identity_api/schemas/users.py
-----------------------------
Request/response schemas for the user endpoints.

The :class:`UserResponse` deliberately omits the password hash — it is never
projected onto any wire representation.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from identity.domain.entities import User
from identity.domain.enums import AccountStatus

from identity_api.schemas.auth import MIN_PASSWORD_LENGTH


class UserResponse(BaseModel):
    """The public projection of a :class:`~identity.domain.entities.User`."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(description="The user's unique id.")
    email: str = Field(description="The user's email (login identifier).")
    full_name: str = Field(description="The user's display name.")
    status: AccountStatus = Field(description="The account lifecycle status.")
    is_super_admin: bool = Field(description="Whether the user is a super admin.")
    created_at: datetime = Field(description="UTC creation timestamp.")
    updated_at: datetime = Field(description="UTC last-modified timestamp.")

    @classmethod
    def from_domain(cls, user: User) -> "UserResponse":
        """Project a domain :class:`User` (never its password hash)."""
        return cls(
            id=user.user_id,
            email=user.email,
            full_name=user.full_name,
            status=user.status,
            is_super_admin=user.is_super_admin,
            created_at=user.created_at,
            updated_at=user.updated_at,
        )


class UpdateProfileRequest(BaseModel):
    """Body for ``PATCH /users/me``."""

    model_config = ConfigDict(frozen=True)

    full_name: str = Field(max_length=255, description="The new display name.")


class ChangePasswordRequest(BaseModel):
    """Body for ``POST /users/me/password``."""

    model_config = ConfigDict(frozen=True)

    current_password: str = Field(description="The current password (verified).")
    new_password: str = Field(
        min_length=MIN_PASSWORD_LENGTH, description="The replacement password."
    )


__all__ = ["UserResponse", "UpdateProfileRequest", "ChangePasswordRequest"]
