"""
process_entrance.py
-------------------
Entrance camera: counts entries and exits by line crossing.
"""

import cv2
import json
import numpy as np
from ultralytics import YOLO
from datetime import timedelta


# ─────────────────────────────────────────────
# SETTINGS
# ─────────────────────────────────────────────
VIDEO_PATH  = "videos/entrance.mp4"
OUTPUT_PATH = "output/entrance_annotated.mp4"
EVENTS_PATH = "output/entrance_events.json"
MODEL_PATH  = "yolov8s.pt"

LINE_START = (246, 176)
LINE_END   = (428, 1001)

# "right" = left-to-right movement means ENTRY
ENTRY_DIRECTION = "right"

CONF_THRESHOLD  = 0.35
IOU_THRESHOLD   = 0.5
COOLDOWN_SEC    = 5.0   # seconds before same person can trigger another event
# ─────────────────────────────────────────────


def get_center(box):
    x1, y1, x2, y2 = box
    return int((x1 + x2) / 2), int((y1 + y2) / 2)


def side_of_line(point, line_start, line_end):
    x, y = point
    x1, y1 = line_start
    x2, y2 = line_end
    return (x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)


def format_time(seconds):
    return str(timedelta(seconds=int(seconds)))


def process_entrance(video_path=VIDEO_PATH, output_path=OUTPUT_PATH, events_path=EVENTS_PATH):
    model = YOLO(MODEL_PATH)
    cap = cv2.VideoCapture(video_path)

    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    w   = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h   = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    out = cv2.VideoWriter(output_path, fourcc, fps, (w, h))

    last_side      = {}
    first_seen     = {}
    last_event_time = {}   # track_id -> time_sec of last crossing event

    entry_count = 0
    exit_count  = 0
    events      = []
    frame_idx   = 0

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        time_sec = frame_idx / fps

        results = model.track(
            frame,
            persist=True,
            classes=[0],
            conf=CONF_THRESHOLD,
            iou=IOU_THRESHOLD,
            verbose=False
        )

        if results[0].boxes.id is not None:
            boxes = results[0].boxes.xyxy.cpu().numpy()
            ids   = results[0].boxes.id.cpu().numpy().astype(int)

            for box, tid in zip(boxes, ids):
                cx, cy = get_center(box)

                if tid not in first_seen:
                    first_seen[tid] = time_sec

                current_side = side_of_line((cx, cy), LINE_START, LINE_END)

                if tid in last_side:
                    prev_side = last_side[tid]
                    if prev_side != 0 and current_side != 0 and prev_side * current_side < 0:

                        # Cooldown check — ignore if triggered too recently
                        last_t = last_event_time.get(tid, -999)
                        if time_sec - last_t >= COOLDOWN_SEC:

                            if ENTRY_DIRECTION == "right":
                                crossed_in = current_side > 0
                            elif ENTRY_DIRECTION == "left":
                                crossed_in = current_side < 0
                            elif ENTRY_DIRECTION == "down":
                                crossed_in = current_side < 0
                            else:
                                crossed_in = current_side > 0

                            if crossed_in:
                                entry_count += 1
                                event_type = "entry"
                            else:
                                exit_count += 1
                                event_type = "exit"

                            last_event_time[tid] = time_sec

                            events.append({
                                "track_id": int(tid),
                                "event":    event_type,
                                "frame":    frame_idx,
                                "time_sec": round(time_sec, 2)
                            })
                            print(f"[{format_time(time_sec)}] ID {tid}: {event_type.upper()}")

                last_side[tid] = current_side

                x1, y1, x2, y2 = map(int, box)
                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 200, 0), 2)
                cv2.putText(frame, f"ID {tid}", (x1, y1 - 8),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 200, 0), 2)

        # Crossing line
        cv2.line(frame, LINE_START, LINE_END, (0, 100, 255), 3)
        cv2.putText(frame, "ENTRY / EXIT", (LINE_START[0] + 10, LINE_START[1] + 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 100, 255), 2)

        # Counters panel
        cv2.rectangle(frame, (10, 10), (230, 75), (20, 20, 20), -1)
        cv2.putText(frame, f"Entered: {entry_count}", (15, 35),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 100), 2)
        cv2.putText(frame, f"Exited:  {exit_count}",  (15, 62),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 100, 255), 2)

        # Timecode
        cv2.putText(frame, format_time(time_sec), (w - 115, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.65, (200, 200, 200), 2)

        out.write(frame)
        frame_idx += 1

    cap.release()
    out.release()

    with open(events_path, "w", encoding="utf-8") as f:
        json.dump(events, f, ensure_ascii=False, indent=2)

    print(f"\nDone! Entered: {entry_count}, Exited: {exit_count}")
    print(f"Video:  {output_path}")
    print(f"Events: {events_path}")

    return events


if __name__ == "__main__":
    process_entrance()
