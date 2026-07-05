"""
api/schemas/common.py
----------------------
Shared response schemas used across routers.

These Pydantic v2 models are the *wire representation* of the platform's
immutable domain value objects. The API never mutates or recomputes anything:
each schema carries a :meth:`from_domain` adapter that projects a domain object
(e.g. :class:`~analytics.AnalyticsWindow`) onto its JSON shape verbatim.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from analytics import AnalyticsWindow


class AnalyticsWindowSchema(BaseModel):
    """Wire representation of an :class:`~analytics.AnalyticsWindow`."""

    model_config = ConfigDict(frozen=True)

    time_from: datetime | None = Field(
        default=None, description="Inclusive UTC lower bound on event timestamps."
    )
    time_to: datetime | None = Field(
        default=None, description="Exclusive UTC upper bound on event timestamps."
    )
    sources: list[str] = Field(
        default_factory=list,
        description="Event sources the window is restricted to (empty = all).",
    )

    @classmethod
    def from_domain(cls, window: AnalyticsWindow) -> "AnalyticsWindowSchema":
        """Project an :class:`~analytics.AnalyticsWindow` onto its wire shape."""
        return cls(
            time_from=window.time_from,
            time_to=window.time_to,
            sources=list(window.sources),
        )


__all__ = ["AnalyticsWindowSchema"]
