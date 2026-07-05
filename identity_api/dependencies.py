"""
identity_api/dependencies.py
----------------------------
FastAPI dependency-injection providers for the Identity API.

Every request obtains the :class:`~identity_api.container.IdentityContainer`, a
single transactional :class:`~identity.infrastructure.database.UnitOfWork`, and
(for protected routes) the authenticated :class:`~identity.domain.entities.User`
through these providers — never through a module global. The container and
settings live on ``app.state`` (populated by the app factory), so there is no
singleton and tests inject their own container.

The unit-of-work provider is a single generator dependency shared across the
request (FastAPI caches it), so authentication, authorization, and the route all
run inside one transaction that commits once on success and rolls back on error.

Authorization helpers resolve the caller's *scoped* role — their role within a
given organization or project (a project also inheriting the org role) — and ask
the session-free :class:`~identity.services.authorization.AuthorizationService`
to enforce a required permission.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request

from identity.domain.entities import User
from identity.domain.permissions import Permission
from identity.errors import (
    AccountDisabledError,
    IdentityError,
    InvalidTokenError,
    UserNotFoundError,
)
from identity.infrastructure.database import UnitOfWork
from identity.ports.token_service import AccessTokenClaims

from identity_api.config import IdentityApiSettings
from identity_api.container import IdentityContainer
from identity_api.security import get_bearer_token
from projects.domain import Project

#: ``app.state`` attribute names (single source of truth).
STATE_CONTAINER = "identity_container"
STATE_SETTINGS = "identity_settings"


def get_container(request: Request) -> IdentityContainer:
    """Return the container stored on the application state."""
    container = getattr(request.app.state, STATE_CONTAINER, None)
    if not isinstance(container, IdentityContainer):
        raise IdentityError("the identity container is not initialised")
    return container


def get_settings(request: Request) -> IdentityApiSettings:
    """Return the presentation settings stored on the application state."""
    settings = getattr(request.app.state, STATE_SETTINGS, None)
    if not isinstance(settings, IdentityApiSettings):
        raise IdentityError("the identity API settings are not initialised")
    return settings


ContainerDep = Annotated[IdentityContainer, Depends(get_container)]
SettingsDep = Annotated[IdentityApiSettings, Depends(get_settings)]


def get_unit_of_work(container: ContainerDep) -> Iterator[UnitOfWork]:
    """
    Yield a single request-scoped unit of work.

    Commits when the request handler (and every dependency) completes cleanly;
    rolls back if any exception propagates; always closes the session.
    """
    uow = container.unit_of_work()
    try:
        yield uow
        uow.commit()
    except Exception:
        uow.rollback()
        raise
    finally:
        uow.session.close()


UowDep = Annotated[UnitOfWork, Depends(get_unit_of_work)]


def get_current_claims(
    container: ContainerDep,
    token: Annotated[str, Depends(get_bearer_token)],
) -> AccessTokenClaims:
    """Decode and verify the bearer access token into typed claims."""
    return container.components.token_service.decode_access_token(token)


ClaimsDep = Annotated[AccessTokenClaims, Depends(get_current_claims)]


def get_current_user(
    claims: ClaimsDep,
    uow: UowDep,
    container: ContainerDep,
) -> User:
    """
    Load the authenticated user named by the token and confirm it is active.

    Raises:
        InvalidTokenError: The token's subject no longer exists (→ 401).
        AccountDisabledError: The account has since been disabled (→ 401).
    """
    try:
        user = container.user_service(uow.session).get(claims.subject)
    except UserNotFoundError as exc:
        raise InvalidTokenError("token subject no longer exists") from exc
    if not user.is_active:
        raise AccountDisabledError("this account is not active")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


# ── Authorization helpers ───────────────────────────────────────────────────
def authorize_organization(
    container: IdentityContainer,
    uow: UnitOfWork,
    *,
    user: User,
    organization_id: UUID,
    permission: Permission,
) -> None:
    """
    Enforce that ``user`` holds ``permission`` within an organization.

    Resolves the user's role in the organization and delegates the decision to
    the authorization service (the super admin bypasses the scope check).
    """
    role = container.organization_service(uow.session).role_of(
        organization_id, user.user_id
    )
    container.authorization_service().require(
        permission,
        roles=[role] if role is not None else [],
        is_super_admin=user.is_super_admin,
    )


def authorize_project(
    container: IdentityContainer,
    uow: UnitOfWork,
    *,
    user: User,
    project: Project,
    permission: Permission,
) -> None:
    """
    Enforce that ``user`` holds ``permission`` within a project.

    The effective roles are the user's project role *and* their role in the
    owning organization, so an organization admin governs its projects without
    an explicit per-project membership.
    """
    project_role = container.project_service(uow.session).role_of(
        project.project_id, user.user_id
    )
    org_role = container.organization_service(uow.session).role_of(
        project.organization_id, user.user_id
    )
    roles = [r for r in (project_role, org_role) if r is not None]
    container.authorization_service().require(
        permission, roles=roles, is_super_admin=user.is_super_admin
    )


__all__ = [
    "STATE_CONTAINER",
    "STATE_SETTINGS",
    "get_container",
    "get_settings",
    "get_unit_of_work",
    "get_current_claims",
    "get_current_user",
    "authorize_organization",
    "authorize_project",
    "ContainerDep",
    "SettingsDep",
    "UowDep",
    "ClaimsDep",
    "CurrentUser",
]
