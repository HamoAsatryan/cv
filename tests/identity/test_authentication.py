"""Integration tests for the authentication service (real DB + hasher + JWT)."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from identity.errors import (
    AccountDisabledError,
    InvalidCredentialsError,
    InvalidTokenError,
    UserAlreadyExistsError,
)
from identity.factory import IdentityComponents
from identity.services.authentication import AuthenticationService

from tests.identity.conftest import FakeClock


def _auth(
    components: IdentityComponents, session: Session
) -> AuthenticationService:
    return components.authentication_service(session)


def test_register_creates_active_user(
    components: IdentityComponents, session: Session
) -> None:
    user = _auth(components, session).register(
        email="New@Example.com", password="password123", full_name="  New  "
    )
    session.commit()
    assert user.email == "new@example.com"  # normalised
    assert user.full_name == "New"
    assert user.is_active is True
    assert user.is_super_admin is False
    assert user.hashed_password != "password123"


def test_register_duplicate_email_rejected(
    components: IdentityComponents, session: Session
) -> None:
    _auth(components, session).register(email="a@b.com", password="password123")
    session.commit()
    with pytest.raises(UserAlreadyExistsError):
        _auth(components, session).register(
            email="A@B.com", password="password123"
        )


def test_login_success_issues_tokens(
    components: IdentityComponents, session: Session
) -> None:
    _auth(components, session).register(email="a@b.com", password="password123")
    session.commit()
    result = _auth(components, session).login(
        email="a@b.com", password="password123"
    )
    session.commit()
    assert result.access_token
    assert result.refresh_token
    assert result.token_type == "bearer"
    claims = components.token_service.decode_access_token(result.access_token)
    assert claims.email == "a@b.com"


def test_login_wrong_password_rejected(
    components: IdentityComponents, session: Session
) -> None:
    _auth(components, session).register(email="a@b.com", password="password123")
    session.commit()
    with pytest.raises(InvalidCredentialsError):
        _auth(components, session).login(email="a@b.com", password="wrong")


def test_login_unknown_email_rejected(
    components: IdentityComponents, session: Session
) -> None:
    with pytest.raises(InvalidCredentialsError):
        _auth(components, session).login(email="ghost@b.com", password="x")


def test_disabled_account_cannot_login(
    components: IdentityComponents, session: Session
) -> None:
    user = _auth(components, session).register(
        email="a@b.com", password="password123"
    )
    session.commit()
    components.user_service(session).disable(user.user_id)
    session.commit()
    with pytest.raises(AccountDisabledError):
        _auth(components, session).login(email="a@b.com", password="password123")


def test_refresh_rotates_token(
    components: IdentityComponents, session: Session
) -> None:
    _auth(components, session).register(email="a@b.com", password="password123")
    session.commit()
    first = _auth(components, session).login(
        email="a@b.com", password="password123"
    )
    session.commit()

    second = _auth(components, session).refresh(refresh_token=first.refresh_token)
    session.commit()
    assert second.refresh_token != first.refresh_token

    # The old refresh token is now revoked and cannot be reused.
    with pytest.raises(InvalidTokenError):
        _auth(components, session).refresh(refresh_token=first.refresh_token)


def test_expired_refresh_token_rejected(
    components: IdentityComponents, session: Session, clock: FakeClock
) -> None:
    _auth(components, session).register(email="a@b.com", password="password123")
    session.commit()
    result = _auth(components, session).login(
        email="a@b.com", password="password123"
    )
    session.commit()
    # Advance the clock beyond the refresh TTL (7 days) so is_usable is False.
    clock.advance(8 * 24 * 3600)
    with pytest.raises(InvalidTokenError):
        _auth(components, session).refresh(refresh_token=result.refresh_token)


def test_logout_revokes_refresh_token(
    components: IdentityComponents, session: Session
) -> None:
    _auth(components, session).register(email="a@b.com", password="password123")
    session.commit()
    result = _auth(components, session).login(
        email="a@b.com", password="password123"
    )
    session.commit()
    _auth(components, session).logout(refresh_token=result.refresh_token)
    session.commit()
    with pytest.raises(InvalidTokenError):
        _auth(components, session).refresh(refresh_token=result.refresh_token)


def test_logout_unknown_token_is_noop(
    components: IdentityComponents, session: Session
) -> None:
    # Must not raise for an unknown token (idempotent).
    _auth(components, session).logout(refresh_token="never-issued")
    session.commit()
