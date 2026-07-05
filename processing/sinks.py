"""
processing/sinks.py
-------------------
The terminal :class:`~processing.ports.FrameSink` — the one and only way the
pipeline reaches the outside world.

:class:`EventBusFrameSink` publishes every built event through the **existing**
:class:`~event_bus.EventBus`. This is the crux of the milestone's constraint:
processing never persists, analyses, or dispatches events itself; it hands them
to the frozen Event System and stops there. Everything downstream (storage,
analytics, dashboards) subscribes to that bus and is wired by the composition
root — the pipeline neither knows nor cares who listens.
"""

from __future__ import annotations

import logging

from event import Event
from event_bus import EventBus

from processing.ports import FrameSink

__all__ = ["EventBusFrameSink"]

logger = logging.getLogger(__name__)


class EventBusFrameSink(FrameSink):
    """
    Publishes pipeline events onto the shared event bus.

    Args:
        bus: The event bus to publish onto (the Event System's abstraction).
    """

    def __init__(self, bus: EventBus) -> None:
        self._bus = bus
        self._open = False

    def open(self) -> None:
        self._open = True

    def publish(self, event: Event) -> None:
        if not self._open:
            raise RuntimeError("sink must be opened before publishing")
        self._bus.publish(event)

    def close(self) -> None:
        self._open = False
