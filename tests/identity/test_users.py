"""Integration tests for the user service."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from identity.domain.entities import User
from identity.domain.enums import AccountStatus
from identity.errors import InvalidCredentialsError, UserNotFoundError
from identity.factory import IdentityComponents


def _register(components: IdentityComponents, session: Session) -> User:
    user = components.authentication_service(session).register(
        email="a@b.com", password="password123", full_name="Al"
    )
    session.commit()
    return user


def test_get_unknown_user_raises(
    components: IdentityComponents, session: Session
) -> None:
    from uuid import uuid4

    with pytest.raises(UserNotFoundError):
        components.user_service(session).get(uuid4())


def test_update_profile(
    components: IdentityComponents, session: Session
) -> None:
    user = _register(components, session)
    updated = components.user_service(session).update_profile(
        user.user_id, full_name="Alice Smith"
    )
    session.commit()
    assert updated.full_name == "Alice Smith"
    assert components.user_service(session).get(user.user_id).full_name == (
        "Alice Smith"
    )


def test_change_password_success(
    components: IdentityComponents, session: Session
) -> None:
    user = _register(components, session)
    components.user_service(session).change_password(
        user.user_id, current_password="password123", new_password="newpass456"
    )
    session.commit()
    # Old password no longer works; new one does.
    with pytest.raises(InvalidCredentialsError):
        components.authentication_service(session).login(
            email="a@b.com", password="password123"
        )
    session.rollback()
    result = components.authentication_service(session).login(
        email="a@b.com", password="newpass456"
    )
    assert result.access_token


def test_change_password_wrong_current(
    components: IdentityComponents, session: Session
) -> None:
    user = _register(components, session)
    with pytest.raises(InvalidCredentialsError):
        components.user_service(session).change_password(
            user.user_id, current_password="wrong", new_password="newpass456"
        )


def test_disable_and_enable(
    components: IdentityComponents, session: Session
) -> None:
    user = _register(components, session)
    svc = components.user_service(session)
    disabled = svc.disable(user.user_id)
    assert disabled.status is AccountStatus.DISABLED
    enabled = svc.enable(user.user_id)
    assert enabled.status is AccountStatus.ACTIVE


def test_grant_super_admin(
    components: IdentityComponents, session: Session
) -> None:
    user = _register(components, session)
    promoted = components.user_service(session).set_super_admin(
        user.user_id, is_super_admin=True
    )
    session.commit()
    assert promoted.is_super_admin is True
