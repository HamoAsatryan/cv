"""
config.py
---------
Loads config.yaml into typed dataclasses so the rest of the code never
deals with raw dicts or hard-coded constants.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import List, Tuple

import yaml

DEFAULT_CONFIG_PATH = "config.yaml"

Point = Tuple[int, int]


@dataclass
class ModelConfig:
    path: str
    conf_threshold: float
    iou_threshold: float


@dataclass
class EntranceConfig:
    video: str
    output: str
    events: str
    line_start: Point
    line_end: Point
    entry_direction: str
    cooldown_sec: float


@dataclass
class IndoorConfig:
    video: str
    output: str
    results: str
    cashier_min_seconds: float
    cashier_zone: List[Point]


@dataclass
class Config:
    model: ModelConfig
    tracker: str
    track_timeout_sec: float
    entrance: EntranceConfig
    indoor: IndoorConfig


def _as_point(seq) -> Point:
    return (int(seq[0]), int(seq[1]))


def load_config(path: str = DEFAULT_CONFIG_PATH) -> Config:
    """Read and validate config.yaml, returning a typed Config object."""
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Config file not found: {path}")

    with open(path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    model = ModelConfig(
        path=str(raw["model"]["path"]),
        conf_threshold=float(raw["model"]["conf_threshold"]),
        iou_threshold=float(raw["model"]["iou_threshold"]),
    )

    entrance = EntranceConfig(
        video=str(raw["entrance"]["video"]),
        output=str(raw["entrance"]["output"]),
        events=str(raw["entrance"]["events"]),
        line_start=_as_point(raw["entrance"]["line_start"]),
        line_end=_as_point(raw["entrance"]["line_end"]),
        entry_direction=str(raw["entrance"]["entry_direction"]).lower(),
        cooldown_sec=float(raw["entrance"]["cooldown_sec"]),
    )

    indoor = IndoorConfig(
        video=str(raw["indoor"]["video"]),
        output=str(raw["indoor"]["output"]),
        results=str(raw["indoor"]["results"]),
        cashier_min_seconds=float(raw["indoor"]["cashier_min_seconds"]),
        cashier_zone=[_as_point(p) for p in raw["indoor"]["cashier_zone"]],
    )

    return Config(
        model=model,
        tracker=str(raw["tracker"]),
        track_timeout_sec=float(raw["track_timeout_sec"]),
        entrance=entrance,
        indoor=indoor,
    )
