"""
processing/cv/detectors.py
--------------------------
The real :class:`~processing.ports.Detector` back-end and the registry that lets
future detectors be injected without touching the pipeline.

:class:`YoloDetector` wraps Ultralytics ``YOLO`` and supports **YOLOv8** and
**YOLO11** (and any future family Ultralytics loads from a weights file) through
the same entry point — the architecture is inferred from ``model_path``. It runs
*detection only*; track-id association is the separate
:class:`~processing.cv.trackers.ByteTrackTracker` stage, keeping the pipeline
stages independently replaceable.

The result-parsing is written against a tiny structural contract
(``results[0].boxes`` exposing ``xyxy``/``conf``/``cls`` as arrays or tensors),
so the parsing logic can be unit-tested with plain NumPy fakes — no Torch or
Ultralytics needed. Ultralytics is imported lazily and only when a real model is
actually loaded.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

import numpy as np

from processing.cv.config import DetectorConfig, Device
from processing.cv.errors import DependencyMissingError, DetectorError
from processing.ports import BoundingBox, Detection, DetectionResult, Detector, Frame

__all__ = [
    "YoloDetector",
    "DetectorFactory",
    "register_detector",
    "build_detector",
    "available_detectors",
]


class YoloDetector(Detector):
    """
    Ultralytics YOLO detector adapter (YOLOv8 / YOLO11).

    Args:
        config: The :class:`DetectorConfig` (weights, device, thresholds, …).
        model: A pre-built model object (Ultralytics ``YOLO`` or any object
            exposing a compatible ``predict``/``names``). When ``None`` the
            model is lazily loaded from ``config.model_path`` on first use.
    """

    def __init__(self, config: DetectorConfig, *, model: Any | None = None) -> None:
        self._config = config
        self._model = model

    @property
    def name(self) -> str:
        return f"YoloDetector[{self._config.variant.value}]"

    def process(self, item: Frame) -> DetectionResult:
        if item.data is None:
            return DetectionResult(frame=item, detections=())
        model = self._ensure_model()
        try:
            results = model.predict(
                item.data,
                conf=self._config.confidence,
                iou=self._config.iou,
                classes=list(self._config.classes),
                imgsz=self._config.image_size,
                device=_resolve_device(self._config.device),
                half=self._config.half,
                max_det=self._config.max_detections,
                verbose=False,
            )
        except Exception as exc:  # noqa: BLE001 - surfaced as a typed CV error
            raise DetectorError(f"YOLO inference failed: {exc}") from exc
        names = getattr(model, "names", None)
        detections = _parse_results(results, names)
        return DetectionResult(frame=item, detections=detections)

    def _ensure_model(self) -> Any:
        """Return the model, lazily loading Ultralytics YOLO if needed."""
        if self._model is None:
            yolo_cls = _import_yolo()
            try:
                self._model = yolo_cls(self._config.model_path)
            except Exception as exc:  # noqa: BLE001 - surfaced as a typed error
                raise DetectorError(
                    f"failed to load YOLO weights {self._config.model_path!r}: {exc}"
                ) from exc
        return self._model


def _resolve_device(device: Device) -> str | None:
    """Map a :class:`Device` onto an Ultralytics device argument."""
    if device is Device.AUTO:
        return None
    return str(device.value)


def _parse_results(
    results: Any, names: Mapping[int, str] | None
) -> tuple[Detection, ...]:
    """Extract :class:`Detection` objects from a YOLO results sequence."""
    if results is None or len(results) == 0:
        return ()
    boxes = getattr(results[0], "boxes", None)
    if boxes is None:
        return ()
    xyxy = _to_numpy(getattr(boxes, "xyxy", None))
    conf = _to_numpy(getattr(boxes, "conf", None))
    cls = _to_numpy(getattr(boxes, "cls", None))
    if xyxy is None or xyxy.size == 0:
        return ()

    detections: list[Detection] = []
    for i in range(xyxy.shape[0]):
        x1, y1, x2, y2 = (float(v) for v in xyxy[i][:4])
        confidence = float(conf[i]) if conf is not None else 1.0
        class_id = int(cls[i]) if cls is not None else 0
        label = names[class_id] if names is not None and class_id in names else str(class_id)
        detections.append(
            Detection(
                label=label,
                confidence=confidence,
                box=BoundingBox(x=x1, y=y1, width=x2 - x1, height=y2 - y1),
            )
        )
    return tuple(detections)


def _to_numpy(value: Any) -> Any:
    """Coerce a Torch tensor or array-like into a NumPy array (or ``None``)."""
    if value is None:
        return None
    cpu = getattr(value, "cpu", None)
    if callable(cpu):
        value = cpu()
    to_numpy = getattr(value, "numpy", None)
    if callable(to_numpy):
        value = to_numpy()
    return np.asarray(value)


def _import_yolo() -> Any:
    """Import Ultralytics ``YOLO`` lazily, raising a typed error when absent."""
    try:
        from ultralytics import YOLO  # noqa: PLC0415 - lazy import of heavy dep
    except ImportError as exc:  # pragma: no cover - exercised only without deps
        raise DependencyMissingError(
            "ultralytics", purpose="YOLO object detection"
        ) from exc
    return YOLO


# ── Detector registry (future detector injection) ───────────────────────────
#: Builds a :class:`~processing.ports.Detector` from a :class:`DetectorConfig`.
DetectorFactory = Callable[[DetectorConfig], Detector]

_REGISTRY: dict[str, DetectorFactory] = {}


def register_detector(name: str, factory: DetectorFactory) -> None:
    """
    Register a detector back-end under ``name``.

    This is the extension seam the milestone calls for: a future TensorRT,
    OpenVINO, or ONNX Runtime detector registers here and is selectable by name,
    with no change to the pipeline or engine.
    """
    key = name.strip().lower()
    if not key:
        raise ValueError("detector name must not be empty")
    _REGISTRY[key] = factory


def build_detector(name: str, config: DetectorConfig) -> Detector:
    """Build a registered detector by ``name`` for ``config``."""
    key = name.strip().lower()
    factory = _REGISTRY.get(key)
    if factory is None:
        known = ", ".join(sorted(_REGISTRY)) or "<none>"
        raise DetectorError(
            f"unknown detector {name!r}; registered detectors: {known}"
        )
    return factory(config)


def available_detectors() -> Sequence[str]:
    """Return the names of every registered detector back-end."""
    return tuple(sorted(_REGISTRY))


register_detector("yolo", lambda config: YoloDetector(config))
register_detector("yolov8", lambda config: YoloDetector(config))
register_detector("yolo11", lambda config: YoloDetector(config))
