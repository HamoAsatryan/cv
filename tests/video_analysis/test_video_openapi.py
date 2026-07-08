"""
tests/video_analysis/test_video_openapi.py
------------------------------------------
Contract tests asserting the Video Analysis endpoints (and the mounted identity /
processing / runtime surfaces) are present in the generated OpenAPI document.
"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_openapi_exposes_video_endpoints(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]

    assert "post" in paths["/videos"]
    assert "get" in paths["/videos"]
    assert "get" in paths["/videos/{video_id}"]
    assert "delete" in paths["/videos/{video_id}"]
    for control in ("start", "cancel", "restart"):
        assert "post" in paths[f"/videos/{{video_id}}/{control}"]
    assert "get" in paths["/videos/{video_id}/status"]
    assert "get" in paths["/videos/{video_id}/report"]


def test_openapi_mounts_platform_surfaces(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    # Identity, processing and runtime routers are mounted alongside videos.
    assert "/auth/login" in paths
    assert "/processing/jobs" in paths
    assert "/runtime/health" in paths


def test_videos_tag_documented(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    tags = {tag["name"] for tag in schema.get("tags", [])}
    assert "videos" in tags
