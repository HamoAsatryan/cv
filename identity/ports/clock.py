"""
identity/ports/clock.py
-----------------------
The :class:`Clock` port — an injectable source of the current time.

Time is treated as an explicit dependency rather than reached through a global
``datetime.now()``. This keeps the services deterministic and unit-testable (a
fake clock can freeze or advance time) and honours the "no hidden singleton
state" rule: the concrete clock is created once and injected.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime


class Clock(ABC):
    """An abstraction over "what time is it now?" (always timezone-aware UTC)."""

    @abstractmethod
    def now(self) -> datetime:
        """Return the current instant as a timezone-aware UTC ``datetime``."""
        raise NotImplementedError


__all__ = ["Clock"]
