"""
storage/factory.py
------------------
The storage composition layer (STORAGE_SYSTEM_DESIGN.md §4.5, §20, §21, §24.1).

This module is the single place that turns *configuration* into a wired,
ready-to-use storage stack, while every caller keeps depending only on the
``EventRepository`` abstraction (Dependency Inversion, §1, §5). Nothing here
leaks a concrete backend to the caller: :meth:`StorageFactory.create` returns an
``EventRepository``, never a ``SQLiteEventRepository``.

What it provides:

* :class:`StorageConfig` — a backend-neutral, immutable configuration model.
  ``backend`` selects the adapter by name; ``serializer`` selects the record
  codec; ``options`` carries backend-specific settings without the model
  needing to know any backend's fields (so a future PostgreSQL / ClickHouse /
  Redis / Kafka adapter requires *no change* to this model — Open/Closed).
* :class:`StorageFactory` — a registry-based factory. Backends and serializers
  are registered by name against builder callables; ``create`` looks the name
  up and constructs the abstraction. Adding a backend is *registering* a
  builder, never editing this file (§24.1). No module-level singletons: a
  factory instance owns its own registries (§5 "no hidden globals").
* SQLite is registered as the **default** backend, and JSON as the default
  serializer, out of the box.
* :func:`build_storage_stack` / :class:`StorageStack` — the composition-root
  dependency-injection entry point that wires an ``EventRepository`` to an
  ``EventBus`` through a :class:`~storage.bridge.persistence_bridge.PersistenceBridge`.
  This is the wiring the design defers to the composition root (§22); it lives
  here as an opt-in helper and never touches the Event System.

Error handling (§16): configuration problems raise :class:`ConfigurationError`
(a ``StorageError`` subclass, so callers still catch a single domain type);
startup validation surfaces backend liveness failures as the domain
``ConnectionError``. No caller of this module ever sees a raw driver exception.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any, Optional

from event import Event
from event_bus import EventBus

from storage.bridge.persistence_bridge import (
    BridgeMode,
    OnErrorCallback,
    PersistenceBridge,
)
from storage.ports.errors import ConnectionError as StorageConnectionError
from storage.ports.errors import StorageError
from storage.ports.event_repository import EventRepository, HealthStatus
from storage.serialization.json_serializer import JsonEventSerializer
from storage.serialization.serializer import EventSerializer
from storage.sqlite.sqlite_repository import SQLiteEventRepository

#: The backend selected when a :class:`StorageConfig` does not name one. SQLite
#: is the first (and, for this delivery, only) concrete backend (§6).
DEFAULT_BACKEND: str = "sqlite"

#: The serializer selected when a :class:`StorageConfig` does not name one. JSON
#: is the canonical serializer that reuses the domain ``Event`` codec (§11).
DEFAULT_SERIALIZER: str = "json"

#: Default database file used by the SQLite backend when ``path`` is omitted.
DEFAULT_SQLITE_PATH: str = "events.db"


class ConfigurationError(StorageError):
    """
    Invalid or unusable storage configuration (§16).

    Raised for a malformed :class:`StorageConfig`, an unknown backend or
    serializer name, or an invalid backend option. It is a ``StorageError`` so
    the composition root can catch every storage failure with one ``except``.
    """


# ── Configuration model ────────────────────────────────────────────────────
@dataclass(frozen=True, slots=True)
class StorageConfig:
    """
    Immutable, backend-neutral storage configuration (§4.5).

    The model deliberately knows nothing about any specific backend's fields:
    backend-specific settings live in the free-form ``options`` mapping, which a
    backend builder parses and validates. This is what lets a new backend slot
    in without ever editing this model (Open/Closed, §24.1).

    Attributes:
        backend: Name of the backend adapter to build (e.g. ``"sqlite"``).
            Defaults to :data:`DEFAULT_BACKEND`.
        serializer: Name of the event serializer to build (e.g. ``"json"``).
            Defaults to :data:`DEFAULT_SERIALIZER`.
        options: Backend-specific settings, translated by the backend's builder.
            For SQLite: ``path``, ``busy_timeout_ms``, ``max_retries``,
            ``retry_backoff_s``, ``foreign_keys`` (see :class:`SQLiteOptions`).
        validate_on_startup: When ``True`` (default), the factory probes the
            freshly built repository with ``health_check`` and refuses to return
            an unhealthy backend (§17 startup integrity/connectivity check).

    Raises:
        ConfigurationError: ``backend`` or ``serializer`` is not a non-empty
            string, or ``options`` is not a mapping.
    """

    backend: str = DEFAULT_BACKEND
    serializer: str = DEFAULT_SERIALIZER
    options: Mapping[str, Any] = field(default_factory=dict)
    validate_on_startup: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.backend, str) or not self.backend:
            raise ConfigurationError("backend must be a non-empty string")
        if not isinstance(self.serializer, str) or not self.serializer:
            raise ConfigurationError("serializer must be a non-empty string")
        if not isinstance(self.options, Mapping):
            raise ConfigurationError("options must be a mapping")
        # Defensively copy into a plain dict so the frozen config is not coupled
        # to a caller's mutable mapping.
        object.__setattr__(self, "options", dict(self.options))

    @classmethod
    def sqlite(
        cls,
        path: str = DEFAULT_SQLITE_PATH,
        *,
        serializer: str = DEFAULT_SERIALIZER,
        validate_on_startup: bool = True,
        **options: Any,
    ) -> "StorageConfig":
        """
        Build a SQLite ``StorageConfig`` with typed ergonomics.

        Args:
            path: Database file path, or ``":memory:"`` for an in-memory store.
            serializer: Serializer name (defaults to JSON).
            validate_on_startup: See :class:`StorageConfig`.
            **options: Extra SQLite options (``busy_timeout_ms``, ``max_retries``,
                ``retry_backoff_s``, ``foreign_keys``).
        """
        return cls(
            backend="sqlite",
            serializer=serializer,
            options={"path": path, **options},
            validate_on_startup=validate_on_startup,
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "StorageConfig":
        """
        Build a config from a plain mapping (e.g. parsed YAML/JSON, env config).

        Recognizes the keys ``backend``, ``serializer``, ``options`` and
        ``validate_on_startup``. This is the bridge between an external config
        file and the typed model, keeping parsing in one place.

        Raises:
            ConfigurationError: ``data`` is not a mapping, or a recognized key
                has the wrong type.
        """
        if not isinstance(data, Mapping):
            raise ConfigurationError("config data must be a mapping")
        options = data.get("options", {})
        if not isinstance(options, Mapping):
            raise ConfigurationError("options must be a mapping")
        return cls(
            backend=str(data.get("backend", DEFAULT_BACKEND)),
            serializer=str(data.get("serializer", DEFAULT_SERIALIZER)),
            options=dict(options),
            validate_on_startup=bool(data.get("validate_on_startup", True)),
        )


@dataclass(frozen=True, slots=True)
class SQLiteOptions:
    """
    Typed view of the SQLite backend's ``options`` (§6).

    Parsing lives here so the SQLite builder stays small and every option is
    validated in one place. Unknown keys are rejected to catch typos early
    rather than silently ignoring a misspelled setting.

    Attributes:
        path: Database file path, or ``":memory:"`` for an in-memory store.
        busy_timeout_ms: Driver wait on a locked database (§6).
        max_retries: Maximum retries for transient (lock/busy) failures (§16).
        retry_backoff_s: Base delay for exponential backoff between retries.
        foreign_keys: Whether to enable ``PRAGMA foreign_keys`` (§6).
    """

    path: str = DEFAULT_SQLITE_PATH
    busy_timeout_ms: int = 5000
    max_retries: int = 5
    retry_backoff_s: float = 0.05
    foreign_keys: bool = True

    _ALLOWED_KEYS = frozenset(
        {
            "path",
            "busy_timeout_ms",
            "max_retries",
            "retry_backoff_s",
            "foreign_keys",
        }
    )

    @classmethod
    def from_options(cls, options: Mapping[str, Any]) -> "SQLiteOptions":
        """
        Parse and validate a SQLite ``options`` mapping.

        Raises:
            ConfigurationError: An unknown key is present or a value cannot be
                coerced to its expected type.
        """
        unknown = set(options) - cls._ALLOWED_KEYS
        if unknown:
            raise ConfigurationError(
                "unknown sqlite option(s): " + ", ".join(sorted(unknown))
            )
        defaults = cls()
        return cls(
            path=str(options.get("path", defaults.path)),
            busy_timeout_ms=_as_int(
                options, "busy_timeout_ms", defaults.busy_timeout_ms
            ),
            max_retries=_as_int(options, "max_retries", defaults.max_retries),
            retry_backoff_s=_as_float(
                options, "retry_backoff_s", defaults.retry_backoff_s
            ),
            foreign_keys=_as_bool(
                options, "foreign_keys", defaults.foreign_keys
            ),
        )


def _as_int(options: Mapping[str, Any], key: str, default: int) -> int:
    if key not in options:
        return default
    try:
        return int(options[key])
    except (TypeError, ValueError) as exc:
        raise ConfigurationError(
            f"sqlite option {key!r} must be an integer: {exc}"
        ) from exc


def _as_float(options: Mapping[str, Any], key: str, default: float) -> float:
    if key not in options:
        return default
    try:
        return float(options[key])
    except (TypeError, ValueError) as exc:
        raise ConfigurationError(
            f"sqlite option {key!r} must be a number: {exc}"
        ) from exc


def _as_bool(options: Mapping[str, Any], key: str, default: bool) -> bool:
    if key not in options:
        return default
    value = options[key]
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes", "on"):
            return True
        if lowered in ("false", "0", "no", "off"):
            return False
    raise ConfigurationError(f"sqlite option {key!r} must be a boolean")


# ── Builder signatures ──────────────────────────────────────────────────────
#: A backend builder turns a config plus a ready serializer into a repository.
#: Registering one is the only step needed to add a backend (§24.1).
BackendBuilder = Callable[[StorageConfig, EventSerializer], EventRepository]

#: A serializer builder turns a config into an :class:`EventSerializer` (§24.2).
SerializerBuilder = Callable[[StorageConfig], EventSerializer]


def _build_json_serializer(config: StorageConfig) -> EventSerializer:
    """Default serializer builder: the canonical JSON serializer (§11)."""
    return JsonEventSerializer()


def _build_sqlite_repository(
    config: StorageConfig,
    serializer: EventSerializer,
) -> EventRepository:
    """
    Default backend builder: construct a :class:`SQLiteEventRepository` (§6).

    Backend-specific option parsing is delegated to :class:`SQLiteOptions`.
    A bad option value (e.g. a negative timeout) surfaces as
    :class:`ConfigurationError`; a genuine open/migration failure keeps its
    domain type (``ConnectionError`` / ``MigrationError``).
    """
    opts = SQLiteOptions.from_options(config.options)
    try:
        return SQLiteEventRepository(
            opts.path,
            serializer=serializer,
            busy_timeout_ms=opts.busy_timeout_ms,
            max_retries=opts.max_retries,
            retry_backoff_s=opts.retry_backoff_s,
            foreign_keys=opts.foreign_keys,
        )
    except ValueError as exc:
        raise ConfigurationError(f"invalid sqlite options: {exc}") from exc


# ── Factory ─────────────────────────────────────────────────────────────────
class StorageFactory:
    """
    Builds an ``EventRepository`` (and its serializer) from a config (§4.5).

    The factory keeps two name-keyed registries — one for backends, one for
    serializers — pre-populated with the built-in SQLite backend and JSON
    serializer. Callers select a backend by *name* in :class:`StorageConfig`;
    the factory returns the abstraction, so no caller depends on a concrete
    backend class (Dependency Inversion, §1, §5).

    Extensibility (Open/Closed, §24.1/§24.2): a new backend or serializer is
    added by calling :meth:`register_backend` / :meth:`register_serializer`
    with a builder callable — this class is never edited. Because each factory
    instance owns its registries, there are no hidden global singletons and
    tests (or multiple stores) can coexist.
    """

    def __init__(self) -> None:
        self._backends: dict[str, BackendBuilder] = {}
        self._serializers: dict[str, SerializerBuilder] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        self.register_serializer(DEFAULT_SERIALIZER, _build_json_serializer)
        self.register_backend(DEFAULT_BACKEND, _build_sqlite_repository)

    # ── Registration (extension points, §24.1/§24.2) ──────────────────────
    def register_backend(
        self,
        name: str,
        builder: BackendBuilder,
    ) -> "StorageFactory":
        """
        Register (or override) the builder for a backend ``name``.

        Returns ``self`` so registrations can be chained.

        Raises:
            ConfigurationError: ``name`` is not a non-empty string, or
                ``builder`` is not callable.
        """
        if not isinstance(name, str) or not name:
            raise ConfigurationError("backend name must be a non-empty string")
        if not callable(builder):
            raise ConfigurationError("backend builder must be callable")
        self._backends[name] = builder
        return self

    def register_serializer(
        self,
        name: str,
        builder: SerializerBuilder,
    ) -> "StorageFactory":
        """
        Register (or override) the builder for a serializer ``name``.

        Returns ``self`` so registrations can be chained.

        Raises:
            ConfigurationError: ``name`` is not a non-empty string, or
                ``builder`` is not callable.
        """
        if not isinstance(name, str) or not name:
            raise ConfigurationError(
                "serializer name must be a non-empty string"
            )
        if not callable(builder):
            raise ConfigurationError("serializer builder must be callable")
        self._serializers[name] = builder
        return self

    def available_backends(self) -> tuple[str, ...]:
        """Return the registered backend names, sorted."""
        return tuple(sorted(self._backends))

    def available_serializers(self) -> tuple[str, ...]:
        """Return the registered serializer names, sorted."""
        return tuple(sorted(self._serializers))

    # ── Construction ──────────────────────────────────────────────────────
    def create_serializer(self, config: StorageConfig) -> EventSerializer:
        """
        Build the ``EventSerializer`` named by ``config.serializer``.

        Raises:
            ConfigurationError: The serializer name is not registered, or its
                builder returned a non-``EventSerializer``.
        """
        builder = self._serializers.get(config.serializer)
        if builder is None:
            raise ConfigurationError(
                f"unknown serializer {config.serializer!r}; registered: "
                + ", ".join(self.available_serializers())
            )
        serializer = builder(config)
        if not isinstance(serializer, EventSerializer):
            raise ConfigurationError(
                f"serializer builder for {config.serializer!r} did not return "
                "an EventSerializer"
            )
        return serializer

    def create(self, config: Optional[StorageConfig] = None) -> EventRepository:
        """
        Build a fully-wired ``EventRepository`` from ``config`` (§4.5).

        The flow is: validate the config → build the serializer → look up the
        backend builder → construct the repository → optionally verify liveness
        with ``health_check`` (startup validation, §17). The returned object is
        the ``EventRepository`` abstraction; the concrete backend is an internal
        detail the caller never names.

        Args:
            config: The storage configuration. Defaults to an all-defaults
                :class:`StorageConfig` (the SQLite backend with a JSON
                serializer).

        Returns:
            A ready-to-use ``EventRepository``.

        Raises:
            ConfigurationError: The config is invalid, or names an unknown
                backend or serializer.
            ConnectionError: Startup validation failed (backend unreachable).
            StorageError: The backend failed to construct (e.g. a migration
                error), surfaced with its specific domain type.
        """
        config = config if config is not None else StorageConfig()
        if not isinstance(config, StorageConfig):
            raise ConfigurationError("config must be a StorageConfig")

        serializer = self.create_serializer(config)

        builder = self._backends.get(config.backend)
        if builder is None:
            raise ConfigurationError(
                f"unknown storage backend {config.backend!r}; registered: "
                + ", ".join(self.available_backends())
            )

        repository = builder(config, serializer)
        if not isinstance(repository, EventRepository):
            raise ConfigurationError(
                f"backend builder for {config.backend!r} did not return an "
                "EventRepository"
            )

        if config.validate_on_startup:
            self._validate_startup(repository, config.backend)
        return repository

    @staticmethod
    def _validate_startup(repository: EventRepository, backend: str) -> None:
        """
        Probe backend liveness and refuse to hand back an unhealthy store (§17).

        On any failure the just-built repository is closed (so no connection
        leaks) and the failure is re-raised as a domain ``ConnectionError``.
        """
        try:
            status = repository.health_check()
        except StorageError:
            repository.close()
            raise
        except Exception as exc:  # noqa: BLE001 - normalize to a domain error
            repository.close()
            raise StorageConnectionError(
                f"startup validation of backend {backend!r} failed: {exc}"
            ) from exc
        if status is not HealthStatus.HEALTHY:
            repository.close()
            raise StorageConnectionError(
                f"backend {backend!r} is not healthy at startup "
                f"(status={status.value})"
            )


# ── Composition-root wiring (dependency-injection entry point, §22) ─────────
@dataclass(frozen=True, slots=True)
class StorageStack:
    """
    A wired storage stack: an ``EventRepository`` and the ``PersistenceBridge``
    that feeds it from an ``EventBus`` (§22).

    This is what the composition root holds onto. Closing the stack closes the
    bridge first (draining and flushing every buffered event, §14/§17) and then
    the repository, in that order, so no successfully published event is lost.

    Attributes:
        repository: The backend repository (the abstraction).
        bridge: The bridge subscribing to the bus and persisting events.
    """

    repository: EventRepository
    bridge: PersistenceBridge

    def close(self) -> None:
        """Close the bridge (flush), then the repository. Idempotent."""
        try:
            self.bridge.close()
        finally:
            self.repository.close()

    def __enter__(self) -> "StorageStack":
        return self

    def __exit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        self.close()


def build_repository(
    config: Optional[StorageConfig] = None,
    *,
    factory: Optional[StorageFactory] = None,
) -> EventRepository:
    """
    Convenience: build a repository from ``config`` using a default factory.

    A thin wrapper over :meth:`StorageFactory.create` for the common case where
    no custom backend/serializer registration is needed. A ``factory`` may be
    supplied to reuse one with extra registrations.
    """
    factory = factory if factory is not None else StorageFactory()
    return factory.create(config)


def build_storage_stack(
    bus: EventBus,
    config: Optional[StorageConfig] = None,
    *,
    factory: Optional[StorageFactory] = None,
    event_types: Optional[Sequence[type[Event]]] = None,
    mode: BridgeMode = BridgeMode.BATCHED,
    batch_size: int = 100,
    flush_interval_s: float = 0.5,
    queue_maxsize: int = 10_000,
    on_error: Optional[OnErrorCallback] = None,
    start: bool = True,
) -> StorageStack:
    """
    Build a repository and attach it to ``bus`` via a ``PersistenceBridge`` (§22).

    This is the storage system's dependency-injection entry point for a
    composition root: one call builds the backend from ``config``, constructs
    the bridge, subscribes it to the bus (when ``start`` is ``True``) and hands
    back a :class:`StorageStack` for deterministic teardown. The Event System is
    never modified — the bridge attaches purely as an ordinary subscriber.

    If bridge construction fails, the just-built repository is closed so no
    resource leaks.

    Args:
        bus: The event bus the bridge subscribes to.
        config: Storage configuration (defaults to SQLite + JSON).
        factory: Factory to build the repository with (defaults to a fresh one).
        event_types: Concrete event types to subscribe to. Defaults to the
            platform's known CV event types (see the bridge).
        mode: Bridge write mode (batched by default).
        batch_size: Max events per flush in batched mode.
        flush_interval_s: Max seconds a buffered event waits before flushing.
        queue_maxsize: Bound on buffered events (backpressure); ``0`` = unbounded.
        on_error: Optional callback for events that ultimately fail to persist.
        start: Whether to start the bridge (subscribe to the bus) immediately.

    Returns:
        A :class:`StorageStack` bundling the repository and its bridge.

    Raises:
        ConfigurationError | ConnectionError | StorageError: As
            :meth:`StorageFactory.create`.
        ValueError | TypeError: Invalid bridge arguments.
    """
    factory = factory if factory is not None else StorageFactory()
    repository = factory.create(config)
    try:
        bridge = PersistenceBridge(
            bus,
            repository,
            event_types=event_types,
            mode=mode,
            batch_size=batch_size,
            flush_interval_s=flush_interval_s,
            queue_maxsize=queue_maxsize,
            on_error=on_error,
        )
        if start:
            bridge.start()
    except BaseException:
        repository.close()
        raise
    return StorageStack(repository=repository, bridge=bridge)


__all__ = [
    "DEFAULT_BACKEND",
    "DEFAULT_SERIALIZER",
    "DEFAULT_SQLITE_PATH",
    "ConfigurationError",
    "StorageConfig",
    "SQLiteOptions",
    "BackendBuilder",
    "SerializerBuilder",
    "StorageFactory",
    "StorageStack",
    "build_repository",
    "build_storage_stack",
]
