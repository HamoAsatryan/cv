"""
Tests for :class:`CVEventBuilder` — tracks → entry/exit/purchase events.

These exercise the crux of the milestone (event generation) deterministically,
with no OpenCV/YOLO dependency: the builder is fed hand-built tracks frame by
frame, exactly as the pipeline would.
"""

from __future__ import annotations

from event_types import EntryEvent, ExitEvent, PurchaseEvent

from processing.cv.config import (
    CashierZoneConfig,
    EventBuilderConfig,
    LineCrossingConfig,
)
from processing.cv.event_builder import CVEventBuilder
from tests.processing.cv.conftest import make_track, tracking_result

SOURCE = "camera:test"
# Vertical line at x=100; a box centre left of it has side > 0, right side < 0.
LINE = LineCrossingConfig(
    start=(100.0, 0.0), end=(100.0, 200.0), entry_direction="left", cooldown_seconds=1.0
)
# Axis-aligned cashier square.
ZONE = CashierZoneConfig(
    polygon=((100.0, 100.0), (300.0, 100.0), (300.0, 300.0), (100.0, 300.0)),
    min_seconds=0.1,
)


def _left_right_builder() -> CVEventBuilder:
    return CVEventBuilder(
        source=SOURCE, config=EventBuilderConfig(fps=25, line=LINE)
    )


def test_first_frame_emits_nothing() -> None:
    builder = _left_right_builder()
    events = builder.process(tracking_result(0, [make_track(1, x=45.0)]))
    assert events == []


def test_left_to_right_crossing_emits_entry() -> None:
    builder = _left_right_builder()
    builder.process(tracking_result(0, [make_track(1, x=45.0)]))  # centre 50 (left)
    events = builder.process(tracking_result(1, [make_track(1, x=145.0)]))  # centre 150
    assert len(events) == 1
    entry = events[0]
    assert isinstance(entry, EntryEvent)
    assert entry.source == SOURCE
    assert entry.payload["track_id"] == 1
    assert entry.payload["frame"] == 1
    assert entry.payload["time_sec"] == 0.04


def test_right_to_left_crossing_emits_exit() -> None:
    builder = _left_right_builder()
    builder.process(tracking_result(0, [make_track(1, x=145.0)]))
    events = builder.process(tracking_result(1, [make_track(1, x=45.0)]))
    assert len(events) == 1
    assert isinstance(events[0], ExitEvent)


def test_crossing_respects_cooldown() -> None:
    builder = _left_right_builder()
    builder.process(tracking_result(0, [make_track(1, x=45.0)]))
    first = builder.process(tracking_result(1, [make_track(1, x=145.0)]))
    # Cross back well within the 1.0s cooldown (0.08s - 0.04s).
    second = builder.process(tracking_result(2, [make_track(1, x=45.0)]))
    assert len(first) == 1
    assert second == []


def test_no_line_config_yields_no_crossing_events() -> None:
    builder = CVEventBuilder(source=SOURCE, config=EventBuilderConfig(fps=25))
    builder.process(tracking_result(0, [make_track(1, x=45.0)]))
    events = builder.process(tracking_result(1, [make_track(1, x=145.0)]))
    assert events == []


def test_consecutive_cashier_dwell_emits_single_purchase() -> None:
    builder = CVEventBuilder(
        source=SOURCE, config=EventBuilderConfig(fps=25, cashier_zone=ZONE)
    )
    # Foot point (200, 290) is inside the zone; min_frames = 0.1 * 25 = 2.5.
    track = make_track(1, x=190.0, y=250.0, w=20.0, h=40.0)
    out = [builder.process(tracking_result(i, [track])) for i in range(4)]
    flat = [e for frame_events in out for e in frame_events]
    assert len(flat) == 1
    purchase = flat[0]
    assert isinstance(purchase, PurchaseEvent)
    assert purchase.payload["cashier_seconds"] == 0.12
    assert purchase.payload["track_id"] == 1


def test_leaving_zone_resets_dwell_run() -> None:
    builder = CVEventBuilder(
        source=SOURCE, config=EventBuilderConfig(fps=25, cashier_zone=ZONE)
    )
    inside = make_track(1, x=190.0, y=250.0, w=20.0, h=40.0)
    outside = make_track(1, x=0.0, y=0.0, w=10.0, h=10.0)
    # Two inside, one outside (resets), then two inside == never 3 consecutive.
    for frame_index, track in enumerate([inside, inside, outside, inside, inside]):
        events = builder.process(tracking_result(frame_index, [track]))
        assert events == []


def test_stale_track_state_is_pruned() -> None:
    builder = CVEventBuilder(
        source=SOURCE,
        config=EventBuilderConfig(fps=25, line=LINE, track_timeout_frames=2),
    )
    builder.process(tracking_result(0, [make_track(1, x=45.0)]))
    # Advance well past the timeout with a different track present.
    builder.process(tracking_result(10, [make_track(2, x=45.0)]))
    # Track 1's state was pruned, so re-seeing it on the right does not cross
    # (no remembered previous side) — no event on the first re-sighting.
    events = builder.process(tracking_result(11, [make_track(1, x=145.0)]))
    assert events == []
