"""
tests/storage/test_serialization.py
-----------------------------------
Unit tests for the Event Serializer (STORAGE_SYSTEM_DESIGN.md §4.3, §11, §23).

Covers:

* the ``EventSerializer`` port structure,
* the backend-neutral ``SerializedEvent`` record,
* the ``EventTypeRegistry`` (subclass reconstruction / extension seam),
* the canonical ``JsonEventSerializer``: field-preserving serialization,
  full round-trip fidelity for the base ``Event`` and for arbitrary subclasses,
  correct subclass reconstruction, support for *future* subclasses,
  forward-compatibility with unknown keys, and domain-typed error handling.

Note on ``event_types``: the concrete CV event classes (``EntryEvent`` etc.)
live in that domain module, which this test does not modify. Tests that exercise
those concrete classes are skipped automatically if the module is not importable
in the current environment; the serializer's own behaviour is proved end-to-end
using the base ``Event`` and a locally-defined subclass, so coverage does not
depend on that module.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError, dataclass
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest

from event import Event
from storage.ports.errors import SerializationError
from storage.serialization import (
    CURRENT_SCHEMA_VERSION,
    EventSerializer,
    EventTypeRegistry,
    JsonEventSerializer,
    SerializedEvent,
    default_event_type_registry,
)

# Concrete CV events are optional here (their domain module may be unimportable
# in a bare environment). Guard the tests that need them.
try:
    from event_types import EntryEvent, EventType, ExitEvent, PurchaseEvent

    EVENT_TYPES_AVAILABLE = True
except Exception:  # noqa: BLE001
    EVENT_TYPES_AVAILABLE = False

requires_cv_events = pytest.mark.skipif(
    not EVENT_TYPES_AVAILABLE,
    reason="event_types (concrete CV events) not importable in this environment",
)


# ──────────────────────────────────────────────────────────────
# Helpers / fixtures
# ──────────────────────────────────────────────────────────────
FIXED_TS = datetime(2026, 1, 2, 3, 4, 5, 678000, tzinfo=timezone.utc)


def _base_event(**overrides) -> Event:
    kwargs = dict(
        event_type="entry",
        source="entrance_camera",
        payload={"track_id": 7, "frame": 42, "time_sec": 1.5},
        metadata={"camera": "cam-1", "correlation_id": "abc-123"},
        timestamp=FIXED_TS,
    )
    kwargs.update(overrides)
    return Event(**kwargs)


@dataclass(slots=True, frozen=True)
class _RestockEvent(Event):
    """A stand-in future ``Event`` subclass, defined only for these tests.

    It adds no defaulted fields (so it is valid under the base dataclass field
    ordering) and is used to prove registry-driven subclass reconstruction and
    support for future event types without depending on ``event_types``.
    """


@pytest.fixture
def serializer() -> JsonEventSerializer:
    return JsonEventSerializer()


# ──────────────────────────────────────────────────────────────
# Port structure (§4.3)
# ──────────────────────────────────────────────────────────────
class TestPortStructure:
    def test_serializer_is_abstract(self):
        with pytest.raises(TypeError):
            EventSerializer()  # type: ignore[abstract]

    def test_declares_method_surface(self):
        assert {"serialize", "deserialize"} <= set(
            EventSerializer.__abstractmethods__
        )

    def test_incomplete_subclass_cannot_instantiate(self):
        class Partial(EventSerializer):
            def serialize(self, event):  # missing deserialize
                return None

        with pytest.raises(TypeError):
            Partial()  # type: ignore[abstract]

    def test_json_serializer_is_an_event_serializer(self, serializer):
        assert isinstance(serializer, EventSerializer)


# ──────────────────────────────────────────────────────────────
# SerializedEvent record (§9.1, §11)
# ──────────────────────────────────────────────────────────────
class TestSerializedEvent:
    def test_default_schema_version(self):
        record = SerializedEvent(
            event_id="id",
            event_type="entry",
            source="cam",
            timestamp="2026-01-01T00:00:00+00:00",
            payload="{}",
            metadata="{}",
        )
        assert record.schema_version == CURRENT_SCHEMA_VERSION

    def test_is_immutable(self):
        record = SerializedEvent(
            event_id="id",
            event_type="entry",
            source="cam",
            timestamp="t",
            payload="{}",
            metadata="{}",
        )
        with pytest.raises(FrozenInstanceError):
            record.event_id = "other"  # type: ignore[misc]


# ──────────────────────────────────────────────────────────────
# EventTypeRegistry (§11, §24.3)
# ──────────────────────────────────────────────────────────────
class TestEventTypeRegistry:
    def test_default_is_base_event(self):
        reg = EventTypeRegistry()
        assert reg.default is Event
        assert reg.resolve("anything") is Event

    def test_register_and_resolve(self):
        reg = EventTypeRegistry().register("restock", _RestockEvent)
        assert reg.resolve("restock") is _RestockEvent

    def test_register_is_chainable(self):
        reg = EventTypeRegistry().register("a", _RestockEvent).register("b", Event)
        assert reg.resolve("a") is _RestockEvent
        assert reg.resolve("b") is Event

    def test_is_registered(self):
        reg = EventTypeRegistry().register("restock", _RestockEvent)
        assert reg.is_registered("restock") is True
        assert reg.is_registered("missing") is False

    def test_register_override(self):
        reg = (
            EventTypeRegistry()
            .register("x", _RestockEvent)
            .register("x", Event)
        )
        assert reg.resolve("x") is Event

    def test_unknown_type_falls_back_to_default(self):
        reg = EventTypeRegistry().register("restock", _RestockEvent)
        assert reg.resolve("unknown") is Event

    def test_custom_default(self):
        reg = EventTypeRegistry(default=_RestockEvent)
        assert reg.resolve("whatever") is _RestockEvent

    def test_rejects_non_event_default(self):
        with pytest.raises(TypeError):
            EventTypeRegistry(default=str)  # type: ignore[arg-type]

    def test_rejects_non_event_registration(self):
        reg = EventTypeRegistry()
        with pytest.raises(TypeError):
            reg.register("bad", int)  # type: ignore[arg-type]

    def test_register_returns_self_for_chaining(self):
        reg = EventTypeRegistry()
        assert reg.register("restock", _RestockEvent) is reg

    @requires_cv_events
    def test_default_registry_maps_known_cv_types(self):
        reg = default_event_type_registry()
        assert reg.resolve(EventType.ENTRY) is EntryEvent
        assert reg.resolve(EventType.EXIT) is ExitEvent
        assert reg.resolve(EventType.PURCHASE) is PurchaseEvent
        assert reg.resolve("something-else") is Event

    def test_default_registry_always_falls_back_to_base_event(self):
        # Robust regardless of whether the concrete CV types are importable.
        reg = default_event_type_registry()
        assert reg.resolve("totally-unknown-type") is Event


# ──────────────────────────────────────────────────────────────
# serialize (§4.3, §11)
# ──────────────────────────────────────────────────────────────
class TestSerialize:
    def test_returns_serialized_event(self, serializer):
        record = serializer.serialize(_base_event())
        assert isinstance(record, SerializedEvent)

    def test_promotes_scalar_fields(self, serializer):
        event = _base_event()
        record = serializer.serialize(event)
        assert record.event_id == str(event.event_id)
        assert record.event_type == "entry"
        assert record.source == "entrance_camera"
        assert record.timestamp == event.timestamp.isoformat()

    def test_scalar_fields_are_plain_str(self, serializer):
        record = serializer.serialize(_base_event())
        assert type(record.event_id) is str
        assert type(record.event_type) is str
        assert type(record.source) is str
        assert type(record.timestamp) is str

    def test_payload_and_metadata_are_json_text(self, serializer):
        import json

        event = _base_event()
        record = serializer.serialize(event)
        assert isinstance(record.payload, str)
        assert isinstance(record.metadata, str)
        assert json.loads(record.payload) == event.payload
        assert json.loads(record.metadata) == event.metadata

    def test_record_carries_schema_version(self, serializer):
        record = serializer.serialize(_base_event())
        assert record.schema_version == CURRENT_SCHEMA_VERSION

    def test_serialize_rejects_non_event(self, serializer):
        with pytest.raises(SerializationError):
            serializer.serialize({"not": "an event"})  # type: ignore[arg-type]


# ──────────────────────────────────────────────────────────────
# Round-trip fidelity (§11, §23)
# ──────────────────────────────────────────────────────────────
class TestRoundTrip:
    def test_base_event_round_trip_equal(self, serializer):
        # Use an unregistered ``event_type`` so reconstruction resolves to the
        # base ``Event`` (per §11 a known type string like "entry" correctly
        # rebuilds its concrete subclass, which is covered separately).
        event = _base_event(event_type="generic")
        restored = serializer.deserialize(serializer.serialize(event))
        assert restored == event
        assert type(restored) is Event

    def test_preserves_event_id(self, serializer):
        event = _base_event()
        restored = serializer.deserialize(serializer.serialize(event))
        assert restored.event_id == event.event_id
        assert isinstance(restored.event_id, UUID)

    def test_preserves_timestamp_including_tz(self, serializer):
        event = _base_event()
        restored = serializer.deserialize(serializer.serialize(event))
        assert restored.timestamp == event.timestamp
        assert restored.timestamp.tzinfo is not None
        assert restored.timestamp.utcoffset() == event.timestamp.utcoffset()

    def test_preserves_payload(self, serializer):
        event = _base_event()
        restored = serializer.deserialize(serializer.serialize(event))
        assert restored.payload == event.payload

    def test_preserves_metadata(self, serializer):
        event = _base_event()
        restored = serializer.deserialize(serializer.serialize(event))
        assert restored.metadata == event.metadata

    def test_preserves_event_type(self, serializer):
        event = _base_event(event_type="custom")
        restored = serializer.deserialize(serializer.serialize(event))
        assert restored.event_type == "custom"

    def test_preserves_source(self, serializer):
        event = _base_event(source="indoor_camera")
        restored = serializer.deserialize(serializer.serialize(event))
        assert restored.source == "indoor_camera"

    def test_preserves_empty_payload_and_metadata(self, serializer):
        # ``generic`` is unregistered → reconstructs as base ``Event`` (which
        # has no required-payload validation), isolating the empty-doc round trip.
        event = Event(event_type="generic", source="cam")
        restored = serializer.deserialize(serializer.serialize(event))
        assert restored.payload == {}
        assert restored.metadata == {}

    def test_unknown_type_deserializes_to_base_event(self, serializer):
        event = Event(event_type="weather", source="sensor", payload={"c": 1})
        restored = serializer.deserialize(serializer.serialize(event))
        assert type(restored) is Event
        assert restored.event_type == "weather"


# ──────────────────────────────────────────────────────────────
# Concrete CV subclasses (§11) — skipped if event_types unavailable
# ──────────────────────────────────────────────────────────────
@requires_cv_events
class TestConcreteCvSubclasses:
    def _cv_payload(self, **extra):
        payload = {"track_id": 7, "frame": 42, "time_sec": 1.5}
        payload.update(extra)
        return payload

    def test_entry_event_round_trip(self, serializer):
        event = EntryEvent(source="cam", payload=self._cv_payload())
        restored = serializer.deserialize(serializer.serialize(event))
        assert type(restored) is EntryEvent
        assert restored == event
        assert restored.event_type == EventType.ENTRY

    def test_exit_event_round_trip(self, serializer):
        event = ExitEvent(source="cam", payload=self._cv_payload())
        restored = serializer.deserialize(serializer.serialize(event))
        assert type(restored) is ExitEvent
        assert restored == event

    def test_purchase_event_round_trip(self, serializer):
        event = PurchaseEvent(
            source="cam", payload=self._cv_payload(cashier_seconds=12.0)
        )
        restored = serializer.deserialize(serializer.serialize(event))
        assert type(restored) is PurchaseEvent
        assert restored == event
        assert restored.event_id == event.event_id

    def test_serialized_type_is_plain_string(self, serializer):
        record = serializer.serialize(
            EntryEvent(source="cam", payload=self._cv_payload())
        )
        assert type(record.event_type) is str  # coerced away from StrEnum

    def test_subclass_validation_failure_raises(self, serializer):
        # PurchaseEvent requires ``cashier_seconds`` — a record missing it must
        # surface as a domain-typed SerializationError, not a raw ValueError.
        record = SerializedEvent(
            event_id=str(uuid4()),
            event_type="purchase",
            source="cam",
            timestamp=FIXED_TS.isoformat(),
            payload='{"track_id": 1, "frame": 2, "time_sec": 1.0}',
            metadata="{}",
        )
        with pytest.raises(SerializationError):
            serializer.deserialize(record)

    def test_purchase_runs_inherited_base_validation(self, serializer):
        # Proves the two-arg ``super().validate_payload()`` in PurchaseEvent
        # actually executes CVEvent's base checks: a record with a valid
        # ``cashier_seconds`` but an invalid ``track_id`` must still fail, which
        # can only happen if the inherited validation runs (regression guard for
        # the slots=True zero-arg ``super()`` bug).
        record = SerializedEvent(
            event_id=str(uuid4()),
            event_type="purchase",
            source="cam",
            timestamp=FIXED_TS.isoformat(),
            payload='{"track_id": "bad", "frame": 2, "time_sec": 1.0, '
            '"cashier_seconds": 5.0}',
            metadata="{}",
        )
        with pytest.raises(SerializationError):
            serializer.deserialize(record)


# ──────────────────────────────────────────────────────────────
# Future subclass support (§24.3)
# ──────────────────────────────────────────────────────────────
class TestFutureSubclassSupport:
    def test_registered_future_subclass_is_reconstructed(self):
        registry = default_event_type_registry().register(
            "restock", _RestockEvent
        )
        serializer = JsonEventSerializer(registry=registry)

        event = _RestockEvent(
            event_type="restock",
            source="warehouse",
            payload={"sku": "A1", "qty": 5},
        )
        restored = serializer.deserialize(serializer.serialize(event))

        assert type(restored) is _RestockEvent
        assert restored == event
        assert restored.event_id == event.event_id

    def test_future_subclass_falls_back_without_registration(self, serializer):
        event = _RestockEvent(
            event_type="restock", source="warehouse", payload={"sku": "A1"}
        )
        restored = serializer.deserialize(serializer.serialize(event))
        # Default serializer has no "restock" mapping → base Event, data intact.
        assert type(restored) is Event
        assert restored.event_type == "restock"
        assert restored.payload == {"sku": "A1"}

    def test_custom_registry_is_exposed(self):
        registry = EventTypeRegistry()
        serializer = JsonEventSerializer(registry=registry)
        assert serializer.registry is registry

    def test_default_registry_used_when_none_provided(self):
        serializer = JsonEventSerializer()
        assert isinstance(serializer.registry, EventTypeRegistry)


# ──────────────────────────────────────────────────────────────
# Forward-compatibility (§11 — unknown keys preserved)
# ──────────────────────────────────────────────────────────────
class TestForwardCompatibility:
    def test_unknown_payload_keys_preserved(self, serializer):
        event = Event(
            event_type="generic",
            source="cam",
            payload={"track_id": 1, "future_field": {"nested": [1, 2, 3]}},
        )
        restored = serializer.deserialize(serializer.serialize(event))
        assert restored.payload["future_field"] == {"nested": [1, 2, 3]}

    def test_unknown_metadata_keys_preserved(self, serializer):
        event = Event(
            event_type="generic",
            source="cam",
            metadata={"unknown": "keep-me", "correlation_id": "z"},
        )
        restored = serializer.deserialize(serializer.serialize(event))
        assert restored.metadata == {"unknown": "keep-me", "correlation_id": "z"}

    def test_newer_schema_version_still_deserializes(self, serializer):
        # A record written by a hypothetical future serializer version must not
        # be rejected outright (forward compatibility).
        event = _base_event()
        base = serializer.serialize(event)
        future = SerializedEvent(
            event_id=base.event_id,
            event_type=base.event_type,
            source=base.source,
            timestamp=base.timestamp,
            payload=base.payload,
            metadata=base.metadata,
            schema_version=CURRENT_SCHEMA_VERSION + 99,
        )
        restored = serializer.deserialize(future)
        assert restored.event_id == event.event_id


# ──────────────────────────────────────────────────────────────
# Deserialize error handling (§16)
# ──────────────────────────────────────────────────────────────
class TestDeserializeErrors:
    def test_rejects_non_record(self, serializer):
        with pytest.raises(SerializationError):
            serializer.deserialize({"event_id": "x"})  # type: ignore[arg-type]

    def test_invalid_payload_json_raises(self, serializer):
        record = SerializedEvent(
            event_id=str(uuid4()),
            event_type="entry",
            source="cam",
            timestamp=FIXED_TS.isoformat(),
            payload="{not valid json",
            metadata="{}",
        )
        with pytest.raises(SerializationError):
            serializer.deserialize(record)

    def test_payload_decoding_to_non_object_raises(self, serializer):
        record = SerializedEvent(
            event_id=str(uuid4()),
            event_type="entry",
            source="cam",
            timestamp=FIXED_TS.isoformat(),
            payload="[1, 2, 3]",  # valid JSON, but not an object
            metadata="{}",
        )
        with pytest.raises(SerializationError):
            serializer.deserialize(record)

    def test_malformed_timestamp_raises(self, serializer):
        record = SerializedEvent(
            event_id=str(uuid4()),
            event_type="entry",
            source="cam",
            timestamp="not-a-timestamp",
            payload="{}",
            metadata="{}",
        )
        with pytest.raises(SerializationError):
            serializer.deserialize(record)

    def test_invalid_event_id_raises(self, serializer):
        record = SerializedEvent(
            event_id="not-a-uuid",
            event_type="entry",
            source="cam",
            timestamp=FIXED_TS.isoformat(),
            payload="{}",
            metadata="{}",
        )
        with pytest.raises(SerializationError):
            serializer.deserialize(record)

    def test_empty_source_raises(self, serializer):
        # Base Event forbids an empty source; the failure must be domain-typed.
        record = SerializedEvent(
            event_id=str(uuid4()),
            event_type="entry",
            source="",
            timestamp=FIXED_TS.isoformat(),
            payload="{}",
            metadata="{}",
        )
        with pytest.raises(SerializationError):
            serializer.deserialize(record)
