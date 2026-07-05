"""
processing/processor.py
-----------------------
:class:`PipelineCameraProcessor` — the concrete
:class:`~processing.ports.CameraProcessor` that runs one camera's pipeline.

The processor is the small, self-contained heart of the runtime: it pulls frames
from a :class:`~processing.ports.FrameSource`, threads each through a
:class:`~processing.ports.DetectionPipeline`, and publishes the results through a
:class:`~processing.ports.FrameSink` (the event bus). :meth:`run` is a blocking
loop designed to be driven either directly (deterministic unit tests over a
finite source) or on a background thread by the
:class:`~processing.engine.LocalProcessingEngine`.

All control methods (:meth:`pause`, :meth:`resume`, :meth:`stop`) are safe to
call from another thread; the loop reacts at the next frame boundary. The
mutable run counters are guarded by a lock and exposed only as immutable
:class:`~processing.domain.ProcessingSession` snapshots.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4

from identity.ports.clock import Clock

from processing.domain import ProcessingSession, ProcessingState
from processing.ports import CameraProcessor, DetectionPipeline, FrameSink, FrameSource

__all__ = ["PipelineCameraProcessor"]

logger = logging.getLogger(__name__)

#: Signature of the callback invoked once when a run reaches a terminal state.
TerminalCallback = Callable[[UUID, ProcessingState, str | None], None]


class PipelineCameraProcessor(CameraProcessor):
    """
    Runs the source → pipeline → sink loop for a single job.

    Args:
        job_id: The job this processor executes (stamped on every snapshot).
        source: The frame source to pull from.
        pipeline: The detection pipeline each frame is threaded through.
        sink: The terminal sink built events are published to.
        clock: The time source for run/frame timestamps.
        frame_interval_seconds: Pacing delay between frames (``0`` = no pacing).
        on_terminal: Optional callback invoked exactly once when the run ends,
            with the terminal state and any error message. Used by the engine to
            write the outcome back to the persisted job record.
    """

    def __init__(
        self,
        *,
        job_id: UUID,
        source: FrameSource,
        pipeline: DetectionPipeline,
        sink: FrameSink,
        clock: Clock,
        frame_interval_seconds: float = 0.0,
        on_terminal: TerminalCallback | None = None,
    ) -> None:
        self._job_id = job_id
        self._source = source
        self._pipeline = pipeline
        self._sink = sink
        self._clock = clock
        self._interval = max(0.0, frame_interval_seconds)
        self._on_terminal = on_terminal

        self._session_id = uuid4()
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        # Set == running; cleared == paused. Starts running.
        self._running_gate = threading.Event()
        self._running_gate.set()

        self._state = ProcessingState.PENDING
        self._started_at: datetime | None = None
        self._last_frame_at: datetime | None = None
        self._frames_processed = 0
        self._events_published = 0
        self._last_error: str | None = None

    # ── Runtime loop ──────────────────────────────────────────────────────
    def run(self) -> None:
        """Execute the loop until stopped or the source is exhausted."""
        terminal = ProcessingState.STOPPED
        error: str | None = None
        try:
            # Opening the source/sink is inside the guard: a real capture (e.g.
            # OpenCV over an unreachable stream/missing file) can fail here, and
            # that fault must surface as the job's ERROR state — not escape the
            # thread — so the supervisor's reconnect policy can recover it.
            self._source.open()
            self._sink.open()
            with self._lock:
                self._state = ProcessingState.RUNNING
                self._started_at = self._clock.now()
            terminal = self._loop()
        except Exception as exc:  # noqa: BLE001 - surfaced as job error state
            logger.exception("processing job %s failed", self._job_id)
            terminal = ProcessingState.ERROR
            error = str(exc) or type(exc).__name__
        finally:
            self._finish(terminal, error)

    def _loop(self) -> ProcessingState:
        while not self._stop_event.is_set():
            # Block here while paused, but wake promptly on stop.
            while not self._running_gate.is_set() and not self._stop_event.is_set():
                self._running_gate.wait(timeout=0.05)
            if self._stop_event.is_set():
                return ProcessingState.STOPPED

            frame = self._source.read()
            if frame is None:
                return ProcessingState.COMPLETED

            events = self._pipeline.process(frame)
            for event in events:
                self._sink.publish(event)

            with self._lock:
                self._frames_processed += 1
                self._events_published += len(events)
                self._last_frame_at = self._clock.now()

            if self._interval > 0.0:
                # Interruptible pacing sleep: returns early when stop is set.
                self._stop_event.wait(timeout=self._interval)
        return ProcessingState.STOPPED

    def _finish(self, terminal: ProcessingState, error: str | None) -> None:
        try:
            self._sink.close()
        finally:
            self._source.close()
        with self._lock:
            self._state = terminal
            if error is not None:
                self._last_error = error
        if self._on_terminal is not None:
            try:
                self._on_terminal(self._job_id, terminal, error)
            except Exception:  # noqa: BLE001 - callback must not break teardown
                logger.exception(
                    "terminal callback failed for job %s", self._job_id
                )

    # ── Controls ──────────────────────────────────────────────────────────
    def pause(self) -> None:
        self._running_gate.clear()
        with self._lock:
            if self._state is ProcessingState.RUNNING:
                self._state = ProcessingState.PAUSED

    def resume(self) -> None:
        with self._lock:
            if self._state is ProcessingState.PAUSED:
                self._state = ProcessingState.RUNNING
        self._running_gate.set()

    def stop(self) -> None:
        self._stop_event.set()
        # Release a paused loop so it can observe the stop and exit.
        self._running_gate.set()

    # ── Introspection ─────────────────────────────────────────────────────
    def session(self) -> ProcessingSession:
        with self._lock:
            return ProcessingSession(
                job_id=self._job_id,
                session_id=self._session_id,
                state=self._state,
                started_at=self._started_at,
                frames_processed=self._frames_processed,
                events_published=self._events_published,
                last_frame_at=self._last_frame_at,
                last_error=self._last_error,
            )
