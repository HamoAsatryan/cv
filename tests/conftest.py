"""
Shared pytest fixtures and import shims for the CV-MVP test suite.

The production modules (``utils.py`` in particular) import ``cv2`` and ``numpy``
at module level. To keep the whole suite runnable in a minimal environment
without OpenCV / NumPy / Torch / YOLO installed, this conftest installs tiny
compatibility shims into ``sys.modules`` *only when the real packages are
missing*. If the real packages are present they are used unchanged.

The shims implement just enough surface for the code under test:
  * ``numpy.array`` / ``numpy.int32`` (pass-through used by point_in_polygon)
  * ``cv2.pointPolygonTest`` (a correct pure-Python equivalent so that
    point-in-polygon tests produce the same +/-/0 semantics as OpenCV)
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Make the project root (parent of tests/) importable as top-level modules.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# ──────────────────────────────────────────────────────────────
# Optional shims for environments without NumPy / OpenCV
# ──────────────────────────────────────────────────────────────
def _install_numpy_shim() -> None:
    try:
        import numpy  # noqa: F401
        return
    except ImportError:
        pass

    import types

    shim = types.ModuleType("numpy")
    # point_in_polygon only needs np.array(..., dtype=np.int32); returning a
    # plain list of points is enough for the pure-Python pointPolygonTest shim.
    shim.array = lambda obj, dtype=None: list(obj)
    shim.int32 = int
    shim.ndarray = list
    sys.modules["numpy"] = shim


def _install_cv2_shim() -> None:
    try:
        import cv2  # noqa: F401
        return
    except ImportError:
        pass

    import types

    def point_polygon_test(contour, pt, measure_dist):
        """Pure-Python replica of cv2.pointPolygonTest(measureDist=False).

        Returns +1 inside, -1 outside, 0 exactly on an edge/vertex — matching
        the sign semantics that utils.point_in_polygon relies on (``>= 0``).
        """
        x, y = float(pt[0]), float(pt[1])
        poly = [(float(p[0]), float(p[1])) for p in contour]
        n = len(poly)

        # On-edge / on-vertex check (collinear and within the segment bbox).
        for i in range(n):
            ax, ay = poly[i]
            bx, by = poly[(i + 1) % n]
            cross = (bx - ax) * (y - ay) - (by - ay) * (x - ax)
            if abs(cross) < 1e-9:
                if (min(ax, bx) - 1e-9 <= x <= max(ax, bx) + 1e-9
                        and min(ay, by) - 1e-9 <= y <= max(ay, by) + 1e-9):
                    return 0.0

        # Ray casting for the inside/outside decision.
        inside = False
        j = n - 1
        for i in range(n):
            xi, yi = poly[i]
            xj, yj = poly[j]
            if (yi > y) != (yj > y):
                x_cross = (xj - xi) * (y - yi) / (yj - yi) + xi
                if x < x_cross:
                    inside = not inside
            j = i
        return 1.0 if inside else -1.0

    shim = types.ModuleType("cv2")
    shim.pointPolygonTest = point_polygon_test
    sys.modules["cv2"] = shim


_install_numpy_shim()
_install_cv2_shim()


# ──────────────────────────────────────────────────────────────
# Shared fixtures
# ──────────────────────────────────────────────────────────────
@pytest.fixture
def project_root() -> Path:
    return PROJECT_ROOT


@pytest.fixture
def real_config_path(project_root: Path) -> Path:
    """Path to the repository's shipped config.yaml."""
    return project_root / "config.yaml"


@pytest.fixture
def valid_raw_config() -> dict:
    """A minimal-but-complete config dict mirroring config.yaml's structure."""
    return {
        "model": {
            "path": "yolov8s.pt",
            "conf_threshold": 0.35,
            "iou_threshold": 0.5,
        },
        "tracker": "tracker.yaml",
        "track_timeout_sec": 5.0,
        "entrance": {
            "video": "videos/entrance.mp4",
            "output": "output/entrance_annotated.mp4",
            "events": "output/entrance_events.json",
            "line_start": [246, 176],
            "line_end": [428, 1001],
            "entry_direction": "right",
            "cooldown_sec": 5.0,
        },
        "indoor": {
            "video": "videos/indoor.mp4",
            "output": "output/indoor_annotated.mp4",
            "results": "output/indoor_results.json",
            "cashier_min_seconds": 5,
            "cashier_zone": [[512, 424], [756, 401], [789, 659], [537, 693]],
        },
    }


@pytest.fixture
def write_yaml(tmp_path):
    """Factory: dump an object to a temp YAML file and return its path."""
    import yaml

    def _write(data, name: str = "config.yaml") -> Path:
        path = tmp_path / name
        if isinstance(data, str):
            path.write_text(data, encoding="utf-8")
        else:
            path.write_text(yaml.safe_dump(data), encoding="utf-8")
        return path

    return _write
