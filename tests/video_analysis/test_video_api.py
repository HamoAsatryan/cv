"""
tests/video_analysis/test_video_api.py
--------------------------------------
End-to-end REST tests for the Video Analysis API over the **real** wired app: a
real identity/tenancy database, the real processing engine on the deterministic
placeholder pipeline, and the real composed read-side platform on one in-memory
event bus. A tiny frame budget makes an offline run over the temporary
VIDEO_FILE camera emit a finite, known number of events and complete without
OpenCV or YOLO.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from video_analysis.domain import VideoStatus

from tests.video_analysis.conftest import (
    owner_with_project,
    register_and_login,
    upload_sample,
    wait_until,
)


def test_upload_lists_and_gets(client: TestClient) -> None:
    headers, project_id = owner_with_project(client)
    created = upload_sample(client, headers, project_id=project_id)

    assert created["status"] == VideoStatus.UPLOADED.value
    assert created["original_filename"] == "clip.mp4"
    assert created["stored_filename"].endswith(".mp4")

    listed = client.get(
        "/videos", params={"project_id": project_id}, headers=headers
    )
    assert listed.status_code == 200, listed.text
    assert [v["id"] for v in listed.json()] == [created["id"]]

    fetched = client.get(f"/videos/{created['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["id"] == created["id"]


def test_upload_rejects_unsupported_type(client: TestClient) -> None:
    headers, project_id = owner_with_project(client)
    response = client.post(
        "/videos",
        data={"project_id": project_id},
        files={"file": ("notes.txt", b"hello", "text/plain")},
        headers=headers,
    )
    assert response.status_code == 415, response.text


def test_full_analysis_flow_to_report(client: TestClient) -> None:
    headers, project_id = owner_with_project(client)
    created = upload_sample(client, headers, project_id=project_id)
    video_id = created["id"]

    started = client.post(f"/videos/{video_id}/start", headers=headers)
    assert started.status_code == 200, started.text
    # The tiny placeholder batch may finish before the response is returned, so
    # the start response is either still processing or already completed.
    assert started.json()["video"]["status"] in (
        VideoStatus.PROCESSING.value,
        VideoStatus.COMPLETED.value,
    )

    def _completed() -> bool:
        body = client.get(f"/videos/{video_id}/status", headers=headers).json()
        return bool(body["video"]["status"] == VideoStatus.COMPLETED.value)

    assert wait_until(_completed), "offline run did not complete in time"

    status = client.get(f"/videos/{video_id}/status", headers=headers).json()
    assert status["is_live"] is False
    assert status["progress"] == 1.0
    assert status["frames_processed"] >= 1

    report = client.get(f"/videos/{video_id}/report", headers=headers)
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["video"]["id"] == video_id
    assert body["runtime"]["status"] == VideoStatus.COMPLETED.value
    assert body["runtime"]["events_published"] >= 1
    # The reused subsystems' outputs are present when enabled in the platform.
    assert "dashboard" in body
    assert "business" in body
    assert "recommendations" in body


def test_cancel_rejected_when_not_processing(client: TestClient) -> None:
    # An uploaded (never-started) video cannot be cancelled — the deterministic
    # guard; cancelling a *live* run is covered by the service-level tests.
    headers, project_id = owner_with_project(client)
    created = upload_sample(client, headers, project_id=project_id)
    response = client.post(f"/videos/{created['id']}/cancel", headers=headers)
    assert response.status_code == 409, response.text
    assert response.json()["error_type"] == "VideoStateError"


def test_restart_reprocesses(client: TestClient) -> None:
    headers, project_id = owner_with_project(client)
    created = upload_sample(client, headers, project_id=project_id)
    video_id = created["id"]

    def _completed() -> bool:
        body = client.get(f"/videos/{video_id}/status", headers=headers).json()
        return bool(body["video"]["status"] == VideoStatus.COMPLETED.value)

    client.post(f"/videos/{video_id}/start", headers=headers)
    assert wait_until(_completed)

    restarted = client.post(f"/videos/{video_id}/restart", headers=headers)
    assert restarted.status_code == 200, restarted.text
    # Restart relaunches; the fresh run may again finish near-instantly.
    assert restarted.json()["video"]["status"] in (
        VideoStatus.PROCESSING.value,
        VideoStatus.COMPLETED.value,
    )


def test_delete_removes_video(client: TestClient) -> None:
    headers, project_id = owner_with_project(client)
    created = upload_sample(client, headers, project_id=project_id)
    video_id = created["id"]

    deleted = client.delete(f"/videos/{video_id}", headers=headers)
    assert deleted.status_code == 204, deleted.text
    missing = client.get(f"/videos/{video_id}", headers=headers)
    assert missing.status_code == 404


def test_unknown_video_is_not_found(client: TestClient) -> None:
    headers, _ = owner_with_project(client)
    response = client.get(
        "/videos/00000000-0000-0000-0000-000000000000", headers=headers
    )
    assert response.status_code == 404


def test_requires_authentication(client: TestClient) -> None:
    response = client.get(
        "/videos", params={"project_id": "00000000-0000-0000-0000-000000000000"}
    )
    assert response.status_code == 401


def test_forbidden_for_non_member(client: TestClient) -> None:
    owner_headers, project_id = owner_with_project(client)
    upload_sample(client, owner_headers, project_id=project_id)
    # A second, unrelated user may not read the project's videos.
    _, outsider = register_and_login(client, email="outsider@example.com")
    response = client.get(
        "/videos", params={"project_id": project_id}, headers=outsider
    )
    assert response.status_code == 403
