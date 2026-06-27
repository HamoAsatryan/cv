# Retail CV-MVP

Computer-vision MVP for store analytics from two cameras:

- **Entrance camera** — counts entries/exits by line crossing.
- **Indoor camera** — tracks people, measures dwell time, and detects purchases
  (a person is "bought" after standing **consecutively** in the cashier zone for
  `cashier_min_seconds`).

Detection uses YOLOv8 (ultralytics) with ByteTrack tracking.

## Project structure

| File | Purpose |
|------|---------|
| `run_mvp.py` | Entry point — runs both pipelines and prints a report |
| `process_entrance.py` | Entrance line-crossing counter |
| `process_indoor.py` | Indoor dwell-time + cashier-visit detection |
| `preview.py` | Click on frames to calibrate line/zone coordinates |
| `config.py` / `config.yaml` | Typed configuration (all tunables live here) |
| `utils.py` | Shared video I/O, geometry, logging, track dataclasses |
| `tracker.yaml` | ByteTrack configuration |

## Requirements

- Python 3.10–3.11 (recommended for `torch==2.3.0` compatibility)
- See `requirements.txt`

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
```

The YOLO weights (`yolov8s.pt`) are downloaded automatically on first run if not
present locally.

## Input videos

Place the source videos where `config.yaml` points (default):

```
videos/entrance.mp4
videos/indoor.mp4
```

## Usage

Run the full pipeline:

```bash
python run_mvp.py
```

Run a single stage:

```bash
python run_mvp.py --stage entrance
python run_mvp.py --stage indoor
```

Other options:

```bash
python run_mvp.py --config config.yaml --log-level DEBUG
```

### Calibrating coordinates

Use `preview.py` to pick the entrance line points and the cashier polygon, then
copy them into `config.yaml`:

```bash
python preview.py --stage entrance
python preview.py --stage indoor
```

## Output

```
output/entrance_annotated.mp4   # annotated video
output/entrance_events.json     # entry/exit events
output/indoor_annotated.mp4     # annotated video
output/indoor_results.json      # per-track dwell time + bought flag
```

## Configuration

All tunables (model, thresholds, line/zone coordinates, cooldowns, track timeout)
live in `config.yaml`. Edit that file rather than the source code.
