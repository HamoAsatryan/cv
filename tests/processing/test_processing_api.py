"""End-to-end REST tests for the processing endpoints and their status codes."""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from processing.api.container import ProcessingContainer
from tests.processing.conftest import (
    job_body,
    owner_with_project_and_camera,
)


# ── Authentication ──────────────────────────────────────────────────────────
def test_requires_authentication(client: TestClient) -> None:
    response = client.get("/processing/jobs", params={"project_id": str(uuid4())})
    assert response.status_code == 401


# ── Full lifecycle as an authorised manager ─────────────────────────────────
def test_full_lifecycle_as_owner(
    client: TestClient, container: ProcessingContainer
) -> None:
    headers, project_id, camera_id = owner_with_project_and_camera(client, container)

    created = client.post(
        "/processing/jobs", json=job_body(camera_id), headers=headers
    )
    assert created.status_code == 201, created.text
    job = created.json()
    assert job["state"] == "pending"
    assert job["camera_id"] == camera_id
    assert job["project_id"] == project_id
    assert job["event_source"] == f"camera:{camera_id}"
    assert job["profile"]["name"] == "realtime"
    job_id = job["id"]

    # Read + list.
    assert client.get(f"/processing/jobs/{job_id}", headers=headers).status_code == 200
    listed = client.get(
        "/processing/jobs", params={"project_id": project_id}, headers=headers
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    # List filtered by camera.
    by_camera = client.get(
        "/processing/jobs",
        params={"project_id": project_id, "camera_id": camera_id},
        headers=headers,
    )
    assert by_camera.status_code == 200
    assert len(by_camera.json()) == 1

    # Start → running (persisted state is deterministic).
    started = client.post(f"/processing/jobs/{job_id}/start", headers=headers)
    assert started.status_code == 200, started.text
    assert started.json()["job"]["state"] == "running"

    # Status probe.
    status = client.get(f"/processing/jobs/{job_id}/status", headers=headers)
    assert status.status_code == 200
    assert status.json()["job"]["state"] == "running"
    assert status.json()["health"]["health"] in {"healthy", "degraded"}

    # Stop → stopped.
    stopped = client.post(f"/processing/jobs/{job_id}/stop", headers=headers)
    assert stopped.status_code == 200
    assert stopped.json()["job"]["state"] == "stopped"
    assert stopped.json()["session"] is None

    # Restart → running.
    restarted = client.post(f"/processing/jobs/{job_id}/restart", headers=headers)
    assert restarted.status_code == 200
    assert restarted.json()["job"]["state"] == "running"


# ── Profile selection ────────────────────────────────────────────────────────
def test_create_with_named_profile(
    client: TestClient, container: ProcessingContainer
) -> None:
    headers, _project_id, camera_id = owner_with_project_and_camera(client, container)
    body = job_body(camera_id, name="Batch", profile="offline_batch")
    created = client.post("/processing/jobs", json=body, headers=headers)
    assert created.status_code == 201, created.text
    assert created.json()["profile"]["name"] == "offline_batch"
    assert created.json()["profile"]["continuous"] is False


# ── Validation / conflict / state mapping ───────────────────────────────────
def test_unknown_camera_on_create_is_404(
    client: TestClient, container: ProcessingContainer
) -> None:
    headers, _project_id, _camera_id = owner_with_project_and_camera(client, container)
    body = job_body(str(uuid4()))
    assert client.post("/processing/jobs", json=body, headers=headers).status_code == 404


def test_duplicate_name_is_409(
    client: TestClient, container: ProcessingContainer
) -> None:
    headers, _project_id, camera_id = owner_with_project_and_camera(client, container)
    client.post("/processing/jobs", json=job_body(camera_id), headers=headers)
    dup = client.post("/processing/jobs", json=job_body(camera_id), headers=headers)
    assert dup.status_code == 409


def test_unknown_job_is_404(
    client: TestClient, container: ProcessingContainer
) -> None:
    headers, _project_id, _camera_id = owner_with_project_and_camera(client, container)
    assert (
        client.get(f"/processing/jobs/{uuid4()}", headers=headers).status_code == 404
    )


def test_stopping_never_started_job_is_409(
    client: TestClient, container: ProcessingContainer
) -> None:
    headers, _project_id, camera_id = owner_with_project_and_camera(client, container)
    job_id = client.post(
        "/processing/jobs", json=job_body(camera_id), headers=headers
    ).json()["id"]
    # PENDING → stop is an illegal transition (never started).
    response = client.post(f"/processing/jobs/{job_id}/stop", headers=headers)
    assert response.status_code == 409
