r"""
run_gateway_api.py
------------------
Single-gateway launcher that serves the whole backend the web console needs on
one port: Identity, Cameras, Processing, Runtime and Video Analysis, all sharing
one database (``identity.db``) and one event store (``events.db``).

What this adds over the stock apps
----------------------------------
* The plain Processing app does not persist events (only a *runtime* wires
  storage onto the bus). This gateway reuses the Video Analysis container — which
  owns a ``PlatformRuntime`` that persists events — and additionally mounts the
  Cameras router, so camera CRUD, processing jobs, and the dashboard line up.
* **Zone-driven counting.** The engine's per-camera pipeline factory is replaced
  with a zone-aware one: when a job starts, it reads that camera's zones (drawn
  in the web Zone Editor), converts their normalised polygons to pixels, and
  builds a per-camera event config — a ``ZoneType.ENTRY`` polygon becomes a
  visitor counter, a ``ZoneType.CHECKOUT`` polygon becomes the cashier zone. If a
  camera has no zones, it falls back to the hard-coded ``ENTRANCE_LINE`` below.
* **Camera snapshot** endpoint (``GET /cameras/{id}/snapshot``) returns a JPEG
  frame from the camera's source so the Zone Editor can draw over the real video.

Run (from the project root):

    $env:RIP_IDENTITY_JWT_SECRET="..."   # same secret the Identity API uses
    .\.venv\Scripts\python.exe run_gateway_api.py
"""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import Any
from uuid import UUID

import cv2
import uvicorn
from fastapi import HTTPException, Response

# Register the zones table on the shared metadata so create_schema builds it too.
import zones.orm  # noqa: F401,E402  (import for side effect: table registration)
from cameras.api.container import CameraContainer
from cameras.api.dependencies import STATE_CAMERA_CONTAINER, CameraServiceDep
from cameras.api.errors import register_exception_handlers as register_camera_errors
from cameras.api.router import router as camera_router
from cameras.domain import Camera
from identity_api.dependencies import CurrentUser
from processing.cv.config import (
    CashierZoneConfig,
    CVPipelineConfig,
    DetectorConfig,
    EntryZoneConfig,
    EventBuilderConfig,
    LineCrossingConfig,
    TrackerConfig,
)
from processing.cv.pipeline import align_config_to_camera, build_cv_pipeline
from processing.domain import ProcessingProfile
from processing.pipeline import StagedDetectionPipeline
from runtime.config import RuntimeConfig
from video_analysis.api.config import VideoAnalysisApiSettings
from video_analysis.api.container import (
    VideoAnalysisContainer,
    build_video_analysis_container,
)
from video_analysis.api.factory import create_video_analysis_app
from zones.domain import ZoneType
from zones.factory import build_zone_service

logger = logging.getLogger("gateway")

# Source frame rate of the footage (entrance.mp4 is ~12 fps).
FPS = 12

# Fallback counting line at the shop doorway, used ONLY for cameras that have no
# zones drawn in the Zone Editor. Once you draw an "entry" (and/or "checkout")
# zone on a camera, that camera uses its zones instead of this line.
ENTRANCE_LINE = LineCrossingConfig(
    start=(215, 45),
    end=(235, 445),
    entry_direction="left",
    cooldown_seconds=2.0,
)

CV_CONFIG = CVPipelineConfig(
    detector=DetectorConfig(model_path="yolov8s.pt", confidence=0.3),
    tracker=TrackerConfig(frame_rate=FPS),
    events=EventBuilderConfig(fps=FPS, line=ENTRANCE_LINE),
)

# Dwell / cooldown defaults applied to zones coming from the editor.
_ENTRY_COOLDOWN_SECONDS = 2.0
_CASHIER_MIN_SECONDS = 2.0

# Cache probed video resolutions so we don't reopen the file on every job start.
_RESOLUTION_CACHE: dict[str, tuple[int, int]] = {}


def _probe_resolution(stream_url: str) -> tuple[int, int]:
    """Return the ``(width, height)`` of a camera source (cached)."""
    cached = _RESOLUTION_CACHE.get(stream_url)
    if cached is not None:
        return cached
    capture = cv2.VideoCapture(stream_url)
    try:
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)) or 1920
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 1080
    finally:
        capture.release()
    _RESOLUTION_CACHE[stream_url] = (width, height)
    return width, height


def _polygon_to_pixels(
    polygon: Any, width: int, height: int
) -> tuple[tuple[float, float], ...]:
    """
    Convert a zone polygon to pixel coordinates for the CV event builder.

    Zones drawn in the web editor are normalised to ``0..1``; if a polygon looks
    like it is already in pixels (any coordinate > 2) it is used as-is.
    """
    points = polygon.points
    normalised = all(p.x <= 2.0 and p.y <= 2.0 for p in points)
    if normalised:
        return tuple((p.x * width, p.y * height) for p in points)
    return tuple((p.x, p.y) for p in points)


def _events_config_from_zones(
    base: EventBuilderConfig, zones: list[Any], width: int, height: int
) -> EventBuilderConfig | None:
    """
    Build a per-camera :class:`EventBuilderConfig` from its zones.

    Returns ``None`` when no usable (enabled entry/checkout) zone exists, so the
    caller can fall back to the global config.
    """
    entry = next(
        (z for z in zones if z.is_enabled and z.type is ZoneType.ENTRY), None
    )
    checkout = next(
        (z for z in zones if z.is_enabled and z.type is ZoneType.CHECKOUT), None
    )
    if entry is None and checkout is None:
        return None

    entry_zone = None
    if entry is not None:
        entry_zone = EntryZoneConfig(
            polygon=_polygon_to_pixels(entry.polygon, width, height),
            cooldown_seconds=_ENTRY_COOLDOWN_SECONDS,
        )
    cashier_zone = None
    if checkout is not None:
        cashier_zone = CashierZoneConfig(
            polygon=_polygon_to_pixels(checkout.polygon, width, height),
            min_seconds=_CASHIER_MIN_SECONDS,
        )
    # When an entry zone drives counting, drop the fallback line to avoid
    # double-counting the same visitors.
    line = None if entry_zone is not None else base.line
    return replace(base, line=line, entry_zone=entry_zone, cashier_zone=cashier_zone)


def make_zone_aware_pipeline_factory(
    container: VideoAnalysisContainer, base_config: CVPipelineConfig
):
    """Build a pipeline factory that tunes each camera from its saved zones."""

    def factory(
        camera: Camera, profile: ProcessingProfile
    ) -> StagedDetectionPipeline:
        events = base_config.events
        try:
            with container.identity.unit_of_work() as uow:
                service = build_zone_service(
                    uow.session, clock=container.identity.clock
                )
                zones = list(service.list_for_camera(camera.camera_id))
        except Exception:  # noqa: BLE001 - never let zone lookup break a run
            logger.exception("zone lookup failed for camera %s", camera.camera_id)
            zones = []

        if zones:
            width, height = _probe_resolution(camera.stream_url)
            derived = _events_config_from_zones(
                base_config.events, zones, width, height
            )
            if derived is not None:
                events = derived
                logger.info(
                    "camera %s: using %d zone(s) for counting "
                    "(entry_zone=%s, cashier_zone=%s)",
                    camera.camera_id,
                    len(zones),
                    events.entry_zone is not None,
                    events.cashier_zone is not None,
                )

        config = replace(base_config, events=events)
        aligned = align_config_to_camera(config, camera)
        return build_cv_pipeline(source=camera.event_source, config=aligned)

    return factory


def _grab_frame(stream_url: str) -> Any | None:
    """Read a representative frame (skipping any black intro) from a source."""
    capture = cv2.VideoCapture(stream_url)
    try:
        if not capture.isOpened():
            return None
        total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        if total > 30:
            capture.set(cv2.CAP_PROP_POS_FRAMES, min(300, total // 10))
        ok, frame = capture.read()
        return frame if ok else None
    finally:
        capture.release()


def _register_snapshot_route(app: Any) -> None:
    """Mount ``GET /cameras/{camera_id}/snapshot`` returning a JPEG frame."""

    @app.get("/cameras/{camera_id}/snapshot", tags=["cameras"])
    def camera_snapshot(  # noqa: ANN202 - FastAPI route
        camera_id: UUID,
        _user: CurrentUser,
        cameras: CameraServiceDep,
    ) -> Response:
        camera = cameras.get(camera_id)
        frame = _grab_frame(camera.stream_url)
        if frame is None:
            raise HTTPException(
                status_code=422,
                detail="could not read a frame from the camera source",
            )
        ok, buffer = cv2.imencode(".jpg", frame)
        if not ok:
            raise HTTPException(status_code=500, detail="failed to encode frame")
        return Response(content=buffer.tobytes(), media_type="image/jpeg")


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = VideoAnalysisApiSettings.from_env()
    video_container = build_video_analysis_container(
        video_config=settings.to_video_config(),
        runtime_config=RuntimeConfig(),
        use_cv=True,
        cv_config=CV_CONFIG,
    )
    app = create_video_analysis_app(settings=settings, container=video_container)

    # Mount the Cameras router on the shared identity container.
    app.state.__setattr__(
        STATE_CAMERA_CONTAINER, CameraContainer(video_container.identity)
    )
    register_camera_errors(app)
    app.include_router(camera_router)
    _register_snapshot_route(app)

    # Make each camera's pipeline read its own zones for counting.
    video_container.processing.engine._pipeline_factory = (  # noqa: SLF001
        make_zone_aware_pipeline_factory(video_container, CV_CONFIG)
    )

    uvicorn.run(app, host="127.0.0.1", port=8005)


if __name__ == "__main__":
    main()
