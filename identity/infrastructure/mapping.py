"""
identity/infrastructure/mapping.py
----------------------------------
Small conversion helpers shared by the ORM ↔ domain mappers across the identity,
organizations, and projects packages.

SQLite does not persist timezone information, so timestamps read back naive.
:func:`ensure_utc` normalises any datetime the ORM yields to timezone-aware UTC,
guaranteeing the domain always works with aware instants regardless of backend.
"""

from __future__ import annotations

from datetime import datetime, timezone


def ensure_utc(value: datetime) -> datetime:
    """Return ``value`` as timezone-aware UTC (attaching UTC if it is naive)."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


__all__ = ["ensure_utc"]
