"""
video_analysis/errors.py
------------------------
The Video Analysis context's domain-typed exception hierarchy.

Every failure raised inside the Offline Video Analysis module is a subclass of
:class:`VideoAnalysisError`, so the presentation layer can catch one base type
and map each variant onto the right HTTP status without ever seeing a raw
SQLAlchemy, filesystem, or runtime exception (Dependency Inversion, Clean
Architecture).

Hierarchy::

    VideoAnalysisError                (base — all video-analysis failures)
    ├── VideoNotFoundError            (no such uploaded video)
    ├── UnsupportedVideoError         (unsupported container/extension)
    ├── VideoStateError               (an illegal lifecycle transition)
    └── VideoStorageError             (a video file could not be stored/read)
"""

from __future__ import annotations


class VideoAnalysisError(Exception):
    """Base class for every failure raised by the Video Analysis context."""


class VideoNotFoundError(VideoAnalysisError):
    """No uploaded video matched the supplied identifier."""


class UnsupportedVideoError(VideoAnalysisError):
    """The uploaded file is not a supported video container."""


class VideoStateError(VideoAnalysisError):
    """The requested lifecycle transition is not allowed from the current state."""


class VideoStorageError(VideoAnalysisError):
    """A video file could not be persisted to (or removed from) storage."""


__all__ = [
    "VideoAnalysisError",
    "VideoNotFoundError",
    "UnsupportedVideoError",
    "VideoStateError",
    "VideoStorageError",
]
