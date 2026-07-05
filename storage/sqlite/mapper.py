"""
storage/sqlite/mapper.py
------------------------
Row ⇄ Event mapping for the SQLite backend (STORAGE_SYSTEM_DESIGN.md §6, §11).

The mapper is the seam between the *persistence model* (SQLite rows) and the
*domain model* (``Event`` subclasses). It does not (de)serialize by itself: it
delegates to an :class:`~storage.serialization.serializer.EventSerializer`,
reusing the domain's canonical ``Event.to_dict`` / ``from_dict`` so the storage
layer can never drift from the event format (§11). This keeps serialization
policy in one place and lets a backend swap serializers without touching mapping.

Storage-managed columns (``ingested_at_utc``, ``sequence``) are *write-time*
metadata owned by the Storage System (§9.1); they are not part of the domain
event and are supplied by the repository, not by the serializer.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from event import Event

from storage.serialization.serializer import EventSerializer, SerializedEvent


class EventRowMapper:
    """
    Converts between domain ``Event`` objects and SQLite row parameters.

    Args:
        serializer: The serializer used to translate an ``Event`` to a
            backend-neutral :class:`SerializedEvent` and back.
    """

    def __init__(self, serializer: EventSerializer) -> None:
        self._serializer = serializer

    @property
    def serializer(self) -> EventSerializer:
        """The serializer backing this mapper."""
        return self._serializer

    def to_parameters(
        self,
        event: Event,
        *,
        ingested_at_utc: str,
    ) -> dict[str, Any]:
        """
        Serialize ``event`` into a named-parameter dict for the events INSERT.

        The ``sequence`` column is intentionally omitted: it is assigned by the
        INSERT statement itself (monotonic, from ``MAX(sequence) + 1``) so write
        order is stable regardless of batching (§12, §14).

        Raises:
            SerializationError: The event could not be serialized.
        """
        record = self._serializer.serialize(event)
        return {
            "event_id": record.event_id,
            "event_type": record.event_type,
            "source": record.source,
            "timestamp_utc": record.timestamp,
            "payload": record.payload,
            "metadata": record.metadata,
            "schema_version": record.schema_version,
            "ingested_at_utc": ingested_at_utc,
        }

    def to_event(self, row: sqlite3.Row) -> Event:
        """
        Reconstruct the domain ``Event`` (correct subclass) from a stored row.

        Raises:
            SerializationError: The row could not be deserialized (e.g. a
                corrupted JSON document or an invalid stored value).
        """
        record = SerializedEvent(
            event_id=row["event_id"],
            event_type=row["event_type"],
            source=row["source"],
            timestamp=row["timestamp_utc"],
            payload=row["payload"],
            metadata=row["metadata"],
            schema_version=row["schema_version"],
        )
        return self._serializer.deserialize(record)


__all__ = ["EventRowMapper"]
