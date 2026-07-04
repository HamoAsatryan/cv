"""
process_entrance.py
-------------------
Entrance camera: counts entries and exits by line crossing.
"""

from __future__ import annotations

import argparse
import json
import logging
from typing import Dict, List

import cv2
from ultralytics import YOLO

from config import Config, load_config
from event_bus import EventBus
from event_types import EntryEvent, ExitEvent
from utils import (
    EntranceTrack,
    create_writer,
    format_time,
    get_center,
    get_logger,
    open_video,
    pop_stale_tracks,
    resolve_model_path,
    side_of_line,
)


def _crossed_in(entry_direction: str, current_side: float) -> bool:
    """Translate the signed line side into 'this crossing is an entry'."""
    if entry_direction == "right":
        return current_side > 0
    if entry_direction in ("left", "down"):
        return current_side < 0
    return current_side > 0


def process_entrance(
    cfg: Config,
    logger: logging.Logger | None = None,
    event_bus: EventBus | None = None,
) -> List[dict]:
    logger = logger or get_logger()
    ec = cfg.entrance

    model = YOLO(resolve_model_path(cfg.model.path, logger))
    video = open_video(ec.video)
    fps, w, h = video.fps, video.width, video.height
    cap = video.cap
    out = create_writer(ec.output, fps, w, h)

    max_age_frames = cfg.track_timeout_sec * fps

    tracks: Dict[int, EntranceTrack] = {}
    entry_count = 0
    exit_count = 0
    events: List[dict] = []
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

            if results[0].boxes.id is not None:
                boxes = results[0].boxes.xyxy.cpu().numpy()
                ids = results[0].boxes.id.cpu().numpy().astype(int)

                for box, tid in zip(boxes, ids):
                    tid = int(tid)
                    cx, cy = get_center(box)
                    current_side = side_of_line((cx, cy), ec.line_start, ec.line_end)

                    track = tracks.get(tid)
                    if track is None:
                        track = EntranceTrack(track_id=tid)
                        tracks[tid] = track
                    track.last_seen_frame = frame_idx

                    if track.last_side is not None:
                        prev_side = track.last_side
                        crossed = (
                            prev_side != 0
                            and current_side != 0
                            and prev_side * current_side < 0
                        )
                        if crossed and time_sec - track.last_event_time >= ec.cooldown_sec:
                            if _crossed_in(ec.entry_direction, current_side):
                                entry_count += 1
                                event_type = "entry"
                                event = EntryEvent(
                                    source="entrance_camera",
                                    payload={
                                        "track_id": tid,
                                        "frame": frame_idx,
                                        "time_sec": round(time_sec, 2),
                                    },
                                )
                            else:
                                exit_count += 1
                                event_type = "exit"
                                event = ExitEvent(
                                    source="entrance_camera",
                                    payload={
                                        "track_id": tid,
                                        "frame": frame_idx,
                                        "time_sec": round(time_sec, 2),
                                    },
                                )

                            track.last_event_time = time_sec
                            events.append({
                                "track_id": tid,
                                "event": event_type,
                                "frame": frame_idx,
                                "time_sec": round(time_sec, 2),
                            })
                            logger.info("[%s] ID %d: %s", format_time(time_sec), tid, event_type.upper())

                            if event_bus:
                                event_bus.publish(event)

                    track.last_side = current_side

                    x1, y1, x2, y2 = map(int, box)
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 200, 0), 2)
                    cv2.putText(frame, f"ID {tid}", (x1, y1 - 8),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 200, 0), 2)

            # Drop tracks that left the scene long ago (bounds memory).
            pop_stale_tracks(tracks, frame_idx, max_age_frames)

            # Crossing line
            cv2.line(frame, ec.line_start, ec.line_end, (0, 100, 255), 3)
            cv2.putText(frame, "ENTRY / EXIT", (ec.line_start[0] + 10, ec.line_start[1] + 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 100, 255), 2)

            # Counters panel
            cv2.rectangle(frame, (10, 10), (230, 75), (20, 20, 20), -1)
            cv2.putText(frame, f"Entered: {entry_count}", (15, 35),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 100), 2)
            cv2.putText(frame, f"Exited:  {exit_count}", (15, 62),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 100, 255), 2)

            # Timecode
            cv2.putText(frame, format_time(time_sec), (w - 115, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.65, (200, 200, 200), 2)

            out.write(frame)
            frame_idx += 1
    finally:
        cap.release()
        out.release()

    with open(ec.events, "w", encoding="utf-8") as f:
        json.dump(events, f, ensure_ascii=False, indent=2)

    logger.info("Done! Entered: %d, Exited: %d", entry_count, exit_count)
    logger.info("Video:  %s", ec.output)
    logger.info("Events: %s", ec.events)

    return events


def main() -> None:
    parser = argparse.ArgumentParser(description="Entrance camera: count entries/exits.")
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml")
    parser.add_argument("--log-level", default="INFO", help="Logging level (INFO, DEBUG, ...)")
    args = parser.parse_args()

    logger = get_logger(level=getattr(logging, args.log_level.upper(), logging.INFO))
    process_entrance(load_config(args.config), logger)


if __name__ == "__main__":
    main()
