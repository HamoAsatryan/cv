"""Integration tests for the Organizations context."""

from __future__ import annotations

from collections.abc import Iterator
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

import identity.infrastructure.models  # noqa: F401
import organizations.orm  # noqa: F401
import projects.orm  # noqa: F401
from identity.config import IdentityConfig
from identity.domain.enums import Role
from identity.factory import IdentityComponents, build_identity
from organizations.errors import (
    DuplicateMembershipError,
    OrganizationAlreadyExistsError,
    OrganizationNotFoundError,
)
from organizations.factory import build_organization_service
from organizations.service import OrganizationService

from tests.identity.conftest import FakeClock


@pytest.fixture
def components() -> Iterator[IdentityComponents]:
    comp = build_identity(IdentityConfig.for_testing(), clock=FakeClock())
    comp.database.create_all()
    try:
        yield comp
    finally:
        comp.database.dispose()


@pytest.fixture
def session(components: IdentityComponents) -> Iterator[Session]:
    s = components.database.session()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture
def service(
    components: IdentityComponents, session: Session
) -> OrganizationService:
    return build_organization_service(session, clock=components.clock)


def test_create_seeds_owner_as_admin(
    service: OrganizationService, session: Session
) -> None:
    owner = uuid4()
    org = service.create(name="Acme Retail", owner_id=owner)
    session.commit()
    assert org.slug == "acme-retail"
    assert org.owner_id == owner
    assert service.role_of(org.organization_id, owner) is Role.ORG_ADMIN


def test_duplicate_slug_rejected(
    service: OrganizationService, session: Session
) -> None:
    service.create(name="Acme Retail", owner_id=uuid4())
    session.commit()
    with pytest.raises(OrganizationAlreadyExistsError):
        service.create(name="Acme Retail", owner_id=uuid4())


def test_explicit_slug(service: OrganizationService, session: Session) -> None:
    org = service.create(name="Acme Retail", owner_id=uuid4(), slug="acme")
    session.commit()
    assert org.slug == "acme"


def test_get_unknown_raises(service: OrganizationService) -> None:
    with pytest.raises(OrganizationNotFoundError):
        service.get(uuid4())


def test_add_and_list_members(
    service: OrganizationService, session: Session
) -> None:
    owner = uuid4()
    member = uuid4()
    org = service.create(name="Acme", owner_id=owner)
    session.commit()
    service.add_member(org.organization_id, user_id=member, role=Role.VIEWER)
    session.commit()
    members = service.list_members(org.organization_id)
    assert {m.user_id for m in members} == {owner, member}
    assert service.role_of(org.organization_id, member) is Role.VIEWER


def test_duplicate_membership_rejected(
    service: OrganizationService, session: Session
) -> None:
    owner = uuid4()
    org = service.create(name="Acme", owner_id=owner)
    session.commit()
    with pytest.raises(DuplicateMembershipError):
        service.add_member(
            org.organization_id, user_id=owner, role=Role.MANAGER
        )


def test_change_member_role_and_remove(
    service: OrganizationService, session: Session
) -> None:
    owner = uuid4()
    member = uuid4()
    org = service.create(name="Acme", owner_id=owner)
    service.add_member(org.organization_id, user_id=member, role=Role.VIEWER)
    session.commit()
    service.change_member_role(
        org.organization_id, user_id=member, role=Role.MANAGER
    )
    session.commit()
    assert service.role_of(org.organization_id, member) is Role.MANAGER
    service.remove_member(org.organization_id, user_id=member)
    session.commit()
    assert service.role_of(org.organization_id, member) is None


def test_list_for_user(
    service: OrganizationService, session: Session
) -> None:
    owner = uuid4()
    other_owner = uuid4()
    service.create(name="Acme", owner_id=owner)
    service.create(name="Globex", owner_id=other_owner)
    session.commit()
    mine = service.list_for_user(owner)
    assert [o.slug for o in mine] == ["acme"]
