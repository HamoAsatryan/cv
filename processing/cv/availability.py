"""
processing/cv/availability.py
-----------------------------
Dependency detection for the optional Computer Vision runtime.

This module answers a single question — *is the real CV stack installed?* — and
does so **without importing any heavy dependency**. It relies solely on
:func:`importlib.util.find_spec`, so it is safe to import in a web-only
deployment where NumPy / OpenCV / Ultralytics / supervision are absent (the
image built from ``requirements.web.txt``).

The composition roots (:func:`~processing.api.container.build_processing_container`
and the Runtime layer) use this to decide, automatically, whether to wire the
real CV pipeline or gracefully fall back to the deterministic placeholder
pipeline. Keeping the check import-light is what makes that fallback graceful:
the decision never triggers the very import it is guarding against.
"""

from __future__ import annotations

import importlib.util

__all__ = [
    "REQUIRED_CV_PACKAGES",
    "missing_cv_dependencies",
    "cv_runtime_available",
]

#: The import names that the real CV pipeline (OpenCV source → YOLO → ByteTrack
#: → CV event builder) needs at run time. All are checked so a partial install
#: falls back cleanly rather than failing on the first frame.
REQUIRED_CV_PACKAGES: tuple[str, ...] = (
    "numpy",
    "cv2",
    "ultralytics",
    "supervision",
)


def _is_importable(module: str) -> bool:
    """Return whether ``module`` can be imported, without importing it."""
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        # A broken/partial install can raise here; treat it as unavailable.
        return False


def missing_cv_dependencies() -> tuple[str, ...]:
    """Return the subset of :data:`REQUIRED_CV_PACKAGES` that is not installed."""
    return tuple(pkg for pkg in REQUIRED_CV_PACKAGES if not _is_importable(pkg))


def cv_runtime_available() -> bool:
    """Return whether the full real CV stack is importable in this environment."""
    return not missing_cv_dependencies()
