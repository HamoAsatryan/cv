"""
identity/security/system_clock.py
---------------------------------
The production :class:`~identity.ports.clock.Clock` adapter: the real wall clock.
"""

from __future__ import annotations

from datetime import datetime, timezone

from identity.ports.clock import Clock


class SystemClock(Clock):
    """Returns the real current time as timezone-aware UTC."""

    def now(self) -> datetime:
        return datetime.now(timezone.utc)


__all__ = ["SystemClock"]
