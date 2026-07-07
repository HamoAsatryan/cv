r"""
run_video_api.py
----------------
Launcher for the Video Analysis API with a *configured* CV pipeline.

The stock ``video_analysis.api.app`` builds the CV pipeline with an all-defaults
:class:`~processing.cv.config.CVPipelineConfig`, whose event builder has **no
counting line and no cashier zone**. With neither configured, the pipeline still
runs YOLO + ByteTrack over every frame but emits zero entry/exit/purchase events,
so every report and the dashboard stay at zero.

This launcher injects a pipeline configuration calibrated for the bundled
``videos/indoor.mp4`` (848x464, ~12 fps): a counting line across the shop-floor
aisle and a cashier zone in front of the till, so a run produces real visitor /
purchase numbers.

Adjust the coordinates below to match your own footage (use ``preview.py`` to
pick points), or the numbers will not be meaningful for a different camera.

Run (from the project root):

    $env:RIP_IDENTITY_JWT_SECRET="..."   # same secret the Identity API uses
    .\.venv\Scripts\python.exe run_video_api.py
"""

from __future__ import annotations

import uvicorn

from processing.cv.config import (
    CashierZoneConfig,
    CVPipelineConfig,
    DetectorConfig,
    EventBuilderConfig,
    LineCrossingConfig,
    TrackerConfig,
)
from runtime.config import RuntimeConfig
from video_analysis.api.config import VideoAnalysisApiSettings
from video_analysis.api.container import build_video_analysis_container
from video_analysis.api.factory import create_video_analysis_app

# Source frame rate of the footage (indoor.mp4 is ~12 fps). Drives dwell timing.
FPS = 12

# A counting line across the central tiled aisle. A track whose centre crosses it
# (in the "down" direction, i.e. walking toward the camera) counts as an entry.
COUNTING_LINE = LineCrossingConfig(
    start=(420, 245),
    end=(825, 265),
    entry_direction="down",
    cooldown_seconds=2.0,
)

# The area in front of the till (left of frame). A track that dwells here for
# ``min_seconds`` consecutively counts as a purchase.
CASHIER_ZONE = CashierZoneConfig(
    polygon=((150, 270), (390, 265), (410, 460), (140, 460)),
    min_seconds=2.0,
)

CV_CONFIG = CVPipelineConfig(
    detector=DetectorConfig(model_path="yolov8s.pt", confidence=0.3),
    tracker=TrackerConfig(frame_rate=FPS),
    events=EventBuilderConfig(
        fps=FPS,
        line=COUNTING_LINE,
        cashier_zone=CASHIER_ZONE,
    ),
)


def main() -> None:
    settings = VideoAnalysisApiSettings.from_env()
    container = build_video_analysis_container(
        video_config=settings.to_video_config(),
        runtime_config=RuntimeConfig(),
        use_cv=True,
        cv_config=CV_CONFIG,
    )
    app = create_video_analysis_app(settings=settings, container=container)
    uvicorn.run(app, host="127.0.0.1", port=8005)


if __name__ == "__main__":
    main()
