"""
identity/errors.py
------------------
The Identity layer's domain-typed exception hierarchy.

Every failure raised inside the Identity & Multi-Tenant Foundation is a subclass
of :class:`IdentityError`, so a caller (or the presentation layer) can catch one
base type and map it to a transport-specific status. Nothing above the
infrastructure adapters ever sees a raw ``sqlalchemy`` / ``jwt`` / ``argon2``
exception: adapters translate driver failures into this hierarchy at their
boundary (Dependency Inversion, Clean Architecture).

Hierarchy::

    IdentityError                        (base — all identity failures)
    ├── AuthenticationError              (who are you? — failed to authenticate)
    │   ├── InvalidCredentialsError      (bad email/password)
    │   └── AccountDisabledError         (account is not active)
    ├── TokenError                       (a JWT / refresh token problem)
    │   ├── InvalidTokenError            (malformed / bad signature / wrong type)
    │   └── ExpiredTokenError            (token is past its expiry)
    ├── AuthorizationError               (are you allowed? — permission denied)
    ├── UserNotFoundError                (no such user)
    ├── UserAlreadyExistsError           (duplicate email on registration)
    └── IdentityConfigurationError       (invalid identity configuration)
"""

from __future__ import annotations


class IdentityError(Exception):
    """Base class for every failure raised by the Identity layer."""


class AuthenticationError(IdentityError):
    """Authentication failed (the caller could not be identified)."""


class InvalidCredentialsError(AuthenticationError):
    """The supplied email/password pair did not match any active account."""


class AccountDisabledError(AuthenticationError):
    """Authentication was refused because the account is not active."""


class TokenError(IdentityError):
    """A JWT access token or refresh token could not be processed."""


class InvalidTokenError(TokenError):
    """A token was malformed, had a bad signature, or was the wrong type."""


class ExpiredTokenError(TokenError):
    """A token was well-formed but has passed its expiry time."""


class AuthorizationError(IdentityError):
    """The authenticated principal lacks the permission required to proceed."""


class UserNotFoundError(IdentityError):
    """No user matched the supplied identifier."""


class UserAlreadyExistsError(IdentityError):
    """A user with the supplied email already exists."""


class IdentityConfigurationError(IdentityError):
    """The Identity layer was configured with invalid or missing settings."""


__all__ = [
    "IdentityError",
    "AuthenticationError",
    "InvalidCredentialsError",
    "AccountDisabledError",
    "TokenError",
    "InvalidTokenError",
    "ExpiredTokenError",
    "AuthorizationError",
    "UserNotFoundError",
    "UserAlreadyExistsError",
    "IdentityConfigurationError",
]
