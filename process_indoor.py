"""
process_indoor.py
-----------------
Indoor camera: tracks people, measures dwell time, detects cashier visits.
A person is counted as "bought" only if they spend >= CASHIER_MIN_SECONDS in the cashier zone.
"""

import cv2
import json
import numpy as np
from ultralytics import YOLO
from datetime import timedelta


# ─────────────────────────────────────────────
# SETTINGS
# ─────────────────────────────────────────────
VIDEO_PATH   = "videos/indoor.mp4"
OUTPUT_PATH  = "output/indoor_annotated.mp4"
RESULTS_PATH = "output/indoor_results.json"
MODEL_PATH   = "yolov8s.pt"

CONF_THRESHOLD      = 0.35
IOU_THRESHOLD       = 0.5
CASHIER_MIN_SECONDS = 5

CASHIER_ZONE = [
    (512, 424),
    (756, 401),
    (789, 659),
    (537, 693),
]
# ─────────────────────────────────────────────


def format_time(seconds):
    return str(timedelta(seconds=int(seconds)))


def point_in_polygon(point, polygon):
    px, py = point
    poly = np.array(polygon, dtype=np.int32)
    result = cv2.pointPolygonTest(poly, (float(px), float(py)), False)
    return result >= 0


def draw_zone(frame, polygon, color=(255, 165, 0), alpha=0.25):
    overlay = frame.copy()
    pts = np.array(polygon, dtype=np.int32)
    cv2.fillPoly(overlay, [pts], color)
    cv2.addWeighted(overlay, alpha, frame, 1 - alpha, 0, frame)
    cv2.polylines(frame, [pts], True, color, 2)
    cx = sum(p[0] for p in polygon) // len(polygon)
    cy = sum(p[1] for p in polygon) // len(polygon)
    cv2.putText(frame, "CASHIER", (cx - 35, cy),
                cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 165, 0), 2)


def process_indoor(video_path=VIDEO_PATH, output_path=OUTPUT_PATH, results_path=RESULTS_PATH):
    model = YOLO(MODEL_PATH)
    cap = cv2.VideoCapture(video_path)

    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    w   = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h   = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    out = cv2.VideoWriter(output_path, fourcc, fps, (w, h))

    track_data = {}
    frame_idx  = 0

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
            tracker="tracker.yaml",
            verbose=False
        )

        current_ids = []

        if results[0].boxes.id is not None:
            boxes = results[0].boxes.xyxy.cpu().numpy()
            ids   = results[0].boxes.id.cpu().numpy().astype(int)

            for box, tid in zip(boxes, ids):
                tid = int(tid)
                current_ids.append(tid)
                x1, y1, x2, y2 = map(int, box)
                cx = (x1 + x2) // 2
                foot = (cx, y2)

                if tid not in track_data:
                    track_data[tid] = {
                        "first_frame":     frame_idx,
                        "last_frame":      frame_idx,
                        "cashier_frames":  0,
                        "visited_cashier": False,
                    }

                track_data[tid]["last_frame"] = frame_idx

                if point_in_polygon(foot, CASHIER_ZONE):
                    track_data[tid]["cashier_frames"] += 1
                    seconds_in_zone = track_data[tid]["cashier_frames"] / fps
                    if seconds_in_zone >= CASHIER_MIN_SECONDS:
                        track_data[tid]["visited_cashier"] = True

                bought          = track_data[tid]["visited_cashier"]
                seconds_in_zone = track_data[tid]["cashier_frames"] / fps
                color           = (0, 200, 0) if bought else (200, 200, 200)

                cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)

                duration = (frame_idx - track_data[tid]["first_frame"]) / fps
                cv2.putText(frame, f"ID {tid}  {format_time(duration)}",
                            (x1, y1 - 22),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

                if seconds_in_zone > 0:
                    status      = "BOUGHT" if bought else f"at cashier: {seconds_in_zone:.0f}s"
                    label_color = (0, 255, 100) if bought else (255, 165, 0)
                    cv2.putText(frame, status, (x1, y1 - 6),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.45, label_color, 2)

        draw_zone(frame, CASHIER_ZONE)

        # Stats panel — only In store and Bought
        people_now = len(current_ids)
        buyers     = sum(1 for d in track_data.values() if d["visited_cashier"])

        cv2.rectangle(frame, (0, 0), (220, 65), (20, 20, 20), -1)
        cv2.putText(frame, f"In store: {people_now}", (10, 25),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        cv2.putText(frame, f"Bought:   {buyers}",     (10, 52),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 220, 100), 2)

        cv2.putText(frame, format_time(time_sec), (w - 115, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.65, (200, 200, 200), 2)

        out.write(frame)
        frame_idx += 1

    cap.release()
    out.release()

    summary = []
    for tid, d in track_data.items():
        duration_sec = (d["last_frame"] - d["first_frame"]) / fps
        cashier_sec  = d["cashier_frames"] / fps
        summary.append({
            "track_id":     tid,
            "duration_sec": round(duration_sec, 1),
            "duration_fmt": format_time(duration_sec),
            "cashier_sec":  round(cashier_sec, 1),
            "bought":       d["visited_cashier"]
        })

    with open(results_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    buyers = sum(1 for s in summary if s["bought"])
    print(f"\nDone!")
    print(f"  Total tracks:      {len(summary)}")
    print(f"  Bought:            {buyers} / {len(summary)}")
    print(f"  Cashier threshold: {CASHIER_MIN_SECONDS}s")
    print(f"  Video:  {output_path}")
    print(f"  Data:   {results_path}")

    return summary


if __name__ == "__main__":
    process_indoor()
