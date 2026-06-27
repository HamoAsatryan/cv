"""Tests for the standalone helpers format_time() and resolve_model_path()."""

from __future__ import annotations

import logging

import pytest

from utils import format_time, resolve_model_path


# ──────────────────────────────────────────────────────────────
# format_time
# ──────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "seconds, expected",
    [
        (0, "0:00:00"),          # zero
        (5, "0:00:05"),          # seconds only
        (65, "0:01:05"),         # minutes
        (3661, "1:01:01"),       # hours
        (90.9, "0:01:30"),       # float is truncated to int (90s)
        (59.9, "0:00:59"),       # boundary just below a minute
        (86399, "23:59:59"),     # just below a full day
        (86400, "1 day, 0:00:00"),  # full day rolls over
    ],
)
def test_format_time(seconds, expected):
    assert format_time(seconds) == expected


# ──────────────────────────────────────────────────────────────
# resolve_model_path
# ──────────────────────────────────────────────────────────────
def test_resolve_existing_file_returns_path(tmp_path):
    model_file = tmp_path / "custom_model.pt"
    model_file.write_bytes(b"not a real model")
    assert resolve_model_path(str(model_file)) == str(model_file)


@pytest.mark.parametrize(
    "name",
    ["yolov8s.pt", "yolov8n.pt", "yolov5x.pt", "yolov8.pt", "YOLOV8S.PT"],
)
def test_resolve_auto_download_names_pass_through(name, tmp_path, monkeypatch):
    """Known ultralytics model names are allowed even when not on disk."""
    # Run in an empty dir so no real local weights shadow the auto-download path.
    monkeypatch.chdir(tmp_path)
    assert resolve_model_path(name) == name


def test_resolve_auto_download_logs_warning(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # ensure the model name resolves to "not on disk"
    records = []

    class _Capture(logging.Handler):
        def emit(self, record):
            records.append(record)

    logger = logging.getLogger("test_resolve_model_path")
    logger.addHandler(_Capture())
    logger.setLevel(logging.WARNING)

    resolve_model_path("yolov8s.pt", logger)
    assert any(r.levelno == logging.WARNING for r in records)


@pytest.mark.parametrize(
    "bad_name",
    ["missing.pt", "model.bin", "weights/not_a_yolo.pt", "yolo.pt"],
)
def test_resolve_unknown_missing_raises(tmp_path, bad_name):
    # Use a path under tmp_path so the file genuinely does not exist.
    target = tmp_path / bad_name
    with pytest.raises(FileNotFoundError):
        resolve_model_path(str(target))
