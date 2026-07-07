"""
video_analysis/factory.py
-------------------------
Composition helpers for the Video Analysis context.

* :func:`build_video_file_store` / :func:`build_video_metadata_probe` build the
  long-lived filesystem store and OpenCV probe a container owns for the whole
  application lifetime.
* :func:`build_video_analysis_service` builds a per-request
  :class:`~video_analysis.service.VideoAnalysisService` bound to a session,
  wiring the SQL uploaded-video repository over that session alongside the
  shared store, probe, processing engine, analysis gateway and clock.

The processing engine and the :class:`~video_analysis.ports.AnalysisGateway`
(over the running :class:`~composition.RetailIntelligencePlatform`) are supplied
by the caller — the Video Analysis context never constructs the pipeline or the
downstream subsystems itself; it only orchestrates them.
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.orm import Session

from event_bus import EventBus
from identity.ports.clock import Clock
from processing.ports import ProcessingEngine

from video_analysis.config import VideoAnalysisConfig
from video_analysis.gateway import PlatformAnalysisGateway
from video_analysis.probe import OpenCVVideoProbe
from video_analysis.ports import (
    AnalysisGateway,
    VideoFileStore,
    VideoMetadataProbe,
)
from video_analysis.repository import SqlUploadedVideoRepository
from video_analysis.service import VideoAnalysisService
from video_analysis.storage import FilesystemVideoStore

__all__ = [
    "build_video_file_store",
    "build_video_metadata_probe",
    "build_video_analysis_service",
    "PlatformAnalysisGateway",
]


def build_video_file_store(
    config: VideoAnalysisConfig, *, base_dir: str | Path | None = None
) -> FilesystemVideoStore:
    """Build the shared filesystem video store for ``config``."""
    return FilesystemVideoStore(base_dir if base_dir is not None else config.storage_dir)


def build_video_metadata_probe() -> OpenCVVideoProbe:
    """Build the shared OpenCV metadata probe."""
    return OpenCVVideoProbe()


def build_video_analysis_service(
    session: Session,
    *,
    store: VideoFileStore,
    probe: VideoMetadataProbe,
    engine: ProcessingEngine,
    gateway: AnalysisGateway,
    clock: Clock,
    config: VideoAnalysisConfig,
    bus: EventBus | None = None,
) -> VideoAnalysisService:
    """
    Build a :class:`VideoAnalysisService` bound to ``session`` and the shared deps.

    When ``bus`` is supplied (the same shared bus the processing engine publishes
    onto), a successful analysis publishes a
    :class:`~platform_events.VideoAnalysisCompleted` event the notification
    platform reacts to.
    """
    return VideoAnalysisService(
        videos=SqlUploadedVideoRepository(session),
        store=store,
        probe=probe,
        engine=engine,
        gateway=gateway,
        clock=clock,
        config=config,
        bus=bus,
    )
