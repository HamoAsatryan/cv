"""Unit tests for the framework-free camera domain (aggregate + value objects)."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest

from cameras.domain import (
    Camera,
    CameraSettings,
    CameraStatus,
    CameraType,
    ReconnectPolicy,
    Resolution,
)
from cameras.errors import CameraStateError

_NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
_LATER = datetime(2026, 1, 2, tzinfo=timezone.utc)


def _camera(**overrides: object) -> Camera:
    base: dict[str, object] = {
        "camera_id": uuid4(),
        "project_id": uuid4(),
        "name": "Front Door",
        "stream_url": "rtsp://camera.local/stream",
        "type": CameraType.RTSP,
        "created_at": _NOW,
        "updated_at": _NOW,
    }
    base.update(overrides)
    return Camera(**base)  # type: ignore[arg-type]


# ── Value-object validation ─────────────────────────────────────────────────
def test_resolution_rejects_non_positive() -> None:
    with pytest.raises(ValueError):
        Resolution(0, 1080)


def test_reconnect_policy_rejects_bad_values() -> None:
    with pytest.raises(ValueError):
        ReconnectPolicy(backoff_seconds=0)
    with pytest.raises(ValueError):
        ReconnectPolicy(max_retries=-1)


def test_settings_round_trip_through_dict() -> None:
    settings = CameraSettings(
        resolution=Resolution(1280, 720),
        fps=30,
        reconnect=ReconnectPolicy(enabled=False, max_retries=5, backoff_seconds=1.5),
        timeout_seconds=7.5,
        metadata={"zone": "entrance"},
    )
    restored = CameraSettings.from_dict(settings.to_dict())
    assert restored == settings


def test_settings_rejects_non_positive_fps() -> None:
    with pytest.raises(ValueError):
        CameraSettings(fps=0)


# ── Stream URL validation ───────────────────────────────────────────────────
def test_rtsp_requires_rtsp_scheme() -> None:
    with pytest.raises(ValueError):
        _camera(stream_url="http://camera.local/stream")


def test_stream_url_must_not_be_empty() -> None:
    with pytest.raises(ValueError):
        _camera(stream_url="   ")


def test_video_file_and_usb_accept_plain_values() -> None:
    assert _camera(type=CameraType.VIDEO_FILE, stream_url="/videos/a.mp4").stream_url
    assert _camera(type=CameraType.USB, stream_url="0").stream_url


# ── Derived identity ────────────────────────────────────────────────────────
def test_event_source_is_stable_pipeline_key() -> None:
    camera = _camera()
    assert camera.event_source == f"camera:{camera.camera_id}"


# ── Lifecycle state machine ─────────────────────────────────────────────────
def test_start_sets_running_and_clears_error() -> None:
    camera = _camera(status=CameraStatus.ERROR, last_error="boom")
    started = camera.start(now=_LATER)
    assert started.status is CameraStatus.RUNNING
    assert started.last_error is None
    assert started.last_started_at == _LATER
    assert started.updated_at == _LATER


def test_stop_returns_to_stopped() -> None:
    camera = _camera(status=CameraStatus.RUNNING)
    assert camera.stop(now=_LATER).status is CameraStatus.STOPPED


def test_disabled_camera_cannot_start_or_stop() -> None:
    camera = _camera(status=CameraStatus.DISABLED)
    with pytest.raises(CameraStateError):
        camera.start(now=_LATER)
    with pytest.raises(CameraStateError):
        camera.stop(now=_LATER)


def test_enable_disable_toggle() -> None:
    camera = _camera(status=CameraStatus.RUNNING)
    disabled = camera.disable(now=_LATER)
    assert disabled.status is CameraStatus.DISABLED
    assert disabled.is_enabled is False
    enabled = disabled.enable(now=_LATER)
    assert enabled.status is CameraStatus.STOPPED
    assert enabled.is_enabled is True


def test_restart_from_error_recovers_to_running() -> None:
    camera = _camera(status=CameraStatus.ERROR, last_error="dropped")
    restarted = camera.restart(now=_LATER)
    assert restarted.status is CameraStatus.RUNNING
    assert restarted.last_error is None


def test_rename_rejects_blank() -> None:
    with pytest.raises(ValueError):
        _camera().rename("  ", now=_LATER)


def test_with_stream_revalidates_for_new_type() -> None:
    camera = _camera(type=CameraType.VIDEO_FILE, stream_url="/videos/a.mp4")
    with pytest.raises(ValueError):
        camera.with_stream(stream_url="/videos/a.mp4", type=CameraType.RTSP, now=_LATER)
