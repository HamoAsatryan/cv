"""Tests for the track dataclasses and stale-track cleanup in utils.py."""

from __future__ import annotations

import pytest

from utils import EntranceTrack, PersonTrack, pop_stale_tracks


# ──────────────────────────────────────────────────────────────
# pop_stale_tracks
# ──────────────────────────────────────────────────────────────
def _track(track_id: int, last_seen_frame: int) -> PersonTrack:
    return PersonTrack(
        track_id=track_id,
        first_frame=0,
        last_frame=last_seen_frame,
        last_seen_frame=last_seen_frame,
    )


def test_pop_stale_removes_old_keeps_new():
    tracks = {
        1: _track(1, last_seen_frame=0),    # old: age 100 > 30 -> stale
        2: _track(2, last_seen_frame=80),   # age 20 <= 30 -> kept
        3: _track(3, last_seen_frame=100),  # age 0 -> kept
    }
    popped = pop_stale_tracks(tracks, current_frame=100, max_age_frames=30)

    assert [t.track_id for t in popped] == [1]
    assert set(tracks.keys()) == {2, 3}


def test_pop_stale_boundary_is_inclusive():
    """Age exactly equal to max_age_frames is NOT stale (strict > comparison)."""
    tracks = {1: _track(1, last_seen_frame=70)}  # age == 30
    popped = pop_stale_tracks(tracks, current_frame=100, max_age_frames=30)
    assert popped == []
    assert 1 in tracks


def test_pop_stale_empty_dict_is_safe():
    tracks: dict = {}
    assert pop_stale_tracks(tracks, current_frame=10, max_age_frames=5) == []
    assert tracks == {}


def test_pop_stale_returns_the_track_objects():
    t = _track(7, last_seen_frame=0)
    tracks = {7: t}
    popped = pop_stale_tracks(tracks, current_frame=100, max_age_frames=10)
    assert popped == [t]


# ──────────────────────────────────────────────────────────────
# PersonTrack initialisation
# ──────────────────────────────────────────────────────────────
def test_person_track_fields_and_defaults():
    pt = PersonTrack(track_id=1, first_frame=10, last_frame=20, last_seen_frame=20)
    assert pt.track_id == 1
    assert pt.first_frame == 10
    assert pt.last_frame == 20
    assert pt.last_seen_frame == 20
    # defaults
    assert pt.cashier_frames == 0
    assert pt.max_cashier_frames == 0
    assert pt.visited_cashier is False


def test_person_track_to_summary():
    pt = PersonTrack(track_id=3, first_frame=0, last_frame=60, last_seen_frame=60)
    pt.max_cashier_frames = 30
    pt.visited_cashier = True
    summary = pt.to_summary(fps=30.0)
    assert summary == {
        "track_id": 3,
        "duration_sec": 2.0,      # 60 frames / 30 fps
        "duration_fmt": "0:00:02",
        "cashier_sec": 1.0,       # 30 frames / 30 fps
        "bought": True,
    }


# ──────────────────────────────────────────────────────────────
# EntranceTrack defaults
# ──────────────────────────────────────────────────────────────
def test_entrance_track_defaults():
    et = EntranceTrack(track_id=5)
    assert et.track_id == 5
    assert et.last_side is None
    assert et.last_event_time == -1e9
    assert et.last_seen_frame == 0


# ──────────────────────────────────────────────────────────────
# cashier_frames consecutive-run logic
# ──────────────────────────────────────────────────────────────
def _apply_zone_frame(track: PersonTrack, inside: bool) -> None:
    """Mirror the per-frame cashier rule used in process_indoor.process_indoor:

    inside the zone  -> increment the consecutive counter and bump the max;
    outside the zone -> the consecutive run ends (counter resets to 0).
    """
    if inside:
        track.cashier_frames += 1
        track.max_cashier_frames = max(track.max_cashier_frames, track.cashier_frames)
    else:
        track.cashier_frames = 0


def test_cashier_frames_consecutive_run_and_reset():
    pt = PersonTrack(track_id=1, first_frame=0, last_frame=0, last_seen_frame=0)

    # Frames 1-3: continuously inside the zone.
    for _ in range(3):
        _apply_zone_frame(pt, inside=True)
    assert pt.cashier_frames == 3
    assert pt.max_cashier_frames == 3

    # Frame 4: left the zone -> current run resets, max is preserved.
    _apply_zone_frame(pt, inside=False)
    assert pt.cashier_frames == 0
    assert pt.max_cashier_frames == 3


def test_cashier_frames_max_is_longest_run():
    """A later, shorter run must not lower the recorded maximum."""
    pt = PersonTrack(track_id=2, first_frame=0, last_frame=0, last_seen_frame=0)

    sequence = [True, True, True, True,   # run of 4
                False,
                True, True]               # run of 2
    for inside in sequence:
        _apply_zone_frame(pt, inside)

    assert pt.cashier_frames == 2   # current run
    assert pt.max_cashier_frames == 4  # longest run survives the gap
