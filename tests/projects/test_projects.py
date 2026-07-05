"""Integration tests for the Projects context."""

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
from projects.errors import ProjectAlreadyExistsError, ProjectNotFoundError
from projects.factory import build_project_service
from projects.service import ProjectService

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
def service(components: IdentityComponents, session: Session) -> ProjectService:
    return build_project_service(session, clock=components.clock)


def test_create_seeds_creator_as_manager(
    service: ProjectService, session: Session
) -> None:
    org = uuid4()
    creator = uuid4()
    project = service.create(
        organization_id=org, name="Store 1", creator_id=creator
    )
    session.commit()
    assert project.slug == "store-1"
    assert project.is_active is True
    assert service.role_of(project.project_id, creator) is Role.MANAGER


def test_slug_unique_within_org_only(
    service: ProjectService, session: Session
) -> None:
    org1 = uuid4()
    org2 = uuid4()
    creator = uuid4()
    service.create(organization_id=org1, name="Store", creator_id=creator)
    session.commit()
    # Same slug in a different org is allowed.
    service.create(organization_id=org2, name="Store", creator_id=creator)
    session.commit()
    # But a duplicate within the same org is rejected.
    with pytest.raises(ProjectAlreadyExistsError):
        service.create(organization_id=org1, name="Store", creator_id=creator)


def test_activation_toggle(
    service: ProjectService, session: Session
) -> None:
    project = service.create(
        organization_id=uuid4(),
        name="Store",
        creator_id=uuid4(),
        is_active=False,
    )
    session.commit()
    assert project.is_active is False
    activated = service.activate(project.project_id)
    session.commit()
    assert activated.is_active is True
    deactivated = service.deactivate(project.project_id)
    session.commit()
    assert deactivated.is_active is False


def test_get_unknown_raises(service: ProjectService) -> None:
    with pytest.raises(ProjectNotFoundError):
        service.get(uuid4())


def test_list_for_organization_and_user(
    service: ProjectService, session: Session
) -> None:
    org = uuid4()
    creator = uuid4()
    service.create(organization_id=org, name="A", creator_id=creator)
    service.create(organization_id=org, name="B", creator_id=creator)
    session.commit()
    assert len(service.list_for_organization(org)) == 2
    assert len(service.list_for_user(creator)) == 2


def test_membership(service: ProjectService, session: Session) -> None:
    project = service.create(
        organization_id=uuid4(), name="Store", creator_id=uuid4()
    )
    member = uuid4()
    session.commit()
    service.add_member(project.project_id, user_id=member, role=Role.OPERATOR)
    session.commit()
    assert service.role_of(project.project_id, member) is Role.OPERATOR
    members = service.list_members(project.project_id)
    assert member in {m.user_id for m in members}
