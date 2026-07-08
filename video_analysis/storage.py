"""
video_analysis/storage.py
-------------------------
A filesystem implementation of the :class:`~video_analysis.ports.VideoFileStore`
port.

Uploaded bytes are written under a configurable directory using the UUID-based
``stored_filename`` chosen by the service (which preserves the original
extension). The store returns the absolute path the processing pipeline opens as
the temporary camera's ``stream_url``. It never interprets the file's contents —
probing is the metadata probe's job.
"""

from __future__ import annotations

from pathlib import Path

from video_analysis.errors import VideoStorageError
from video_analysis.ports import VideoFileStore


class FilesystemVideoStore(VideoFileStore):
    """Stores uploaded videos as files under a base directory.

    Args:
        base_dir: The directory uploaded files are written to. Created (with
            parents) on construction if it does not exist.
    """

    def __init__(self, base_dir: str | Path) -> None:
        self._base_dir = Path(base_dir)
        try:
            self._base_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:  # pragma: no cover - environment-specific
            raise VideoStorageError(
                f"could not create video storage directory {self._base_dir}: {exc}"
            ) from exc

    @property
    def base_dir(self) -> Path:
        """The base directory uploaded files are written to."""
        return self._base_dir

    def save(self, *, stored_filename: str, content: bytes) -> str:
        cleaned = stored_filename.strip()
        if not cleaned:
            raise VideoStorageError("stored_filename must not be empty")
        # Guard against path traversal: only a bare filename is accepted.
        if Path(cleaned).name != cleaned:
            raise VideoStorageError("stored_filename must be a bare filename")
        target = self._base_dir / cleaned
        try:
            target.write_bytes(content)
        except OSError as exc:
            raise VideoStorageError(
                f"could not write video file {target}: {exc}"
            ) from exc
        return str(target.resolve())

    def delete(self, path: str) -> None:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError as exc:
            raise VideoStorageError(
                f"could not delete video file {path}: {exc}"
            ) from exc

    def exists(self, path: str) -> bool:
        return Path(path).is_file()


__all__ = ["FilesystemVideoStore"]
