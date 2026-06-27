"""
preview.py
----------
Helper for calibrating coordinates (entrance line / cashier zone).

Click on the frame to print point coordinates to the console, then copy them
into config.yaml (entrance.line_start/line_end or indoor.cashier_zone).

Examples:
  python preview.py --stage entrance
  python preview.py --stage indoor
  python preview.py --video videos/entrance.mp4

Controls:
  Click  — print coordinates
  Space  — skip forward (+10 sec)
  Q      — quit
"""

from __future__ import annotations

import argparse

import cv2

from config import load_config
from utils import get_logger, open_video

points: list[tuple[int, int]] = []
logger = get_logger("preview")


def mouse_callback(event, x, y, flags, param) -> None:
    if event == cv2.EVENT_LBUTTONDOWN:
        points.append((x, y))
        logger.info("Point: (%d, %d)", x, y)


def resolve_video(args) -> str:
    if args.video:
        return args.video
    cfg = load_config(args.config)
    return cfg.indoor.video if args.stage == "indoor" else cfg.entrance.video


def main() -> None:
    parser = argparse.ArgumentParser(description="Calibrate line/zone coordinates.")
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml")
    parser.add_argument("--stage", choices=["entrance", "indoor"], default="entrance",
                        help="Which video to preview (uses config paths)")
    parser.add_argument("--video", default=None, help="Explicit video path (overrides --stage)")
    args = parser.parse_args()

    path = resolve_video(args)
    video = open_video(path)
    cap = video.cap
    skip = int(video.fps * 10)

    cv2.namedWindow("Preview", cv2.WINDOW_NORMAL)
    cv2.setMouseCallback("Preview", mouse_callback)

    logger.info("Video: %s", path)
    logger.info("Click to capture coordinates. Space = +10s, Q = quit.")

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                logger.info("End of video.")
                break

            for i, p in enumerate(points):
                cv2.circle(frame, p, 5, (0, 100, 255), -1)
                cv2.putText(frame, str(i), (p[0] + 6, p[1] - 6),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 100, 255), 1)
            for i in range(len(points) - 1):
                cv2.line(frame, points[i], points[i + 1], (0, 100, 255), 1)

            cv2.imshow("Preview", frame)

            key = cv2.waitKey(0) & 0xFF
            if key == ord("q"):
                break
            if key == ord(" "):
                current = cap.get(cv2.CAP_PROP_POS_FRAMES)
                cap.set(cv2.CAP_PROP_POS_FRAMES, current + skip)
    finally:
        cap.release()
        cv2.destroyAllWindows()

    if points:
        logger.info("Collected points: %s", points)


if __name__ == "__main__":
    main()
