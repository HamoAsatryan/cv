"""
tests/storage/test_factory.py
-----------------------------
Unit tests for the storage composition layer (STORAGE_SYSTEM_DESIGN.md §4.5,
§20, §21, §24.1/§24.2).

Layered per the design's testing strategy (§23):

* **Configuration model** — validation, defaults, ``sqlite`` / ``from_mapping``
  helpers, immutability, SQLite option parsing.
* **Backend selection** — the factory returns the abstraction, chooses SQLite by
  default, and rejects unknown backends/serializers with a domain-typed error.
* **Registration / Open-Closed** — a brand-new backend and serializer can be
  registered against builder callables with no change to the factory, proving
  a future PostgreSQL / ClickHouse / Redis / Kafka adapter needs no
  architectural change.
* **Dependency Inversion** — callers only ever see ``EventRepository`` /
  ``EventSerializer``; misbehaving builders are rejected.
* **Startup validation** — an unhealthy backend is closed and surfaced as a
  domain ``ConnectionError``.
* **No hidden globals** — distinct factory instances have independent
  registries.

Isolation: in-memory / temp-file SQLite and fakes; no real cameras/video.
"""

from __future__ import annotations

from typing import Optional
from uuid import UUID

import pytest

from event import Event
from storage import (
    ConfigurationError,
    ConnectionError as StorageConnectionError,
    EventQuery,
    EventRepository,
    EventSerializer,
    HealthStatus,
    JsonEventSerializer,
    MigrationError,
    Page,
    SQLiteEventRepository,
    SQLiteOptions,
    StorageConfig,
    StorageError,
    StorageFactory,
    build_repository,
)
from storage.factory import (
    DEFAULT_BACKEND,
    DEFAULT_SERIALIZER,
)


# ──────────────────────────────────────────────────────────────
# Test doubles
# ──────────────────────────────────────────────────────────────
class _FakeRepository(EventRepository):
    """Minimal repository whose ``health_check`` result is controllable."""

    def __init__(self, *, healthy: bool = True) -> None:
        self._healthy = healthy
        self.closed = False

    def save(self, event: Event) -> UUID:  # pragma: no cover - unused
        return event.event_id

    def save_many(self, events) -> int:  # pragma: no cover - unused
        return 0

    def get(self, event_id: UUID) -> Optional[Event]:  # pragma: no cover
        return None

    def exists(self, event_id: UUID) -> bool:  # pragma: no cover
        return False

    def query(self, query: EventQuery) -> Page[Event]:  # pragma: no cover
        return Page()

    def stream(self, query: EventQuery):  # pragma: no cover
        yield from ()

    def count(self, query: EventQuery) -> int:  # pragma: no cover
        return 0

    def replay(self, query, bus, rate=None) -> int:  # pragma: no cover
        return 0

    def health_check(self) -> HealthStatus:
        if self.closed:
            return HealthStatus.UNAVAILABLE
        return (
            HealthStatus.HEALTHY if self._healthy else HealthStatus.UNAVAILABLE
        )

    def close(self) -> None:
        self.closed = True


# ──────────────────────────────────────────────────────────────
# StorageConfig model
# ──────────────────────────────────────────────────────────────
class TestStorageConfig:
    def test_defaults_to_sqlite_and_json(self):
        cfg = StorageConfig()
        assert cfg.backend == DEFAULT_BACKEND == "sqlite"
        assert cfg.serializer == DEFAULT_SERIALIZER == "json"
        assert cfg.validate_on_startup is True
        assert dict(cfg.options) == {}

    def test_is_immutable(self):
        cfg = StorageConfig()
        with pytest.raises((AttributeError, TypeError)):
            cfg.backend = "postgres"  # type: ignore[misc]

    def test_options_are_copied_not_aliased(self):
        source = {"path": ":memory:"}
        cfg = StorageConfig(options=source)
        source["path"] = "mutated.db"
        assert cfg.options["path"] == ":memory:"

    def test_rejects_empty_backend(self):
        with pytest.raises(ConfigurationError):
            StorageConfig(backend="")

    def test_rejects_non_string_serializer(self):
        with pytest.raises(ConfigurationError):
            StorageConfig(serializer=123)  # type: ignore[arg-type]

    def test_rejects_non_mapping_options(self):
        with pytest.raises(ConfigurationError):
            StorageConfig(options=["not", "a", "mapping"])  # type: ignore[arg-type]

    def test_sqlite_helper_builds_expected_config(self):
        cfg = StorageConfig.sqlite(":memory:", busy_timeout_ms=1234)
        assert cfg.backend == "sqlite"
        assert cfg.serializer == "json"
        assert cfg.options["path"] == ":memory:"
        assert cfg.options["busy_timeout_ms"] == 1234

    def test_from_mapping_parses_all_fields(self):
        cfg = StorageConfig.from_mapping(
            {
                "backend": "sqlite",
                "serializer": "json",
                "options": {"path": ":memory:"},
                "validate_on_startup": False,
            }
        )
        assert cfg.backend == "sqlite"
        assert cfg.options["path"] == ":memory:"
        assert cfg.validate_on_startup is False

    def test_from_mapping_defaults_when_keys_missing(self):
        cfg = StorageConfig.from_mapping({})
        assert cfg.backend == "sqlite"
        assert cfg.serializer == "json"

    def test_from_mapping_rejects_non_mapping(self):
        with pytest.raises(ConfigurationError):
            StorageConfig.from_mapping("nope")  # type: ignore[arg-type]

    def test_from_mapping_rejects_non_mapping_options(self):
        with pytest.raises(ConfigurationError):
            StorageConfig.from_mapping({"options": [1, 2, 3]})


# ──────────────────────────────────────────────────────────────
# SQLiteOptions parsing / validation
# ──────────────────────────────────────────────────────────────
class TestSQLiteOptions:
    def test_defaults(self):
        opts = SQLiteOptions.from_options({})
        assert opts.path == "events.db"
        assert opts.busy_timeout_ms == 5000
        assert opts.max_retries == 5
        assert opts.retry_backoff_s == 0.05
        assert opts.foreign_keys is True

    def test_parses_provided_values(self):
        opts = SQLiteOptions.from_options(
            {
                "path": ":memory:",
                "busy_timeout_ms": 250,
                "max_retries": 2,
                "retry_backoff_s": 0.01,
                "foreign_keys": False,
            }
        )
        assert opts.path == ":memory:"
        assert opts.busy_timeout_ms == 250
        assert opts.max_retries == 2
        assert opts.retry_backoff_s == 0.01
        assert opts.foreign_keys is False

    def test_rejects_unknown_option(self):
        with pytest.raises(ConfigurationError):
            SQLiteOptions.from_options({"pathh": ":memory:"})

    def test_rejects_non_integer_timeout(self):
        with pytest.raises(ConfigurationError):
            SQLiteOptions.from_options({"busy_timeout_ms": "abc"})

    def test_rejects_non_numeric_backoff(self):
        with pytest.raises(ConfigurationError):
            SQLiteOptions.from_options({"retry_backoff_s": "fast"})

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (True, True),
            (False, False),
            ("true", True),
            ("False", False),
            ("on", True),
            ("off", False),
            ("1", True),
            ("0", False),
        ],
    )
    def test_bool_coercion(self, value, expected):
        opts = SQLiteOptions.from_options({"foreign_keys": value})
        assert opts.foreign_keys is expected

    def test_rejects_bad_bool(self):
        with pytest.raises(ConfigurationError):
            SQLiteOptions.from_options({"foreign_keys": "maybe"})


# ──────────────────────────────────────────────────────────────
# Backend selection & construction (§4.5)
# ──────────────────────────────────────────────────────────────
class TestBackendSelection:
    def test_default_backends_and_serializers_registered(self):
        factory = StorageFactory()
        assert "sqlite" in factory.available_backends()
        assert "json" in factory.available_serializers()

    def test_create_returns_the_abstraction(self):
        factory = StorageFactory()
        repo = factory.create(StorageConfig.sqlite(":memory:"))
        try:
            # Depends on the abstraction, not the concrete class, but the
            # default backend is SQLite.
            assert isinstance(repo, EventRepository)
            assert isinstance(repo, SQLiteEventRepository)
        finally:
            repo.close()

    def test_create_with_no_config_uses_defaults(self, tmp_path, monkeypatch):
        # Default config would create ./events.db; run in a temp cwd so the test
        # never litters the repository.
        monkeypatch.chdir(tmp_path)
        factory = StorageFactory()
        repo = factory.create()
        try:
            assert isinstance(repo, EventRepository)
            assert repo.health_check() is HealthStatus.HEALTHY
        finally:
            repo.close()

    def test_create_serializer_default_is_json(self):
        factory = StorageFactory()
        serializer = factory.create_serializer(StorageConfig())
        assert isinstance(serializer, JsonEventSerializer)

    def test_unknown_backend_raises_configuration_error(self):
        factory = StorageFactory()
        with pytest.raises(ConfigurationError) as excinfo:
            factory.create(StorageConfig(backend="postgres"))
        # The message lists what *is* available to aid debugging.
        assert "postgres" in str(excinfo.value)
        assert "sqlite" in str(excinfo.value)

    def test_unknown_serializer_raises_configuration_error(self):
        factory = StorageFactory()
        with pytest.raises(ConfigurationError):
            factory.create(StorageConfig(serializer="protobuf"))

    def test_configuration_error_is_a_storage_error(self):
        # Callers can catch every storage failure with one except (§16).
        assert issubclass(ConfigurationError, StorageError)

    def test_create_rejects_non_config(self):
        factory = StorageFactory()
        with pytest.raises(ConfigurationError):
            factory.create(object())  # type: ignore[arg-type]

    def test_bad_sqlite_option_value_becomes_configuration_error(self):
        factory = StorageFactory()
        # Negative retries is rejected by the repository as ValueError; the
        # builder normalizes it to a ConfigurationError.
        with pytest.raises(ConfigurationError):
            factory.create(
                StorageConfig.sqlite(":memory:", max_retries=-1)
            )


# ──────────────────────────────────────────────────────────────
# Registration / Open-Closed extensibility (§24.1/§24.2)
# ──────────────────────────────────────────────────────────────
class TestRegistrationExtensibility:
    def test_register_new_backend_without_touching_factory(self):
        factory = StorageFactory()
        built: list[StorageConfig] = []

        def fake_backend(
            config: StorageConfig, serializer: EventSerializer
        ) -> EventRepository:
            built.append(config)
            return _FakeRepository()

        factory.register_backend("fake", fake_backend)
        assert "fake" in factory.available_backends()
        repo = factory.create(
            StorageConfig(backend="fake", validate_on_startup=False)
        )
        assert isinstance(repo, _FakeRepository)
        assert built and built[0].backend == "fake"

    def test_registered_backend_receives_the_serializer(self):
        factory = StorageFactory()
        seen: list[EventSerializer] = []

        def fake_backend(config, serializer) -> EventRepository:
            seen.append(serializer)
            return _FakeRepository()

        factory.register_backend("fake", fake_backend)
        factory.create(StorageConfig(backend="fake", validate_on_startup=False))
        assert isinstance(seen[0], JsonEventSerializer)

    def test_register_custom_serializer(self):
        factory = StorageFactory()

        class _CustomSerializer(JsonEventSerializer):
            pass

        factory.register_serializer("custom", lambda cfg: _CustomSerializer())
        serializer = factory.create_serializer(
            StorageConfig(serializer="custom")
        )
        assert isinstance(serializer, _CustomSerializer)

    def test_register_returns_self_for_chaining(self):
        factory = StorageFactory()
        result = factory.register_backend("fake", lambda c, s: _FakeRepository())
        assert result is factory

    def test_register_rejects_empty_name(self):
        factory = StorageFactory()
        with pytest.raises(ConfigurationError):
            factory.register_backend("", lambda c, s: _FakeRepository())

    def test_register_rejects_non_callable(self):
        factory = StorageFactory()
        with pytest.raises(ConfigurationError):
            factory.register_backend("fake", "not callable")  # type: ignore[arg-type]

    def test_register_serializer_rejects_non_callable(self):
        factory = StorageFactory()
        with pytest.raises(ConfigurationError):
            factory.register_serializer("bad", 123)  # type: ignore[arg-type]

    def test_can_override_default_backend(self):
        factory = StorageFactory()
        factory.register_backend("sqlite", lambda c, s: _FakeRepository())
        repo = factory.create(StorageConfig(validate_on_startup=False))
        assert isinstance(repo, _FakeRepository)


class TestBuilderContractEnforcement:
    def test_backend_builder_must_return_repository(self):
        factory = StorageFactory()
        factory.register_backend("bad", lambda c, s: "not a repo")  # type: ignore[arg-type,return-value]
        with pytest.raises(ConfigurationError):
            factory.create(StorageConfig(backend="bad", validate_on_startup=False))

    def test_serializer_builder_must_return_serializer(self):
        factory = StorageFactory()
        factory.register_serializer("bad", lambda c: "not a serializer")  # type: ignore[arg-type,return-value]
        with pytest.raises(ConfigurationError):
            factory.create_serializer(StorageConfig(serializer="bad"))


# ──────────────────────────────────────────────────────────────
# No hidden globals (§5)
# ──────────────────────────────────────────────────────────────
class TestNoHiddenGlobals:
    def test_factories_have_independent_registries(self):
        first = StorageFactory()
        second = StorageFactory()
        first.register_backend("only_in_first", lambda c, s: _FakeRepository())
        assert "only_in_first" in first.available_backends()
        assert "only_in_first" not in second.available_backends()


# ──────────────────────────────────────────────────────────────
# Startup validation (§17)
# ──────────────────────────────────────────────────────────────
class TestStartupValidation:
    def test_healthy_backend_is_returned(self):
        factory = StorageFactory()
        factory.register_backend("fake", lambda c, s: _FakeRepository(healthy=True))
        repo = factory.create(StorageConfig(backend="fake"))
        assert isinstance(repo, _FakeRepository)

    def test_unhealthy_backend_is_rejected_and_closed(self):
        factory = StorageFactory()
        created: list[_FakeRepository] = []

        def build(c, s) -> EventRepository:
            repo = _FakeRepository(healthy=False)
            created.append(repo)
            return repo

        factory.register_backend("fake", build)
        with pytest.raises(StorageConnectionError):
            factory.create(StorageConfig(backend="fake"))
        # The just-built repository was closed so nothing leaks.
        assert created and created[0].closed is True

    def test_health_check_error_is_normalized_and_repo_closed(self):
        factory = StorageFactory()

        class _ExplodingRepo(_FakeRepository):
            def health_check(self) -> HealthStatus:
                raise RuntimeError("boom")

        created: list[_ExplodingRepo] = []

        def build(c, s) -> EventRepository:
            repo = _ExplodingRepo()
            created.append(repo)
            return repo

        factory.register_backend("fake", build)
        with pytest.raises(StorageConnectionError):
            factory.create(StorageConfig(backend="fake"))
        assert created[0].closed is True

    def test_domain_error_during_health_check_propagates(self):
        factory = StorageFactory()

        class _StorageErrRepo(_FakeRepository):
            def health_check(self) -> HealthStatus:
                raise MigrationError("bad schema")

        factory.register_backend("fake", lambda c, s: _StorageErrRepo())
        with pytest.raises(MigrationError):
            factory.create(StorageConfig(backend="fake"))

    def test_validation_can_be_disabled(self):
        factory = StorageFactory()
        # An unhealthy backend is returned as-is when validation is off.
        factory.register_backend("fake", lambda c, s: _FakeRepository(healthy=False))
        repo = factory.create(
            StorageConfig(backend="fake", validate_on_startup=False)
        )
        assert repo.health_check() is HealthStatus.UNAVAILABLE


# ──────────────────────────────────────────────────────────────
# Module-level convenience
# ──────────────────────────────────────────────────────────────
class TestBuildRepository:
    def test_build_repository_defaults_to_sqlite(self):
        repo = build_repository(StorageConfig.sqlite(":memory:"))
        try:
            assert isinstance(repo, EventRepository)
            assert repo.health_check() is HealthStatus.HEALTHY
        finally:
            repo.close()

    def test_build_repository_reuses_supplied_factory(self):
        factory = StorageFactory()
        factory.register_backend("fake", lambda c, s: _FakeRepository())
        repo = build_repository(
            StorageConfig(backend="fake", validate_on_startup=False),
            factory=factory,
        )
        assert isinstance(repo, _FakeRepository)
