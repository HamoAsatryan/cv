"""
video_analysis
--------------
The Offline Video Analysis bounded context.

This context lets a user upload a video file (MP4/MOV/AVI) and have it processed
through the **existing** platform end to end: it creates an internal, temporary
:class:`~cameras.domain.Camera` of type :class:`~cameras.domain.CameraType.VIDEO_FILE`,
runs it through the **real** processing engine (OpenCV → YOLO → ByteTrack →
CVEventBuilder → EventBus) exactly as an RTSP camera would be, lets the storage
bridge persist the produced events, and finally exposes a finished analysis
report assembled from the already-existing Dashboard, Analytics, Business and
Recommendation subsystems.

The layer **owns orchestration only**. It never computes analytics, never
re-implements the CV pipeline, and never duplicates processing code — every
heavy lift is delegated to the frozen subsystems it composes. The temporary
camera lives purely in memory for the duration of a run, so it never appears
among a project's permanent cameras.
"""

from __future__ import annotations

from video_analysis.config import VideoAnalysisConfig
from video_analysis.domain import (
    UploadedVideo,
    VideoAnalysisReport,
    VideoAnalysisStatus,
    VideoMetadata,
    VideoStatus,
)
from video_analysis.errors import (
    UnsupportedVideoError,
    VideoAnalysisError,
    VideoNotFoundError,
    VideoStateError,
    VideoStorageError,
)
from video_analysis.service import VideoAnalysisService

__all__ = [
    "UploadedVideo",
    "VideoAnalysisReport",
    "VideoAnalysisStatus",
    "VideoAnalysisConfig",
    "VideoMetadata",
    "VideoStatus",
    "VideoAnalysisError",
    "VideoNotFoundError",
    "VideoStateError",
    "VideoStorageError",
    "UnsupportedVideoError",
    "VideoAnalysisService",
]
