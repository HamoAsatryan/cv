"""
storage/serialization/json_serializer.py
-----------------------------------------
JSON implementation of the ``EventSerializer`` port (STORAGE_SYSTEM_DESIGN.md
§11).

``JsonEventSerializer`` is the canonical, first serializer. It deliberately does
**not** invent a second serialization format: it delegates to the Event System's
own ``Event.to_dict()`` / ``Event.from_dict()``, so the storage layer inherits
the domain's format and validation and can never drift from it.

Storage shape (§9.1, §11):

* ``event_id`` / ``event_type`` / ``source`` / ``timestamp`` are promoted to
  scalar record fields (a backend indexes them as columns).
* ``payload`` and ``metadata`` are stored as JSON-text documents — so new event
  types need no schema change, and unknown extra keys survive a round trip.

Type reconstruction on ``deserialize`` uses an ``EventTypeRegistry`` to pick the
concrete subclass (``EntryEvent`` / ``ExitEvent`` / ``PurchaseEvent``, defaulting
to base ``Event``); registering a new subclass is all that is needed to support
future event types (§24.3).

The concrete CV event classes live in the domain module ``event_types``. That
module is imported *lazily* when the default registry is built (never at import
time of this serializer), so the serializer stays importable and fully
functional on its own — if the concrete types are unavailable, unknown event
types simply deserialize to the base ``Event``, which is exactly the registry's
documented fallback contract.
"""

from __future__ import annotations

import json
from typing import Any

from event import Event

from storage.ports.errors import SerializationError
from storage.serialization.serializer import (
    CURRENT_SCHEMA_VERSION,
    EventSerializer,
    EventTypeRegistry,
    SerializedEvent,
)


def default_event_type_registry() -> EventTypeRegistry:
    """
    Build the registry pre-populated with the platform's known CV event types.

    Maps each concrete event's ``event_type`` value to its class so
    ``deserialize`` reconstructs the right subclass. The concrete classes are
    imported lazily; if ``event_types`` cannot be imported the registry is still
    returned with base ``Event`` as the fallback for every type (the serializer
    never fails to build). Callers can ``register`` additional subclasses on the
    returned instance to support future event types without code changes here.
    """
    registry = EventTypeRegistry(default=Event)
    try:
        from event_types import (
            EntryEvent,
            EventType,
            ExitEvent,
            PurchaseEvent,
        )
    except Exception:  # noqa: BLE001 - degrade gracefully to base-Event fallback
        return registry
    return (
        registry
        .register(EventType.ENTRY, EntryEvent)
        .register(EventType.EXIT, ExitEvent)
        .register(EventType.PURCHASE, PurchaseEvent)
    )


class JsonEventSerializer(EventSerializer):
    """
    JSON ``EventSerializer`` that reuses the domain ``Event`` (de)serialization.

    Args:
        registry: The type registry used to reconstruct concrete subclasses on
            ``deserialize``. Defaults to :func:`default_event_type_registry`.
    """

    def __init__(self, registry: EventTypeRegistry | None = None) -> None:
        self._registry = registry or default_event_type_registry()

    @property
    def registry(self) -> EventTypeRegistry:
        """The type registry this serializer uses for reconstruction."""
        return self._registry

    def serialize(self, event: Event) -> SerializedEvent:
        if not isinstance(event, Event):
            raise SerializationError(
                f"cannot serialize non-Event object of type {type(event)!r}"
            )
        try:
            # Delegate to the domain's canonical form (round-trip fidelity).
            data = event.to_dict()
            return SerializedEvent(
                event_id=str(data["event_id"]),
                event_type=str(data["event_type"]),
                source=str(data["source"]),
                timestamp=str(data["timestamp"]),
                payload=json.dumps(data.get("payload", {})),
                metadata=json.dumps(data.get("metadata", {})),
                schema_version=CURRENT_SCHEMA_VERSION,
            )
        except SerializationError:
            raise
        except Exception as exc:  # noqa: BLE001 - translate at the boundary (§16)
            raise SerializationError(
                f"failed to serialize event: {exc}"
            ) from exc

    def deserialize(self, record: SerializedEvent) -> Event:
        if not isinstance(record, SerializedEvent):
            raise SerializationError(
                "cannot deserialize object of type "
                f"{type(record)!r}; expected SerializedEvent"
            )
        try:
            payload = self._loads_document(record.payload, "payload")
            metadata = self._loads_document(record.metadata, "metadata")

            data: dict[str, Any] = {
                "event_id": record.event_id,
                "event_type": record.event_type,
                "timestamp": record.timestamp,
                "source": record.source,
                "payload": payload,
                "metadata": metadata,
            }

            cls = self._registry.resolve(record.event_type)
            # ``from_dict`` reconstructs identity/timestamp and re-runs the
            # subclass ``validate_payload`` hook, so drift is impossible.
            return cls.from_dict(data)
        except SerializationError:
            raise
        except Exception as exc:  # noqa: BLE001 - translate at the boundary (§16)
            raise SerializationError(
                f"failed to deserialize event: {exc}"
            ) from exc

    @staticmethod
    def _loads_document(raw: str, name: str) -> dict[str, Any]:
        """Decode a JSON-text document field into a dict, validating its shape."""
        try:
            value = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise SerializationError(
                f"{name} is not valid JSON: {exc}"
            ) from exc
        if not isinstance(value, dict):
            raise SerializationError(
                f"{name} must decode to an object, got {type(value)!r}"
            )
        return value


__all__ = ["JsonEventSerializer", "default_event_type_registry"]
