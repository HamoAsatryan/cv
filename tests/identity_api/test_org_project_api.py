"""Organization/project endpoint tests, focused on RBAC enforcement."""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from identity_api.container import IdentityContainer

from tests.identity_api.conftest import (
    promote_super_admin,
    register_and_login,
)


def test_create_and_list_organizations(client: TestClient) -> None:
    _, headers = register_and_login(client, email="owner@b.com")
    created = client.post(
        "/organizations", json={"name": "Acme Retail"}, headers=headers
    )
    assert created.status_code == 201
    org = created.json()
    assert org["slug"] == "acme-retail"

    listed = client.get("/organizations", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1


def test_non_member_cannot_read_organization(client: TestClient) -> None:
    _, owner_headers = register_and_login(client, email="owner@b.com")
    org = client.post(
        "/organizations", json={"name": "Acme"}, headers=owner_headers
    ).json()

    _, outsider_headers = register_and_login(client, email="outsider@b.com")
    response = client.get(
        f"/organizations/{org['id']}", headers=outsider_headers
    )
    assert response.status_code == 403


def test_owner_can_read_and_add_member(client: TestClient) -> None:
    _, owner_headers = register_and_login(client, email="owner@b.com")
    org = client.post(
        "/organizations", json={"name": "Acme"}, headers=owner_headers
    ).json()

    new_user_id, _ = register_and_login(client, email="member@b.com")
    added = client.post(
        f"/organizations/{org['id']}/members",
        json={"user_id": new_user_id, "role": "viewer"},
        headers=owner_headers,
    )
    assert added.status_code == 201
    assert added.json()["role"] == "viewer"

    members = client.get(
        f"/organizations/{org['id']}/members", headers=owner_headers
    )
    assert members.status_code == 200
    assert len(members.json()) == 2


def test_viewer_cannot_manage_members(client: TestClient) -> None:
    _, owner_headers = register_and_login(client, email="owner@b.com")
    org = client.post(
        "/organizations", json={"name": "Acme"}, headers=owner_headers
    ).json()

    viewer_id, viewer_headers = register_and_login(client, email="viewer@b.com")
    client.post(
        f"/organizations/{org['id']}/members",
        json={"user_id": viewer_id, "role": "viewer"},
        headers=owner_headers,
    )
    # A viewer lacks manage_members.
    denied = client.post(
        f"/organizations/{org['id']}/members",
        json={"user_id": str(uuid4()), "role": "viewer"},
        headers=viewer_headers,
    )
    assert denied.status_code == 403


def test_project_lifecycle_with_permissions(client: TestClient) -> None:
    _, owner_headers = register_and_login(client, email="owner@b.com")
    org = client.post(
        "/organizations", json={"name": "Acme"}, headers=owner_headers
    ).json()

    # Owner (org admin) can create a project.
    created = client.post(
        "/projects",
        json={"organization_id": org["id"], "name": "Store 1"},
        headers=owner_headers,
    )
    assert created.status_code == 201
    project = created.json()
    assert project["is_active"] is True

    # Deactivate then reactivate.
    deactivated = client.post(
        f"/projects/{project['id']}/deactivate", headers=owner_headers
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False

    activated = client.post(
        f"/projects/{project['id']}/activate", headers=owner_headers
    )
    assert activated.json()["is_active"] is True

    # List by organization.
    listed = client.get(
        "/projects",
        params={"organization_id": org["id"]},
        headers=owner_headers,
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1


def test_viewer_cannot_create_project(client: TestClient) -> None:
    _, owner_headers = register_and_login(client, email="owner@b.com")
    org = client.post(
        "/organizations", json={"name": "Acme"}, headers=owner_headers
    ).json()
    viewer_id, viewer_headers = register_and_login(client, email="viewer@b.com")
    client.post(
        f"/organizations/{org['id']}/members",
        json={"user_id": viewer_id, "role": "viewer"},
        headers=owner_headers,
    )
    denied = client.post(
        "/projects",
        json={"organization_id": org["id"], "name": "Store"},
        headers=viewer_headers,
    )
    assert denied.status_code == 403


def test_unknown_project_is_404(client: TestClient) -> None:
    _, headers = register_and_login(client, email="a@b.com")
    response = client.get(f"/projects/{uuid4()}", headers=headers)
    assert response.status_code == 404


def test_super_admin_sees_all_organizations(
    client: TestClient, container: IdentityContainer
) -> None:
    # Two owners create their own organizations.
    _, headers_a = register_and_login(client, email="a@b.com")
    client.post("/organizations", json={"name": "Acme"}, headers=headers_a)
    _, headers_b = register_and_login(client, email="b@b.com")
    client.post("/organizations", json={"name": "Globex"}, headers=headers_b)

    admin_id, admin_headers = register_and_login(client, email="root@b.com")
    promote_super_admin(container, admin_id)
    # Re-login so the token carries the super-admin claim.
    from tests.identity_api.conftest import auth_headers, login

    tokens = login(client, email="root@b.com")
    listed = client.get("/organizations", headers=auth_headers(tokens["access_token"]))
    assert listed.status_code == 200
    assert len(listed.json()) == 2
