"""
video_analysis/config.py
------------------------
The Video Analysis context's domain-side configuration value object.

It carries the orchestration knobs the service needs — where uploads live, which
containers are accepted, and how the reused offline processing profile is tuned —
without any presentation concern. The processing profile itself is the frozen
:class:`~processing.domain.ProcessingProfile.offline_batch` preset, reused
verbatim; the only override is the frame ceiling, raised high enough that a whole
file is processed until OpenCV reports end-of-stream rather than being truncated
at the default batch cap.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from processing.domain import ProcessingProfile

#: The video containers accepted for upload (lower-case extensions incl. dot).
DEFAULT_SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".mp4", ".mov", ".avi"})

#: The default directory uploaded videos are stored under.
DEFAULT_STORAGE_DIR: str = "uploads/videos"

#: The frame ceiling for an offline run. High enough that a real file completes
#: at its natural end-of-stream long before the cap; it exists only as a guard
#: against an unbounded source.
DEFAULT_MAX_FRAMES: int = 5_000_000


@dataclass(frozen=True, slots=True)
class VideoAnalysisConfig:
    """
    Immutable orchestration configuration for the Video Analysis context.

    Attributes:
        storage_dir: Directory uploaded videos are stored under.
        supported_extensions: Accepted lower-case file extensions (incl. dot).
        max_frames: The offline-run frame ceiling (a guard, not a target).
    """

    storage_dir: str = DEFAULT_STORAGE_DIR
    supported_extensions: frozenset[str] = field(
        default_factory=lambda: DEFAULT_SUPPORTED_EXTENSIONS
    )
    max_frames: int = DEFAULT_MAX_FRAMES

    def __post_init__(self) -> None:
        if not self.storage_dir.strip():
            raise ValueError("storage_dir must not be empty")
        if not self.supported_extensions:
            raise ValueError("supported_extensions must not be empty")
        if self.max_frames <= 0:
            raise ValueError("max_frames must be positive")

    def offline_profile(self) -> ProcessingProfile:
        """
        Return the reused ``offline_batch`` profile with the frame ceiling set.

        Reuses :meth:`ProcessingProfile.offline_batch` verbatim (finite,
        unpaced, batched) and only stamps ``metadata['max_frames']`` so the CV
        frame source processes the whole file up to the configured guard.
        """
        preset = ProcessingProfile.offline_batch()
        metadata = dict(preset.metadata)
        metadata["max_frames"] = self.max_frames
        return ProcessingProfile(
            name=preset.name,
            target_fps=preset.target_fps,
            detection_interval=preset.detection_interval,
            max_queue_size=preset.max_queue_size,
            batch_size=preset.batch_size,
            continuous=preset.continuous,
            metadata=metadata,
        )


__all__ = [
    "DEFAULT_SUPPORTED_EXTENSIONS",
    "DEFAULT_STORAGE_DIR",
    "DEFAULT_MAX_FRAMES",
    "VideoAnalysisConfig",
]
