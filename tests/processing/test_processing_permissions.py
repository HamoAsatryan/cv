"""RBAC tests: the processing:* permission grants enforced over REST."""

from __future__ import annotations

from identity.domain.enums import Role

from processing.permissions import (
    ALL_PROCESSING_PERMISSIONS,
    PROCESSING_CREATE,
    PROCESSING_READ,
    PROCESSING_RESTART,
    PROCESSING_START,
    PROCESSING_STOP,
    default_processing_registry,
)
from fastapi.testclient import TestClient

from processing.api.container import ProcessingContainer
from tests.processing.conftest import (
    add_project_member,
    job_body,
    owner_with_project_and_camera,
    register_and_login,
)


# ── Registry grants ─────────────────────────────────────────────────────────
def test_admin_and_manager_hold_all_processing_permissions() -> None:
    registry = default_processing_registry()
    for role in (Role.SUPER_ADMIN, Role.ORG_ADMIN, Role.MANAGER):
        assert registry.permissions_for([role]) >= ALL_PROCESSING_PERMISSIONS


def test_operator_has_control_but_not_create() -> None:
    registry = default_processing_registry()
    perms = registry.permissions_for([Role.OPERATOR])
    assert {PROCESSING_START, PROCESSING_STOP, PROCESSING_RESTART, PROCESSING_READ} <= perms
    assert PROCESSING_CREATE not in perms


def test_viewer_has_read_only() -> None:
    registry = default_processing_registry()
    perms = registry.permissions_for([Role.VIEWER])
    # The only *processing* permission a viewer holds is read.
    assert perms & ALL_PROCESSING_PERMISSIONS == {PROCESSING_READ}


def test_registry_also_carries_camera_permissions() -> None:
    # A job attaches to a camera, so a self-contained deployment needs both.
    registry = default_processing_registry()
    assert registry.role_has(Role.VIEWER, "camera:read")


# ── Enforcement over REST ────────────────────────────────────────────────────
def test_viewer_can_read_but_not_create_or_control(
    client: TestClient, container: ProcessingContainer
) -> None:
    owner_headers, project_id, camera_id = owner_with_project_and_camera(
        client, container
    )
    job_id = client.post(
        "/processing/jobs", json=job_body(camera_id), headers=owner_headers
    ).json()["id"]

    viewer_id, viewer_headers = register_and_login(client, email="viewer@example.com")
    add_project_member(
        client, owner_headers, project_id=project_id, user_id=viewer_id, role="viewer"
    )

    assert client.get(
        f"/processing/jobs/{job_id}", headers=viewer_headers
    ).status_code == 200
    assert client.get(
        "/processing/jobs", params={"project_id": project_id}, headers=viewer_headers
    ).status_code == 200
    assert client.post(
        "/processing/jobs", json=job_body(camera_id, name="Nope"),
        headers=viewer_headers,
    ).status_code == 403
    assert client.post(
        f"/processing/jobs/{job_id}/start", headers=viewer_headers
    ).status_code == 403


def test_operator_can_control_but_not_create(
    client: TestClient, container: ProcessingContainer
) -> None:
    owner_headers, project_id, camera_id = owner_with_project_and_camera(
        client, container
    )
    job_id = client.post(
        "/processing/jobs", json=job_body(camera_id), headers=owner_headers
    ).json()["id"]

    operator_id, operator_headers = register_and_login(
        client, email="operator@example.com"
    )
    add_project_member(
        client,
        owner_headers,
        project_id=project_id,
        user_id=operator_id,
        role="operator",
    )

    assert client.post(
        f"/processing/jobs/{job_id}/start", headers=operator_headers
    ).status_code == 200
    assert client.post(
        f"/processing/jobs/{job_id}/stop", headers=operator_headers
    ).status_code == 200
    assert client.post(
        "/processing/jobs", json=job_body(camera_id, name="Nope"),
        headers=operator_headers,
    ).status_code == 403


def test_outsider_cannot_access_project_jobs(
    client: TestClient, container: ProcessingContainer
) -> None:
    owner_headers, project_id, camera_id = owner_with_project_and_camera(
        client, container
    )
    job_id = client.post(
        "/processing/jobs", json=job_body(camera_id), headers=owner_headers
    ).json()["id"]

    _, outsider_headers = register_and_login(client, email="outsider@example.com")
    assert client.get(
        f"/processing/jobs/{job_id}", headers=outsider_headers
    ).status_code == 403
    assert client.get(
        "/processing/jobs", params={"project_id": project_id}, headers=outsider_headers
    ).status_code == 403
