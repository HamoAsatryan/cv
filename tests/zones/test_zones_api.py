"""End-to-end REST tests for the zone endpoints, focused on RBAC + validation."""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from tests.zones.conftest import (
    add_project_member,
    create_camera,
    owner_with_camera,
    register_and_login,
    sample_zone_body,
)


# ── Authentication ──────────────────────────────────────────────────────────
def test_requires_authentication(client: TestClient) -> None:
    response = client.get("/zones", params={"camera_id": str(uuid4())})
    assert response.status_code == 401


# ── CRUD lifecycle as an authorised manager ─────────────────────────────────
def test_full_lifecycle_as_owner(client: TestClient) -> None:
    headers, _project_id, camera_id = owner_with_camera(client)

    created = client.post(
        "/zones", json=sample_zone_body(camera_id), headers=headers
    )
    assert created.status_code == 201, created.text
    zone = created.json()
    assert zone["status"] == "active"
    assert zone["is_enabled"] is True
    assert zone["zone_ref"] == f"zone:{zone['id']}"
    assert zone["area"] == 100.0
    assert zone["center"] == {"x": 5.0, "y": 5.0}
    zone_id = zone["id"]

    # Read + list.
    assert client.get(f"/zones/{zone_id}", headers=headers).status_code == 200
    listed = client.get(
        "/zones", params={"camera_id": camera_id}, headers=headers
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    # Disable → active toggle.
    assert client.post(f"/zones/{zone_id}/disable", headers=headers).json()[
        "status"
    ] == "disabled"
    assert client.post(f"/zones/{zone_id}/enable", headers=headers).json()[
        "status"
    ] == "active"

    # Update (rename + new polygon).
    patched = client.patch(
        f"/zones/{zone_id}",
        json={
            "name": "Checkout B",
            "polygon": [
                {"x": 0, "y": 0},
                {"x": 4, "y": 0},
                {"x": 4, "y": 4},
                {"x": 0, "y": 4},
            ],
        },
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "Checkout B"
    assert patched.json()["area"] == 16.0

    # Clone.
    cloned = client.post(f"/zones/{zone_id}/clone", headers=headers)
    assert cloned.status_code == 201
    assert cloned.json()["name"] == "Checkout B (copy)"

    # Delete.
    assert client.delete(f"/zones/{zone_id}", headers=headers).status_code == 204
    assert client.get(f"/zones/{zone_id}", headers=headers).status_code == 404


# ── Validation / conflict mapping ───────────────────────────────────────────
def test_invalid_polygon_too_few_points_is_422(client: TestClient) -> None:
    headers, _project_id, camera_id = owner_with_camera(client)
    body = sample_zone_body(camera_id)
    body["polygon"] = [{"x": 0, "y": 0}, {"x": 10, "y": 0}]
    response = client.post("/zones", json=body, headers=headers)
    assert response.status_code == 422


def test_invalid_coordinate_negative_is_422(client: TestClient) -> None:
    headers, _project_id, camera_id = owner_with_camera(client)
    body = sample_zone_body(camera_id)
    body["polygon"] = [
        {"x": -1, "y": 0},
        {"x": 10, "y": 0},
        {"x": 10, "y": 10},
    ]
    response = client.post("/zones", json=body, headers=headers)
    assert response.status_code == 422


def test_duplicate_consecutive_points_is_422(client: TestClient) -> None:
    headers, _project_id, camera_id = owner_with_camera(client)
    body = sample_zone_body(camera_id)
    body["polygon"] = [
        {"x": 0, "y": 0},
        {"x": 0, "y": 0},
        {"x": 10, "y": 0},
        {"x": 10, "y": 10},
    ]
    response = client.post("/zones", json=body, headers=headers)
    assert response.status_code == 422


def test_duplicate_name_is_409(client: TestClient) -> None:
    headers, _project_id, camera_id = owner_with_camera(client)
    client.post("/zones", json=sample_zone_body(camera_id), headers=headers)
    dup = client.post("/zones", json=sample_zone_body(camera_id), headers=headers)
    assert dup.status_code == 409


def test_unknown_zone_is_404(client: TestClient) -> None:
    headers, _project_id, _camera_id = owner_with_camera(client)
    assert client.get(f"/zones/{uuid4()}", headers=headers).status_code == 404


def test_unknown_camera_on_create_is_404(client: TestClient) -> None:
    headers, _project_id, _camera_id = owner_with_camera(client)
    body = sample_zone_body(str(uuid4()))
    assert client.post("/zones", json=body, headers=headers).status_code == 404


# ── RBAC: viewer, operator, and outsider ────────────────────────────────────
def test_viewer_can_read_but_not_mutate(client: TestClient) -> None:
    owner_headers, project_id, camera_id = owner_with_camera(client)
    zone_id = client.post(
        "/zones", json=sample_zone_body(camera_id), headers=owner_headers
    ).json()["id"]

    viewer_id, viewer_headers = register_and_login(client, email="viewer@example.com")
    add_project_member(
        client, owner_headers, project_id=project_id, user_id=viewer_id, role="viewer"
    )

    # Viewer can read/list.
    assert client.get(
        f"/zones/{zone_id}", headers=viewer_headers
    ).status_code == 200
    assert client.get(
        "/zones", params={"camera_id": camera_id}, headers=viewer_headers
    ).status_code == 200
    # But cannot create, update, clone, or delete.
    assert client.post(
        "/zones", json=sample_zone_body(camera_id, name="Nope"),
        headers=viewer_headers,
    ).status_code == 403
    assert client.patch(
        f"/zones/{zone_id}", json={"name": "X"}, headers=viewer_headers
    ).status_code == 403
    assert client.post(
        f"/zones/{zone_id}/clone", headers=viewer_headers
    ).status_code == 403
    assert client.delete(
        f"/zones/{zone_id}", headers=viewer_headers
    ).status_code == 403


def test_operator_is_read_only(client: TestClient) -> None:
    owner_headers, project_id, camera_id = owner_with_camera(client)
    zone_id = client.post(
        "/zones", json=sample_zone_body(camera_id), headers=owner_headers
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

    # Operators may read the store geometry but not edit it.
    assert client.get(
        f"/zones/{zone_id}", headers=operator_headers
    ).status_code == 200
    assert client.post(
        f"/zones/{zone_id}/disable", headers=operator_headers
    ).status_code == 403
    assert client.delete(
        f"/zones/{zone_id}", headers=operator_headers
    ).status_code == 403


def test_outsider_cannot_access_project_zones(client: TestClient) -> None:
    owner_headers, _project_id, camera_id = owner_with_camera(client)
    zone_id = client.post(
        "/zones", json=sample_zone_body(camera_id), headers=owner_headers
    ).json()["id"]

    _, outsider_headers = register_and_login(client, email="outsider@example.com")
    assert client.get(
        f"/zones/{zone_id}", headers=outsider_headers
    ).status_code == 403
    assert client.get(
        "/zones", params={"camera_id": camera_id}, headers=outsider_headers
    ).status_code == 403


def test_zones_are_scoped_per_camera(client: TestClient) -> None:
    headers, project_id, camera_id = owner_with_camera(client)
    other_camera = create_camera(
        client, headers, project_id=project_id, name="Back Door"
    )
    client.post("/zones", json=sample_zone_body(camera_id), headers=headers)

    listed = client.get(
        "/zones", params={"camera_id": other_camera["id"]}, headers=headers
    )
    assert listed.status_code == 200
    assert listed.json() == []
