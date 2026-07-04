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
from event_bus import EventBus
from event_types import PurchaseEvent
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


def process_indoor(cfg: Config, logger: logging.Logger | None = None, event_bus: EventBus | None = None) -> List[dict]:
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

                    if point_in_polygon(foot, ic.cashier_zone):
                        track.cashier_frames += 1
                        track.max_cashier_frames = max(
                            track.max_cashier_frames, track.cashier_frames
                        )
                        if track.cashier_frames >= cashier_min_frames and not track.visited_cashier:
                            track.visited_cashier = True
                            total_buyers += 1
                            if event_bus is not None:
                                event_bus.publish(PurchaseEvent(
                                    source="indoor_camera",
                                    payload={
                                        "track_id": tid,
                                        "frame": frame_idx,
                                        "time_sec": round(time_sec, 2),
                                        "cashier_seconds": track.cashier_frames / fps,
                                    },
                                    metadata={
                                        "camera": "indoor",
                                        "video": ic.video,
                                    },
                                ))
                    else:
                        # Left the zone -> the consecutive run ends.
                        track.cashier_frames = 0

                    bought = track.visited_cashier
                    seconds_in_zone = track.cashier_frames / fps
                    color = (0, 200, 0) if bought else (200, 200, 200)

                    cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)

                    duration = (frame_idx - track.first_frame) / fps
                    cv2.putText(frame, f"ID {tid}  {format_time(duration)}",
                                (x1, y1 - 22),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

                    if seconds_in_zone > 0 or bought:
                        status = "BOUGHT" if bought else f"at cashier: {seconds_in_zone:.0f}s"
                        label_color = (0, 255, 100) if bought else (255, 165, 0)
                        cv2.putText(frame, status, (x1, y1 - 6),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, label_color, 2)

            # Finalize and drop tracks that left the scene long ago.
            for stale in pop_stale_tracks(tracks, frame_idx, max_age_frames):
                finished.append(stale.to_summary(fps))

            draw_zone(frame, ic.cashier_zone)

            cv2.rectangle(frame, (0, 0), (220, 65), (20, 20, 20), -1)
            cv2.putText(frame, f"In store: {people_now}", (10, 25),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
            cv2.putText(frame, f"Bought:   {total_buyers}", (10, 52),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 220, 100), 2)

            cv2.putText(frame, format_time(time_sec), (w - 115, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.65, (200, 200, 200), 2)

            out.write(frame)
            frame_idx += 1
    finally:
        cap.release()
        out.release()

    # Combine finalized + still-active tracks into the summary.
    summary = finished + [t.to_summary(fps) for t in tracks.values()]
    summary.sort(key=lambda s: s["track_id"])

    with open(ic.results, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    buyers = sum(1 for s in summary if s["bought"])
    logger.info("Done!")
    logger.info("  Total tracks:      %d", len(summary))
    logger.info("  Bought:            %d / %d", buyers, len(summary))
    logger.info("  Cashier threshold: %ss", ic.cashier_min_seconds)
    logger.info("  Video:  %s", ic.output)
    logger.info("  Data:   %s", ic.results)

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Indoor camera: dwell time + cashier visits.")
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml")
    parser.add_argument("--log-level", default="INFO", help="Logging level (INFO, DEBUG, ...)")
    args = parser.parse_args()

    logger = get_logger(level=getattr(logging, args.log_level.upper(), logging.INFO))
    process_indoor(load_config(args.config), logger)


if __name__ == "__main__":
    main()
