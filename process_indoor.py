"""
process_indoor.py
-----------------
Indoor camera: tracks people, measures dwell time, detects cashier visits.
A person is counted as "bought" only if they spend >= cashier_min_seconds of
CONSECUTIVE time inside the cashier zone.
"""

from __future__ import annotations

import argparse
import json
import logging
from typing import Dict, List

import cv2
import numpy as np
from ultralytics import YOLO

from config import Config, load_config
from utils import (
    PersonTrack,
    create_writer,
    format_time,
    get_logger,
    open_video,
    point_in_polygon,
    pop_stale_tracks,
    resolve_model_path,
)
from event import Event, EventType
from event_types import PurchaseEvent
from event_bus import EventBus


def draw_zone(frame, polygon, color=(255, 165, 0), alpha=0.25) -> None:
    overlay = frame.copy()
    pts = np.array(polygon, dtype=np.int32)
    cv2.fillPoly(overlay, [pts], color)
    cv2.addWeighted(overlay, alpha, frame, 1 - alpha, 0, frame)
    cv2.polylines(frame, [pts], True, color, 2)
    cx = sum(p[0] for p in polygon) // len(polygon)
    cy = sum(p[1] for p in polygon) // len(polygon)
    cv2.putText(frame, "CASHIER", (cx - 35, cy),
                cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 165, 0), 2)


def process_indoor(
    cfg: Config,
    logger: logging.Logger | None = None,
    event_bus: EventBus | None = None,
) -> List[dict]:
    logger = logger or get_logger()
    ic = cfg.indoor

    model = YOLO(resolve_model_path(cfg.model.path, logger))
    video = open_video(ic.video)
    fps, w, h = video.fps, video.width, video.height
    cap = video.cap
    out = create_writer(ic.output, fps, w, h)

    max_age_frames = cfg.track_timeout_sec * fps
    cashier_min_frames = ic.cashier_min_seconds * fps

    tracks: Dict[int, PersonTrack] = {}
    finished: List[dict] = []
    total_buyers = 0  # cumulative; survives track cleanup
    frame_idx = 0

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            time_sec = frame_idx / fps

            results = model.track(
                frame,
                persist=True,
                classes=[0],
                conf=cfg.model.conf_threshold,
                iou=cfg.model.iou_threshold,
                tracker=cfg.tracker,
                verbose=False,
            )

            people_now = 0

            if results[0].boxes.id is not None:
                boxes = results[0].boxes.xyxy.cpu().numpy()
                ids = results[0].boxes.id.cpu().numpy().astype(int)
                people_now = len(ids)

                for box, tid in zip(boxes, ids):
                    tid = int(tid)
                    x1, y1, x2, y2 = map(int, box)
                    cx = (x1 + x2) // 2
                    foot = (cx, y2)

                    track = tracks.get(tid)
                    if track is None:
                        track = PersonTrack(
                            track_id=tid,
                            first_frame=frame_idx,
                            last_frame=frame_idx,
                            last_seen_frame=frame_idx,
                        )
                        tracks[tid] = track

                    track.last_frame = frame_idx
                    track.last_seen_frame = frame_idx
