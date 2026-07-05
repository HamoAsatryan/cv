"""
identity.services
-----------------
The Identity application layer: the use cases (authentication, authorization,
user management) that orchestrate the domain through the ports. Services hold no
framework state and own no transaction — they operate on injected, session-bound
repositories.
"""

from __future__ import annotations

from identity.services.authentication import (
    AuthenticatedSession,
    AuthenticationService,
    normalise_email,
)
from identity.services.authorization import AuthorizationService
from identity.services.users import UserService

__all__ = [
    "AuthenticationService",
    "AuthenticatedSession",
    "AuthorizationService",
    "UserService",
    "normalise_email",
]
