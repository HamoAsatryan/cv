"""
storage/serialization/serializer.py
-----------------------------------
The serialization *port* of the Storage System (STORAGE_SYSTEM_DESIGN.md §4.3,
§11).

An ``EventSerializer`` converts a domain ``Event`` into a **backend-neutral
record** (``SerializedEvent``) and back. The record promotes identity / type /
source / timestamp to typed fields (for indexing by a backend) while keeping
``payload`` and ``metadata`` as opaque JSON-text documents, so *new event types
require no schema change* (Open/Closed at the data layer).

This module defines the *contract only*: the ``SerializedEvent`` value object,
the abstract ``EventSerializer`` port, and the ``EventTypeRegistry`` used to
reconstruct the correct concrete ``Event`` subclass on ``deserialize``. It
contains no backend, database, or driver code — the JSON implementation lives in
``json_serializer.py``, and other formats (MessagePack, Avro, Protobuf) can be
added as sibling implementations without touching this port.

Design guarantees expected of every implementation:

* **Round-trip fidelity** — ``deserialize(serialize(event)) == event`` for the
  base ``Event`` and every registered subclass, preserving ``event_id``,
  ``timestamp``, ``event_type``, ``source``, ``payload`` and ``metadata``.
* **Correct subclass reconstruction** — ``deserialize`` returns the concrete
  ``Event`` subclass selected by ``event_type`` via the registry, defaulting to
  base ``Event`` for unknown types.
* **Forward compatibility** — unknown extra keys inside ``payload`` / ``metadata``
  are preserved, never dropped; each record carries a ``schema_version`` so older
  rows can be up-converted.
* **Domain-typed failures** — serialization problems are raised as
  ``storage.ports.errors.SerializationError`` (§16), never as a raw codec error.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from event import Event

#: Version of the serialized record shape written by this delivery. Stored on
#: every ``SerializedEvent`` so a future deserializer can up-convert older rows.
CURRENT_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class SerializedEvent:
    """
    Backend-neutral, immutable serialized form of an ``Event`` (§4.3, §11).

    The "hybrid relational + document" record: identity, type, source and
    timestamp are promoted to individual fields so a backend can index them as
    columns, while ``payload`` and ``metadata`` are carried as JSON-text
    documents so adding a new event type never requires a schema change.

    A backend adapter maps these fields onto its own storage (SQLite columns,
    PostgreSQL ``JSONB``, a Kafka record, …). This object itself is completely
    backend-agnostic and contains no driver concerns.

    Attributes:
        event_id: The event's ``event_id`` as a string (UUID text form).
        event_type: The event's ``event_type`` value.
        source: The producer identity that emitted the event.
        timestamp: The event's UTC ``timestamp`` as ISO-8601 text (matches
            ``Event.timestamp.isoformat()``; sorts lexicographically for UTC).
        payload: The event ``payload`` dict encoded as a JSON-text document.
        metadata: The event ``metadata`` dict encoded as a JSON-text document.
        schema_version: The serializer schema version that produced this record.
    """

    event_id: str
    event_type: str
    source: str
    timestamp: str
    payload: str
    metadata: str
    schema_version: int = CURRENT_SCHEMA_VERSION


class EventTypeRegistry:
    """
    Maps an ``event_type`` value to the concrete ``Event`` subclass that should
    be reconstructed for it on ``deserialize`` (§11 "type registry", §24.3).

    This is the extension seam for supporting *future* event subclasses: a new
    ``Event`` subclass is supported simply by registering it here — no change to
    the serializer, the repository, or the events themselves. Unregistered types
    fall back to the ``default`` class (base ``Event``), so unknown/older data
    still deserializes.
    """

    def __init__(self, default: type[Event] = Event) -> None:
        if not (isinstance(default, type) and issubclass(default, Event)):
            raise TypeError("default must be an Event subclass")
        self._default = default
        self._by_type: dict[str, type[Event]] = {}

    def register(self, event_type: str, cls: type[Event]) -> "EventTypeRegistry":
        """
        Register ``cls`` as the concrete type for ``event_type``.

        Returns ``self`` so registrations can be chained. Re-registering an
        ``event_type`` overrides the previous mapping.

        Raises:
            TypeError: ``cls`` is not an ``Event`` subclass.
        """
        if not (isinstance(cls, type) and issubclass(cls, Event)):
            raise TypeError("cls must be an Event subclass")
        # Normalise to plain ``str`` so ``StrEnum`` values and plain strings key
        # identically.
        self._by_type[str(event_type)] = cls
        return self

    def resolve(self, event_type: str) -> type[Event]:
        """Return the class registered for ``event_type``, else the default."""
        return self._by_type.get(str(event_type), self._default)

    def is_registered(self, event_type: str) -> bool:
        """Whether an explicit (non-default) mapping exists for ``event_type``."""
        return str(event_type) in self._by_type

    @property
    def default(self) -> type[Event]:
        """The fallback class used for unregistered event types."""
        return self._default


class EventSerializer(ABC):
    """
    Abstract, format-neutral serializer port (§4.3).

    Implementations translate a domain ``Event`` to a ``SerializedEvent`` record
    and back, and must honour the round-trip, subclass-reconstruction,
    forward-compatibility and domain-typed-failure guarantees documented on this
    module. The port is deliberately tiny (Interface Segregation) and free of
    any backend or format leakage in its signatures.
    """

    @abstractmethod
    def serialize(self, event: Event) -> SerializedEvent:
        """
        Convert ``event`` into a backend-neutral ``SerializedEvent`` record.

        Must preserve ``event_id``, ``timestamp``, ``event_type``, ``source``,
        ``payload`` and ``metadata`` with full fidelity.

        Raises:
            SerializationError: The event could not be serialized.
        """
        raise NotImplementedError

    @abstractmethod
    def deserialize(self, record: SerializedEvent) -> Event:
        """
        Reconstruct an ``Event`` from a ``SerializedEvent`` record.

        Returns the correct concrete ``Event`` subclass selected by
        ``record.event_type`` (defaulting to base ``Event``), with all fields
        restored to their original values.

        Raises:
            SerializationError: The record could not be deserialized.
        """
        raise NotImplementedError


__all__ = [
    "CURRENT_SCHEMA_VERSION",
    "SerializedEvent",
    "EventTypeRegistry",
    "EventSerializer",
]
