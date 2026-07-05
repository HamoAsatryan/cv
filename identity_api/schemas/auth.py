"""
identity_api/schemas/auth.py
----------------------------
Request/response schemas for the authentication endpoints.

These Pydantic v2 models are the wire contract. Requests validate client input
(email format, minimum password length); the :class:`TokenResponse` projects a
successful :class:`~identity.services.authentication.AuthenticatedSession` onto
the OAuth2-style token body.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from identity.services.authentication import AuthenticatedSession

#: Minimum acceptable password length at the API boundary.
MIN_PASSWORD_LENGTH: int = 8


class RegisterRequest(BaseModel):
    """Body for ``POST /auth/register``."""

    model_config = ConfigDict(frozen=True)

    email: EmailStr = Field(description="The new user's email (login identifier).")
    password: str = Field(
        min_length=MIN_PASSWORD_LENGTH,
        description="The plaintext password (Argon2-hashed server-side).",
    )
    full_name: str = Field(default="", max_length=255, description="Display name.")


class LoginRequest(BaseModel):
    """Body for ``POST /auth/login``."""

    model_config = ConfigDict(frozen=True)

    email: EmailStr = Field(description="The account email.")
    password: str = Field(description="The account password.")


class RefreshRequest(BaseModel):
    """Body for ``POST /auth/refresh``."""

    model_config = ConfigDict(frozen=True)

    refresh_token: str = Field(description="A valid, unexpired refresh token.")


class LogoutRequest(BaseModel):
    """Body for ``POST /auth/logout``."""

    model_config = ConfigDict(frozen=True)

    refresh_token: str = Field(description="The refresh token to revoke.")


class TokenResponse(BaseModel):
    """The token pair returned by login and refresh."""

    model_config = ConfigDict(frozen=True)

    access_token: str = Field(description="The signed JWT access token.")
    refresh_token: str = Field(description="The opaque, rotating refresh token.")
    token_type: str = Field(description="Always 'bearer'.")
    expires_in: int = Field(description="Access-token lifetime in seconds.")

    @classmethod
    def from_session(cls, session: AuthenticatedSession) -> "TokenResponse":
        """Project an :class:`AuthenticatedSession` onto the token body."""
        return cls(
            access_token=session.access_token,
            refresh_token=session.refresh_token,
            token_type=session.token_type,
            expires_in=session.expires_in,
        )


__all__ = [
    "MIN_PASSWORD_LENGTH",
    "RegisterRequest",
    "LoginRequest",
    "RefreshRequest",
    "LogoutRequest",
    "TokenResponse",
]
