"""
video_analysis/ports.py
------------------------
The abstractions the Video Analysis context depends on.

The :class:`~video_analysis.service.VideoAnalysisService` depends only on these
ports; concrete adapters implement them elsewhere (a SQLAlchemy repository, a
filesystem video store, an OpenCV metadata probe). This keeps the orchestration
service free of any framework, filesystem, or CV dependency (Dependency
Inversion, Clean Architecture).

* :class:`UploadedVideoRepository` — persistence of the :class:`UploadedVideo`
  aggregate.
* :class:`VideoFileStore` — durable storage of the raw uploaded bytes under a
  UUID filename, and their retrieval/removal.
* :class:`VideoMetadataProbe` — extraction of technical
  :class:`~video_analysis.domain.VideoMetadata` from a stored file.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from uuid import UUID

from analytics import AnalyticsWindow
from composition import PlatformAnalysis

from video_analysis.domain import UploadedVideo, VideoMetadata


class UploadedVideoRepository(ABC):
    """Persists and retrieves the :class:`UploadedVideo` aggregate."""

    @abstractmethod
    def add(self, video: UploadedVideo) -> None:
        """Persist a new uploaded-video record."""
        raise NotImplementedError

    @abstractmethod
    def get(self, video_id: UUID) -> UploadedVideo | None:
        """Return the video with ``video_id``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def update(self, video: UploadedVideo) -> None:
        """Persist mutations to an existing uploaded-video record."""
        raise NotImplementedError

    @abstractmethod
    def remove(self, video_id: UUID) -> None:
        """Delete the video with ``video_id`` (idempotent)."""
        raise NotImplementedError

    @abstractmethod
    def list_for_project(self, project_id: UUID) -> list[UploadedVideo]:
        """Return every uploaded video belonging to ``project_id``."""
        raise NotImplementedError


class VideoFileStore(ABC):
    """
    Durable storage of raw uploaded video bytes.

    Implementations generate a UUID-based filename (preserving the original
    extension) and return an absolute path the processing pipeline can open.
    """

    @abstractmethod
    def save(self, *, stored_filename: str, content: bytes) -> str:
        """
        Persist ``content`` under ``stored_filename`` and return its absolute path.

        Raises:
            VideoStorageError: The file could not be written.
        """
        raise NotImplementedError

    @abstractmethod
    def delete(self, path: str) -> None:
        """Delete the file at ``path`` (idempotent; never raises for absence)."""
        raise NotImplementedError

    @abstractmethod
    def exists(self, path: str) -> bool:
        """Return whether a file exists at ``path``."""
        raise NotImplementedError


class VideoMetadataProbe(ABC):
    """Extracts technical metadata from a stored video file."""

    @abstractmethod
    def probe(self, path: str) -> VideoMetadata:
        """
        Return the :class:`VideoMetadata` for the file at ``path``.

        Implementations must degrade gracefully: an unreadable or unsupported
        file yields an all-zero :class:`VideoMetadata` rather than raising, so a
        probe failure never blocks an upload.
        """
        raise NotImplementedError


class AnalysisGateway(ABC):
    """
    The read-side port the service reaches the composed platform through.

    It is the *only* seam between the Video Analysis orchestration and the
    downstream Storage → Analytics → Business → Recommendation → Dashboard
    pipeline. The service never computes a metric itself; it flushes the buffered
    events and asks this gateway to run one end-to-end read pass scoped to a
    single video's event source.
    """

    @abstractmethod
    def flush(self) -> None:
        """Drain the persistence bridge so every published event is queryable."""
        raise NotImplementedError

    @abstractmethod
    def analyze(self, window: AnalyticsWindow) -> PlatformAnalysis:
        """Run one read pass across the enabled subsystems for ``window``."""
        raise NotImplementedError


__all__ = [
    "UploadedVideoRepository",
    "VideoFileStore",
    "VideoMetadataProbe",
    "AnalysisGateway",
]
