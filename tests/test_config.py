"""Tests for config loading and validation (config.py)."""

from __future__ import annotations

import copy

import pytest
import yaml

from config import (
    Config,
    EntranceConfig,
    IndoorConfig,
    ModelConfig,
    load_config,
)

# Top-level sections that load_config requires to be present.
REQUIRED_SECTIONS = ["model", "tracker", "track_timeout_sec", "entrance", "indoor"]


# ──────────────────────────────────────────────────────────────
# Happy path: real shipped config + a temp config
# ──────────────────────────────────────────────────────────────
def test_real_config_yaml_loads(real_config_path):
    """The config.yaml shipped in the repo parses into a Config object."""
    cfg = load_config(str(real_config_path))
    assert isinstance(cfg, Config)


def test_required_sections_present(real_config_path):
    raw = yaml.safe_load(real_config_path.read_text(encoding="utf-8"))
    for section in REQUIRED_SECTIONS:
        assert section in raw, f"missing required section: {section}"


def test_config_loads_from_temp_file(write_yaml, valid_raw_config):
    cfg = load_config(str(write_yaml(valid_raw_config)))
    assert isinstance(cfg, Config)
    assert isinstance(cfg.model, ModelConfig)
    assert isinstance(cfg.entrance, EntranceConfig)
    assert isinstance(cfg.indoor, IndoorConfig)


# ──────────────────────────────────────────────────────────────
# Type correctness of parsed values
# ──────────────────────────────────────────────────────────────
def test_value_types(write_yaml, valid_raw_config):
    cfg = load_config(str(write_yaml(valid_raw_config)))

    # str
    assert isinstance(cfg.model.path, str)
    assert isinstance(cfg.tracker, str)
    assert isinstance(cfg.entrance.entry_direction, str)
    # float
    assert isinstance(cfg.model.conf_threshold, float)
    assert isinstance(cfg.model.iou_threshold, float)
    assert isinstance(cfg.track_timeout_sec, float)
    assert isinstance(cfg.entrance.cooldown_sec, float)
    assert isinstance(cfg.indoor.cashier_min_seconds, float)
    # tuple (line endpoints become Point tuples)
    assert isinstance(cfg.entrance.line_start, tuple)
    assert isinstance(cfg.entrance.line_end, tuple)
    # list (of tuples) for the cashier polygon
    assert isinstance(cfg.indoor.cashier_zone, list)
    assert all(isinstance(p, tuple) for p in cfg.indoor.cashier_zone)
    # int components inside the points
    assert all(isinstance(c, int) for c in cfg.entrance.line_start)
    assert all(isinstance(c, int) for p in cfg.indoor.cashier_zone for c in p)


def test_entry_direction_is_lowercased(write_yaml, valid_raw_config):
    raw = copy.deepcopy(valid_raw_config)
    raw["entrance"]["entry_direction"] = "RIGHT"
    cfg = load_config(str(write_yaml(raw)))
    assert cfg.entrance.entry_direction == "right"


# ──────────────────────────────────────────────────────────────
# Dataclass construction directly (no file needed)
# ──────────────────────────────────────────────────────────────
def test_dataclasses_construct_directly():
    model = ModelConfig(path="m.pt", conf_threshold=0.3, iou_threshold=0.5)
    entrance = EntranceConfig(
        video="v", output="o", events="e",
        line_start=(1, 2), line_end=(3, 4),
        entry_direction="left", cooldown_sec=5.0,
    )
    indoor = IndoorConfig(
        video="v", output="o", results="r",
        cashier_min_seconds=5.0, cashier_zone=[(0, 0), (1, 1)],
    )
    cfg = Config(
        model=model, tracker="t.yaml", track_timeout_sec=5.0,
        entrance=entrance, indoor=indoor,
    )
    assert cfg.model.path == "m.pt"
    assert cfg.entrance.line_start == (1, 2)
    assert cfg.indoor.cashier_zone[0] == (0, 0)


# ──────────────────────────────────────────────────────────────
# Error handling
# ──────────────────────────────────────────────────────────────
def test_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_config(str(tmp_path / "does_not_exist.yaml"))


@pytest.mark.parametrize(
    "section, key",
    [
        ("model", "path"),
        ("model", "conf_threshold"),
        ("entrance", "line_start"),
        ("indoor", "cashier_zone"),
    ],
)
def test_missing_required_field_raises_keyerror(write_yaml, valid_raw_config, section, key):
    raw = copy.deepcopy(valid_raw_config)
    del raw[section][key]
    with pytest.raises(KeyError):
        load_config(str(write_yaml(raw)))


def test_missing_top_level_section_raises_keyerror(write_yaml, valid_raw_config):
    raw = copy.deepcopy(valid_raw_config)
    del raw["indoor"]
    with pytest.raises(KeyError):
        load_config(str(write_yaml(raw)))


def test_invalid_yaml_raises(write_yaml):
    # Unbalanced brackets / bad indentation -> YAML parser error.
    bad = "model: [unclosed\nentrance: : :\n"
    with pytest.raises(yaml.YAMLError):
        load_config(str(write_yaml(bad, name="broken.yaml")))
