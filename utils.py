"""
utils.py
--------
Shared helpers for the CV-MVP pipelines:
  * logging setup
  * validated video opening / writer creation / model resolution
  * geometry helpers
  * track dataclasses (PersonTrack, EntranceTrack)
  * stale-track cleanup
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from datetime import timedelta
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

Point = Tuple[int, int]

# ──────────────────────────────────────────────────────────────
# Logging
# ──────────────────────────────────────────────────────────────
def get_logger(name: str = "cvmvp", level: int = logging.INFO) -> logging.Logger:
    """Return a configured logger (idempotent — safe to call repeatedly)."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S")
        )
        logger.addHandler(handler)
        logger.propagate = False
    logger.setLevel(level)
    return logger


# ──────────────────────────────────────────────────────────────
# Time formatting
# ──────────────────────────────────────────────────────────────
def format_time(seconds: float) -> str:
    return str(timedelta(seconds=int(seconds)))


# ──────────────────────────────────────────────────────────────
# Validated video I/O
# ──────────────────────────────────────────────────────────────
@dataclass
class VideoInfo:
    cap: cv2.VideoCapture
    fps: float
    width: int
    height: int


def open_video(path: str) -> VideoInfo:
    """Open a video file with full validation (existence, open, fps, size)."""
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Video file not found: {path}")

    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        cap.release()
        raise RuntimeError(f"Could not open video (corrupt/unsupported codec?): {path}")

    fps = cap.get(cv2.CAP_PROP_FPS)
    if not fps or fps <= 0:
        cap.release()
        raise ValueError(f"Invalid FPS ({fps}) reported for video: {path}")

    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if width <= 0 or height <= 0:
        cap.release()
        raise ValueError(f"Invalid frame size ({width}x{height}) for video: {path}")

    return VideoInfo(cap=cap, fps=float(fps), width=width, height=height)


def create_writer(path: str, fps: float, width: int, height: int) -> cv2.VideoWriter:
    """Create an mp4 VideoWriter, raising if it failed to open."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(path, fourcc, fps, (width, height))
    if not writer.isOpened():
        raise RuntimeError(f"Could not open VideoWriter for: {path}")
    return writer


_AUTO_MODEL_RE = re.compile(r"^yolov\d+[nsmlx]?\.pt$", re.IGNORECASE)


def resolve_model_path(path: str, logger: Optional[logging.Logger] = None) -> str:
    """
    Validate the model path. If the file exists, use it. If it is a known
    ultralytics model name, allow ultralytics to auto-download it (warn).
    Otherwise raise.
    """
    if os.path.isfile(path):
        return path
    if _AUTO_MODEL_RE.match(os.path.basename(path)):
        if logger:
            logger.warning("Model '%s' not found locally; ultralytics will download it.", path)
        return path
    raise FileNotFoundError(f"Model file not found and not an auto-downloadable name: {path}")


# ──────────────────────────────────────────────────────────────
# Geometry
# ──────────────────────────────────────────────────────────────
def get_center(box: Sequence[float]) -> Point:
    x1, y1, x2, y2 = box
    return int((x1 + x2) / 2), int((y1 + y2) / 2)


def side_of_line(point: Point, line_start: Point, line_end: Point) -> float:
    """Signed value: >0 on one side of the line, <0 on the other, 0 on the line."""
    x, y = point
    x1, y1 = line_start
    x2, y2 = line_end
    return (x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)


def point_in_polygon(point: Point, polygon: Sequence[Point]) -> bool:
    px, py = point
    poly = np.array(polygon, dtype=np.int32)
    return cv2.pointPolygonTest(poly, (float(px), float(py)), False) >= 0


# ──────────────────────────────────────────────────────────────
# Track dataclasses
# ──────────────────────────────────────────────────────────────
@dataclass
class EntranceTrack:
    """State for a single tracked person at the entrance line."""
    track_id: int
    last_side: Optional[float] = None
    last_event_time: float = -1e9
    last_seen_frame: int = 0


@dataclass
class PersonTrack:
    """State for a single tracked person inside the store."""
    track_id: int
    first_frame: int
    last_frame: int
    last_seen_frame: int
    cashier_frames: int = 0       # current consecutive run inside the zone
    max_cashier_frames: int = 0   # longest consecutive run observed
    visited_cashier: bool = False

    def to_summary(self, fps: float) -> dict:
        duration_sec = (self.last_frame - self.first_frame) / fps
        cashier_sec = self.max_cashier_frames / fps
        return {
            "track_id": self.track_id,
            "duration_sec": round(duration_sec, 1),
            "duration_fmt": format_time(duration_sec),
            "cashier_sec": round(cashier_sec, 1),
            "bought": self.visited_cashier,
        }


# ──────────────────────────────────────────────────────────────
# Stale-track cleanup (bounds memory on long videos)
# ──────────────────────────────────────────────────────────────
def pop_stale_tracks(tracks: Dict[int, object], current_frame: int, max_age_frames: float) -> List[object]:
    """
    Remove and return tracks not seen for more than ``max_age_frames`` frames.
    Each track object must expose a ``last_seen_frame`` attribute.
    """
    stale_ids = [
        tid for tid, t in tracks.items()
        if current_frame - t.last_seen_frame > max_age_frames
    ]
    return [tracks.pop(tid) for tid in stale_ids]
