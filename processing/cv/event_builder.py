"""
processing/cv/event_builder.py
------------------------------
:class:`CVEventBuilder` — the real :class:`~processing.ports.EventBuilder` that
turns tracked people into the platform's **existing** CV events.

It reproduces the semantics of the legacy MVP scripts, but as a single,
composable pipeline stage:

* **Entry / exit** — a track that crosses the configured line (a sign change of
  :func:`~processing.cv.geometry.side_of_line`) yields an
  :class:`~event_types.EntryEvent` or :class:`~event_types.ExitEvent`, debounced
  by a per-track cooldown (mirrors ``process_entrance``).
* **Entry zone** — alternatively, a track whose foot first steps into the
  configured entry polygon yields one :class:`~event_types.EntryEvent`; this lets
  the visual zone editor drive visitor counting with a polygon instead of a line.
* **Purchase** — a track that dwells *consecutively* in the cashier zone for
  ``min_seconds`` yields exactly one :class:`~event_types.PurchaseEvent`
  (mirrors ``process_indoor``).

No new event types are introduced. The stage is stateful across frames (it must
remember each track's last side of the line and its consecutive cashier dwell),
which is legitimate: a :class:`~processing.processor.PipelineCameraProcessor`
drives one builder instance sequentially, one frame at a time, in order.
"""

from __future__ import annotations

from dataclasses import dataclass

from event import Event
from event_types import EntryEvent, ExitEvent, PurchaseEvent

from processing.cv.config import EventBuilderConfig
from processing.cv.geometry import (
    Point,
    box_center,
    box_foot,
    point_in_polygon,
    side_of_line,
)
from processing.ports import EventBuilder, Track, TrackingResult

__all__ = ["CVEventBuilder"]

#: Entry-direction values for which a positive line side counts as an entry.
_POSITIVE_ENTRY = frozenset({"right", "up"})


@dataclass(slots=True)
class _TrackState:
    """Mutable per-track state the builder threads across frames."""

    last_side: float | None = None
    last_event_time: float = -1.0e9
    cashier_frames: int = 0
    purchased: bool = False
    last_seen_frame: int = 0
    inside_entry: bool = False
    last_entry_time: float = -1.0e9


class CVEventBuilder(EventBuilder):
    """
    Convert per-frame tracks into entry/exit/purchase events.

    Args:
        source: The stable ``event_source`` stamped on every event (mirrors the
            owning camera/job), so downstream consumers can attribute it.
        config: The :class:`EventBuilderConfig` describing fps, the optional
            entry/exit line, and the optional cashier zone.
    """

    def __init__(self, *, source: str, config: EventBuilderConfig) -> None:
        if not source:
            raise ValueError("event source must not be empty")
        self._source = source
        self._config = config
        self._fps = float(config.fps)
        self._cashier_min_frames = (
            config.cashier_zone.min_seconds * self._fps
            if config.cashier_zone is not None
            else 0.0
        )
        self._tracks: dict[int, _TrackState] = {}

    def process(self, item: TrackingResult) -> list[Event]:
        frame_index = item.frame.index
        time_sec = float(frame_index) / self._fps
        events: list[Event] = []

        for track in item.tracks:
            state = self._tracks.get(track.track_id)
            if state is None:
                state = _TrackState()
                self._tracks[track.track_id] = state
            state.last_seen_frame = frame_index

            crossing = self._line_event(track, state, frame_index, time_sec)
            if crossing is not None:
                events.append(crossing)

            entry = self._entry_zone_event(track, state, frame_index, time_sec)
            if entry is not None:
                events.append(entry)

            purchase = self._purchase_event(track, state, frame_index, time_sec)
            if purchase is not None:
                events.append(purchase)

        self._prune(frame_index)
        return events

    # ── Entry / exit line crossing ────────────────────────────────────────
    def _line_event(
        self, track: Track, state: _TrackState, frame_index: int, time_sec: float
    ) -> Event | None:
        line = self._config.line
        if line is None:
            return None

        center = box_center(
            track.box.x, track.box.y, track.box.width, track.box.height
        )
        current_side = side_of_line(center, line.start, line.end)
        previous_side = state.last_side
        state.last_side = current_side

        if previous_side is None:
            return None

        crossed = (
            previous_side != 0.0
            and current_side != 0.0
            and previous_side * current_side < 0.0
        )
        if not crossed:
            return None
        if time_sec - state.last_event_time < line.cooldown_seconds:
            return None

        state.last_event_time = time_sec
        payload = {
            "track_id": track.track_id,
            "frame": frame_index,
            "time_sec": round(time_sec, 3),
        }
        metadata = self._metadata(track, center)
        if self._is_entry(line.entry_direction, current_side):
            return EntryEvent(source=self._source, payload=payload, metadata=metadata)
        return ExitEvent(source=self._source, payload=payload, metadata=metadata)

    @staticmethod
    def _is_entry(entry_direction: str, current_side: float) -> bool:
        """Whether a crossing landing on ``current_side`` counts as an entry."""
        if entry_direction in _POSITIVE_ENTRY:
            return current_side > 0.0
        return current_side < 0.0

    # ── Entry zone (polygon step-in) ──────────────────────────────────────
    def _entry_zone_event(
        self, track: Track, state: _TrackState, frame_index: int, time_sec: float
    ) -> Event | None:
        zone = self._config.entry_zone
        if zone is None:
            return None

        foot = box_foot(track.box.x, track.box.y, track.box.width, track.box.height)
        inside = point_in_polygon(foot, zone.polygon)
        was_inside = state.inside_entry
        state.inside_entry = inside

        # Count only the outside → inside transition, debounced per track.
        if not inside or was_inside:
            return None
        if time_sec - state.last_entry_time < zone.cooldown_seconds:
            return None

        state.last_entry_time = time_sec
        payload = {
            "track_id": track.track_id,
            "frame": frame_index,
            "time_sec": round(time_sec, 3),
        }
        return EntryEvent(
            source=self._source,
            payload=payload,
            metadata=self._metadata(track, foot),
        )

    # ── Purchase (consecutive cashier dwell) ──────────────────────────────
    def _purchase_event(
        self, track: Track, state: _TrackState, frame_index: int, time_sec: float
    ) -> Event | None:
        zone = self._config.cashier_zone
        if zone is None:
            return None

        foot = box_foot(track.box.x, track.box.y, track.box.width, track.box.height)
        if not point_in_polygon(foot, zone.polygon):
            # Leaving the zone breaks the consecutive dwell run.
            state.cashier_frames = 0
            return None

        state.cashier_frames += 1
        if state.purchased or state.cashier_frames < self._cashier_min_frames:
            return None

        state.purchased = True
        payload = {
            "track_id": track.track_id,
            "frame": frame_index,
            "time_sec": round(time_sec, 3),
            "cashier_seconds": round(state.cashier_frames / self._fps, 3),
        }
        return PurchaseEvent(
            source=self._source,
            payload=payload,
            metadata=self._metadata(track, foot),
        )

    # ── Helpers ───────────────────────────────────────────────────────────
    def _metadata(self, track: Track, point: Point) -> dict[str, object]:
        """Build the shared, schema-stable event metadata for a track."""
        return {
            "stage": "cv",
            "label": track.label,
            "confidence": round(float(track.confidence), 4),
            "point": [round(point[0], 2), round(point[1], 2)],
        }

    def _prune(self, frame_index: int) -> None:
        """Drop state for tracks unseen beyond the configured timeout."""
        timeout = self._config.track_timeout_frames
        stale = [
            track_id
            for track_id, state in self._tracks.items()
            if frame_index - state.last_seen_frame > timeout
        ]
        for track_id in stale:
            del self._tracks[track_id]
