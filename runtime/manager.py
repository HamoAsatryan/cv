"""
runtime/manager.py
------------------
:class:`RuntimeManager` — the Runtime layer's automatic dependency wiring.

The manager is the single place the two composition roots of the platform are
assembled onto **one shared event bus** and started in dependency order:

    ┌─ ProcessingContainer (identity · organizations · projects · cameras ·
    │      processing engine)  ── publishes ──▶ ┐
    │                                           │
    shared EventBus  ◀──────────────────────────┘
    │                                           │
    └─ RetailIntelligencePlatform (storage · analytics · dashboard · business ·
           recommendation)  ── subscribes (storage bridge) ──▶ persists & reads

It obeys the composition-root discipline strictly: it constructs **nothing**
itself and duplicates **no** wiring. It calls only the published factories —
:func:`~processing.api.container.build_processing_container` (which itself wires
identity, organizations, projects, cameras and the processing engine) and
:func:`~composition.build_platform` — and hands them the exact same
:class:`~event_bus.EventBus` so the CV pipelines feed the analytics stack live.

It is a single-use object (like the subsystems it owns): once :meth:`close` has
run it cannot be restarted. Higher-level restart is provided by
:class:`~runtime.platform_runtime.PlatformRuntime`, which simply builds a fresh
manager.
"""

from __future__ import annotations

import logging
import threading
from typing import Optional, TypeVar

from composition import RetailIntelligencePlatform, build_platform
from event_bus import EventBus
from local_event_bus import LocalEventBus
from processing.api.container import ProcessingContainer, build_processing_container

from runtime.config import RuntimeConfig
from runtime.errors import RuntimeLifecycleError, RuntimeStartupError

logger = logging.getLogger(__name__)

_T = TypeVar("_T")


class RuntimeManager:
    """
    Wires and owns the composed subsystems on one shared event bus.

    Args:
        config: The declarative composition to build.
        event_bus: An event bus to wire both composition roots onto. Defaults to
            a fresh in-process :class:`~local_event_bus.LocalEventBus` the
            manager owns. Ignored when ``processing_container`` is supplied (its
            bus is used instead).
        processing_container: An already-built processing container to adopt.
            When supplied, the manager uses its shared bus and **does not** close
            it on teardown — the caller owns its lifecycle. This is what lets the
            identity/tenancy database survive across runtime restarts (the REST
            control plane relies on it). When ``None`` (the default) the manager
            builds and owns its own container.
    """

    def __init__(
        self,
        config: RuntimeConfig,
        *,
        event_bus: Optional[EventBus] = None,
        processing_container: Optional[ProcessingContainer] = None,
    ) -> None:
        self._config = config
        self._external_bus = event_bus
        self._external_processing = processing_container
        self._owns_processing = processing_container is None

        self._bus: Optional[EventBus] = None
        self._processing: Optional[ProcessingContainer] = None
        self._platform: Optional[RetailIntelligencePlatform] = None

        self._lock = threading.Lock()
        self._started = False
        self._closed = False

    # ── Lifecycle ─────────────────────────────────────────────────────────
    def start(self) -> "RuntimeManager":
        """
        Build and start every subsystem, in dependency order, on one bus.

        Idempotent: a second call while already running is a no-op. If any
        subsystem fails to compose, whatever was already built is torn down
        before the failure is re-raised as a :class:`RuntimeStartupError`, so a
        failed startup never leaks resources.

        Returns ``self`` so it can be used inline.

        Raises:
            RuntimeLifecycleError: The manager has already been closed.
            RuntimeStartupError: A subsystem failed to compose or start.
        """
        with self._lock:
            if self._closed:
                raise RuntimeLifecycleError(
                    "runtime manager is closed and cannot be restarted"
                )
            if self._started:
                return self

            try:
                if self._external_processing is not None:
                    # Adopt the caller's container and share its bus.
                    self._processing = self._external_processing
                    bus: EventBus = self._external_processing.event_bus
                else:
                    bus = (
                        self._external_bus
                        if self._external_bus is not None
                        else LocalEventBus()
                    )
                    # Identity / tenancy / cameras / processing engine, sharing
                    # the bus so every processing job publishes onto it. The
                    # engine automatically runs the real CV pipeline when its
                    # dependency stack is installed (see ``use_cv_pipeline``).
                    self._processing = build_processing_container(
                        self._config.identity,
                        event_bus=bus,
                        create_schema=self._config.create_schema,
                        use_cv=self._config.use_cv_pipeline,
                    )
                # Analytics stack (storage bridge subscribes to the same bus).
                self._platform = build_platform(
                    self._config.platform, event_bus=bus, start=True
                )
            except BaseException as exc:
                self._teardown()
                self._bus = None
                if isinstance(exc, Exception):
                    raise RuntimeStartupError(
                        "failed to compose the platform runtime"
                    ) from exc
                raise

            self._bus = bus
            self._started = True
            logger.info("runtime manager started")
            return self

    def close(self) -> None:
        """
        Gracefully tear down every owned subsystem, in reverse dependency order.

        Idempotent and safe to call more than once. The analytics platform is
        closed first — flushing the storage bridge and closing the event
        repository so no published event is lost — and the processing container
        last, which stops every live run and disposes the identity database's
        connection pool.
        """
        with self._lock:
            if self._closed:
                return
            self._teardown()
            self._bus = None
            self._closed = True
            self._started = False
            logger.info("runtime manager stopped")

    def _teardown(self) -> None:
        """Close owned subsystems in reverse order; never raise mid-teardown."""
        platform = self._platform
        if platform is not None:
            try:
                platform.close()
            except Exception:  # noqa: BLE001 - teardown must not raise
                logger.exception("error closing analytics platform")
        processing = self._processing
        if processing is not None and self._owns_processing:
            try:
                processing.close()
            except Exception:  # noqa: BLE001 - teardown must not raise
                logger.exception("error closing processing container")
        self._platform = None
        self._processing = None

    # ── Introspection / accessors ─────────────────────────────────────────
    @property
    def config(self) -> RuntimeConfig:
        """The configuration this manager was composed from."""
        return self._config

    @property
    def is_running(self) -> bool:
        """Whether the manager is started and not yet closed."""
        return self._started and not self._closed

    @property
    def event_bus(self) -> EventBus:
        """The shared event bus every subsystem is wired to."""
        return self._require("event bus", self._bus)

    @property
    def platform(self) -> RetailIntelligencePlatform:
        """The wired analytics platform (the composition root)."""
        return self._require("analytics platform", self._platform)

    @property
    def processing(self) -> ProcessingContainer:
        """The wired processing container (identity/tenancy/cameras/engine)."""
        return self._require("processing container", self._processing)

    # ── Guards ────────────────────────────────────────────────────────────
    def _require(self, name: str, value: Optional[_T]) -> _T:
        if self._closed:
            raise RuntimeLifecycleError("runtime manager is closed")
        if not self._started or value is None:
            raise RuntimeLifecycleError("runtime manager is not started")
        return value


__all__ = ["RuntimeManager"]
