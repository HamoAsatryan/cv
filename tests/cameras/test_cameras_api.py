"""End-to-end REST tests for the camera endpoints, focused on RBAC enforcement."""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from tests.cameras.conftest import (
    add_project_member,
    owner_with_project,
    register_and_login,
    sample_camera_body,
)


# ── Authentication ──────────────────────────────────────────────────────────
def test_requires_authentication(client: TestClient) -> None:
    response = client.get("/cameras", params={"project_id": str(uuid4())})
    assert response.status_code == 401


# ── CRUD lifecycle as an authorised manager ─────────────────────────────────
def test_full_lifecycle_as_owner(client: TestClient) -> None:
    headers, _org_id, project_id = owner_with_project(client)

    created = client.post(
        "/cameras", json=sample_camera_body(project_id), headers=headers
    )
    assert created.status_code == 201, created.text
    camera = created.json()
    assert camera["status"] == "stopped"
    assert camera["is_enabled"] is True
    assert camera["event_source"] == f"camera:{camera['id']}"
    camera_id = camera["id"]

    # Read + list.
    assert client.get(f"/cameras/{camera_id}", headers=headers).status_code == 200
    listed = client.get(
        "/cameras", params={"project_id": project_id}, headers=headers
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    # Start → running, stop → stopped, restart → running.
    assert client.post(f"/cameras/{camera_id}/start", headers=headers).json()[
        "status"
    ] == "running"
    assert client.post(f"/cameras/{camera_id}/stop", headers=headers).json()[
        "status"
    ] == "stopped"
    assert client.post(f"/cameras/{camera_id}/restart", headers=headers).json()[
        "status"
    ] == "running"

    # Health.
    health = client.get(f"/cameras/{camera_id}/health", headers=headers)
    assert health.status_code == 200
    assert health.json()["state"] == "healthy"

    # Update (rename + fps).
    patched = client.patch(
        f"/cameras/{camera_id}",
        json={"name": "Rear Door", "settings": {"fps": 15}},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "Rear Door"
    assert patched.json()["settings"]["fps"] == 15

    # Delete.
    assert client.delete(f"/cameras/{camera_id}", headers=headers).status_code == 204
    assert client.get(f"/cameras/{camera_id}", headers=headers).status_code == 404


# ── Validation / conflict / state mapping ───────────────────────────────────
def test_rtsp_url_validation_is_422(client: TestClient) -> None:
    headers, _org_id, project_id = owner_with_project(client)
    body = sample_camera_body(project_id)
    body["stream_url"] = "http://not-rtsp/stream"
    response = client.post("/cameras", json=body, headers=headers)
    assert response.status_code == 422


def test_duplicate_name_is_409(client: TestClient) -> None:
    headers, _org_id, project_id = owner_with_project(client)
    client.post("/cameras", json=sample_camera_body(project_id), headers=headers)
    dup = client.post(
        "/cameras", json=sample_camera_body(project_id), headers=headers
    )
    assert dup.status_code == 409


def test_starting_disabled_camera_is_409(client: TestClient) -> None:
    headers, _org_id, project_id = owner_with_project(client)
    body = sample_camera_body(project_id)
    body["enabled"] = False
    camera_id = client.post("/cameras", json=body, headers=headers).json()["id"]
    response = client.post(f"/cameras/{camera_id}/start", headers=headers)
    assert response.status_code == 409


def test_unknown_camera_is_404(client: TestClient) -> None:
    headers, _org_id, _project_id = owner_with_project(client)
    assert client.get(f"/cameras/{uuid4()}", headers=headers).status_code == 404


def test_unknown_project_on_create_is_404(client: TestClient) -> None:
    headers, _org_id, _project_id = owner_with_project(client)
    body = sample_camera_body(str(uuid4()))
    assert client.post("/cameras", json=body, headers=headers).status_code == 404


# ── RBAC: viewer, operator, and outsider ────────────────────────────────────
def test_viewer_can_read_but_not_create_or_control(client: TestClient) -> None:
    owner_headers, _org_id, project_id = owner_with_project(client)
    camera_id = client.post(
        "/cameras", json=sample_camera_body(project_id), headers=owner_headers
    ).json()["id"]

    viewer_id, viewer_headers = register_and_login(client, email="viewer@example.com")
    add_project_member(
        client, owner_headers, project_id=project_id, user_id=viewer_id, role="viewer"
    )

    # Viewer can read/list.
    assert client.get(
        f"/cameras/{camera_id}", headers=viewer_headers
    ).status_code == 200
    assert client.get(
        "/cameras", params={"project_id": project_id}, headers=viewer_headers
    ).status_code == 200
    # But cannot create or control.
    assert client.post(
        "/cameras", json=sample_camera_body(project_id, name="Nope"),
        headers=viewer_headers,
    ).status_code == 403
    assert client.post(
        f"/cameras/{camera_id}/start", headers=viewer_headers
    ).status_code == 403
    assert client.delete(
        f"/cameras/{camera_id}", headers=viewer_headers
    ).status_code == 403


def test_operator_can_control_but_not_create(client: TestClient) -> None:
    owner_headers, _org_id, project_id = owner_with_project(client)
    camera_id = client.post(
        "/cameras", json=sample_camera_body(project_id), headers=owner_headers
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

    # Operator can start/stop/restart.
    assert client.post(
        f"/cameras/{camera_id}/start", headers=operator_headers
    ).status_code == 200
    assert client.post(
        f"/cameras/{camera_id}/stop", headers=operator_headers
    ).status_code == 200
    # But cannot create or delete.
    assert client.post(
        "/cameras", json=sample_camera_body(project_id, name="Nope"),
        headers=operator_headers,
    ).status_code == 403
    assert client.delete(
        f"/cameras/{camera_id}", headers=operator_headers
    ).status_code == 403


def test_outsider_cannot_access_project_cameras(client: TestClient) -> None:
    owner_headers, _org_id, project_id = owner_with_project(client)
    camera_id = client.post(
        "/cameras", json=sample_camera_body(project_id), headers=owner_headers
    ).json()["id"]

    _, outsider_headers = register_and_login(client, email="outsider@example.com")
    assert client.get(
        f"/cameras/{camera_id}", headers=outsider_headers
    ).status_code == 403
    assert client.get(
        "/cameras", params={"project_id": project_id}, headers=outsider_headers
    ).status_code == 403
