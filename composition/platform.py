"""
composition/platform.py
------------------------
The platform's **composition root** — the single place the whole system is
assembled (PLATFORM_ARCHITECTURE §4/§5 "Event / Data Flow"; the wiring the
Storage design defers to the composition root, STORAGE_SYSTEM_DESIGN.md §22).

:class:`RetailIntelligencePlatform` wires the seven subsystems into one running
application and owns their lifecycle end to end:

    Camera Processing → EventBus → Storage → Analytics
        → Dashboard / Business Rules → Recommendations

It obeys the composition-root discipline strictly:

* **Only public factory interfaces.** Every subsystem is built through its own
  published entry point — ``LocalEventBus``, ``build_storage_stack``,
  ``AnalyticsEngine``, ``build_dashboard``, ``build_rule_engine_from_analytics``,
  ``build_recommendation_engine`` — never by reaching into a concrete internal.
* **Centralised dependency injection.** Each subsystem's collaborators are
  supplied here and nowhere else; no subsystem constructs another. Dependencies
  flow inward: storage → analytics → (dashboard, business) → recommendation.
* **Sole lifecycle owner.** Startup constructs subsystems in dependency order;
  graceful shutdown tears them down in reverse, flushing buffered events and
  detaching bus subscribers, so nothing leaks and no published event is lost.
* **No domain work.** The root computes no analytics and evaluates no rule; it
  only constructs, injects, and — in :meth:`analyze` — *orchestrates* calls to
  the subsystems' public methods. It also duplicates none of the factories'
  wiring logic; it merely calls them.

Optional subsystems are toggled purely through :class:`~composition.config.\
PlatformConfig`; disabling one removes it from the graph with no code change.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from types import TracebackType
from typing import Optional, TypeVar

from analytics import AnalyticsEngine, AnalyticsWindow, RealtimeAnalytics
from business import RuleEngine, RuleEvaluation, build_rule_engine_from_analytics
from dashboard import Dashboard, DashboardSnapshot, build_dashboard
from event import Event
from event_bus import EventBus
from local_event_bus import LocalEventBus
from platform_events import BusinessRuleEvaluated, RecommendationReported
from recommendation import (
    RecommendationEngine,
    RecommendationReport,
    build_recommendation_engine,
)
from storage import EventRepository, StorageStack, build_storage_stack

from composition.config import PlatformConfig
from composition.errors import PlatformLifecycleError

logger = logging.getLogger(__name__)

_T = TypeVar("_T")


@dataclass(frozen=True, slots=True)
class PlatformAnalysis:
    """
    An immutable end-to-end result of one analysis pass over the live data.

    Bundles the reused value objects the enabled read-side subsystems produce
    for a single :class:`~analytics.AnalyticsWindow`, in pipeline order. Each
    field is present only when its subsystem is enabled; the composition root
    computes none of them itself — they are the subsystems' own outputs.

    Attributes:
        snapshot: The Dashboard's aggregated view, or ``None`` if the dashboard
            is disabled.
        evaluation: The Business Rule Engine's findings, or ``None`` if the
            business layer is disabled.
        report: The Recommendation Engine's actionable report, or ``None`` if
            recommendations are disabled.
    """

    snapshot: Optional[DashboardSnapshot]
    evaluation: Optional[RuleEvaluation]
    report: Optional[RecommendationReport]


class RetailIntelligencePlatform:
    """
    The composition root: constructs, injects, and owns every subsystem.

    Construction is cheap and side-effect-free; all wiring happens in
    :meth:`start`. The platform is a context manager, so the common shape is::

        with RetailIntelligencePlatform(config).start() as platform:
            platform.event_bus.publish(event)   # camera processing feeds in
            platform.storage.bridge.flush()      # ensure persisted
            result = platform.analyze()          # dashboard → rules → recs

    Args:
        config: The declarative composition (defaults to an all-defaults
            :class:`PlatformConfig`).
        event_bus: An event bus to wire onto. Defaults to a fresh in-process
            ``LocalEventBus`` the platform owns. Supplying one lets the camera
            pipelines share the exact bus the subsystems subscribe to.
    """

    def __init__(
        self,
        config: Optional[PlatformConfig] = None,
        *,
        event_bus: Optional[EventBus] = None,
    ) -> None:
        self._config = config if config is not None else PlatformConfig()
        self._external_bus = event_bus

        self._bus: Optional[EventBus] = None
        self._storage: Optional[StorageStack] = None
        self._analytics: Optional[AnalyticsEngine] = None
        self._realtime: Optional[RealtimeAnalytics] = None
        self._dashboard: Optional[Dashboard] = None
        self._rule_engine: Optional[RuleEngine] = None
        self._recommendation_engine: Optional[RecommendationEngine] = None

        self._lifecycle_lock = threading.Lock()
        self._started = False
        self._closed = False

    # ── Lifecycle ─────────────────────────────────────────────────────────
    def start(self) -> "RetailIntelligencePlatform":
        """
        Construct and wire every enabled subsystem, in dependency order.

        Idempotent: a second call while already running is a no-op. If any
        subsystem fails to construct, the partially-built graph is torn down
        (flushing and detaching whatever was already started) before the error
        propagates, so a failed startup never leaks resources.

        Returns ``self`` so it can be used inline.

        Raises:
            PlatformLifecycleError: The platform has already been closed.
            StorageError | AnalyticsError | ...: A subsystem's own construction
                failure, surfaced with its domain type.
        """
        with self._lifecycle_lock:
            if self._closed:
                raise PlatformLifecycleError(
                    "platform is closed and cannot be restarted"
                )
            if self._started:
                return self

            toggles = self._config.toggles
            # The event bus is the backbone every subsystem attaches to, so it
            # is always present. It is owned here unless one was injected.
            self._bus = (
                self._external_bus
                if self._external_bus is not None
                else LocalEventBus()
            )
            try:
                self._wire(self._bus)
                self._started = True
                logger.info(
                    "platform started (storage=%s analytics=%s realtime=%s "
                    "dashboard=%s business=%s recommendation=%s)",
                    toggles.storage,
                    toggles.analytics,
                    toggles.realtime,
                    toggles.dashboard,
                    toggles.business,
                    toggles.recommendation,
                )
            except BaseException:
                # Roll back any partial startup before re-raising.
                self._teardown()
                raise
            return self

    def _wire(self, bus: EventBus) -> None:
        """
        Build each enabled subsystem through its public factory only.

        This runs *during* startup, before the running guard is armed, so it
        references the freshly-built objects directly rather than through the
        running-guarded public accessors. The configuration's dependency graph
        (validated in :class:`~composition.config.PlatformConfig`) guarantees a
        subsystem's inputs are present whenever it is enabled.
        """
        cfg = self._config
        toggles = cfg.toggles

        # Storage: repository + persistence bridge subscribed to the bus.
        if toggles.storage:
            self._storage = build_storage_stack(
                bus,
                cfg.storage,
                mode=cfg.bridge_mode,
                batch_size=cfg.bridge_batch_size,
                flush_interval_s=cfg.bridge_flush_interval_s,
                start=True,
            )

        # Analytics: reads exclusively through the repository abstraction.
        if toggles.analytics:
            assert self._storage is not None  # guaranteed by the dependency graph
            self._analytics = AnalyticsEngine(self._storage.repository)

        # Realtime analytics: an extra analytics reader attached to the bus.
        if toggles.realtime:
            assert self._analytics is not None
            realtime = self._analytics.realtime(bus, start=True)
            if cfg.realtime_bootstrap:
                realtime.bootstrap()
            self._realtime = realtime

        # Dashboard: aggregates the analytics reports (no storage access).
        if toggles.dashboard:
            assert self._analytics is not None
            self._dashboard = build_dashboard(
                self._analytics,
                realtime=self._realtime,
                config=cfg.dashboard,
            )

        # Business rules: evaluate over the same analytics readers.
        if toggles.business:
            assert self._analytics is not None
            self._rule_engine = build_rule_engine_from_analytics(
                self._analytics,
                realtime=self._realtime,
                config=cfg.rules,
            )

        # Recommendations: transform the rule evaluation (built standalone).
        if toggles.recommendation:
            self._recommendation_engine = build_recommendation_engine(
                cfg.recommendations
            )

    def close(self) -> None:
        """
        Gracefully shut down every subsystem, in reverse dependency order.

        Idempotent and safe to call more than once. The realtime reader is
        detached from the bus first, then the storage stack is closed (which
        drains and flushes the persistence bridge before closing the
        repository), so no successfully published event is lost. The read-only
        engines (dashboard, rules, recommendations) hold no resources and simply
        drop out of scope.
        """
        with self._lifecycle_lock:
            if self._closed:
                return
            self._teardown()
            self._closed = True
            self._started = False
            logger.info("platform stopped")

    def _teardown(self) -> None:
        """Close owned resources in reverse order; never raise mid-teardown."""
        # Realtime first: detach the live subscriber before storage stops.
        realtime = self._realtime
        if realtime is not None:
            try:
                realtime.close()
            except Exception:  # noqa: BLE001 - teardown must not raise
                logger.exception("error closing realtime analytics")

        # Storage last: flush the bridge and close the repository.
        storage = self._storage
        if storage is not None:
            try:
                storage.close()
            except Exception:  # noqa: BLE001 - teardown must not raise
                logger.exception("error closing storage stack")

        self._recommendation_engine = None
        self._rule_engine = None
        self._dashboard = None
        self._realtime = None
        self._analytics = None
        self._storage = None
        self._bus = None

    def __enter__(self) -> "RetailIntelligencePlatform":
        return self.start()

    def __exit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        self.close()

    # ── Orchestration (public methods only; no domain work) ───────────────
    def analyze(
        self, window: AnalyticsWindow | None = None
    ) -> PlatformAnalysis:
        """
        Run one read-side pass across the enabled subsystems and bundle it.

        This is pure *orchestration*: it calls each enabled subsystem's public
        method — the dashboard's :meth:`~dashboard.Dashboard.snapshot`, the rule
        engine's :meth:`~business.RuleEngine.evaluate`, and the recommendation
        engine's :meth:`~recommendation.RecommendationEngine.recommend` — and
        feeds one's output to the next. It computes no metric and evaluates no
        rule itself; the returned :class:`PlatformAnalysis` holds the
        subsystems' own value objects, reused verbatim.

        Args:
            window: The :class:`~analytics.AnalyticsWindow` every subsystem is
                evaluated over. ``None`` (the default) means all data.

        Returns:
            A :class:`PlatformAnalysis` with each enabled subsystem's output.

        Raises:
            PlatformLifecycleError: The platform is not running.
        """
        self._ensure_running()

        snapshot: Optional[DashboardSnapshot] = None
        if self._dashboard is not None:
            snapshot = self._dashboard.snapshot(window)

        evaluation: Optional[RuleEvaluation] = None
        if self._rule_engine is not None:
            evaluation = self._rule_engine.evaluate(window)
            # Additive: announce the completed evaluation on the bus so the
            # notification platform (and any other subscriber) can react to it.
            self._publish_event(
                BusinessRuleEvaluated(
                    evaluation=evaluation, source="composition:analyze"
                )
            )

        report: Optional[RecommendationReport] = None
        if self._recommendation_engine is not None and evaluation is not None:
            report = self._recommendation_engine.recommend(
                evaluation, snapshot=snapshot
            )
            self._publish_event(
                RecommendationReported(
                    report=report, source="composition:analyze"
                )
            )

        return PlatformAnalysis(
            snapshot=snapshot, evaluation=evaluation, report=report
        )

    def _publish_event(self, event: Event) -> None:
        """
        Publish a higher-level platform ``event`` onto the shared bus.

        Best-effort and side-effect-free for the analysis itself: the bus
        isolates subscriber failures, and a missing bus (before start) is simply
        skipped, so announcing an event never changes what :meth:`analyze`
        returns.
        """
        bus = self._bus
        if bus is None:
            return
        try:
            bus.publish(event)
        except Exception:  # noqa: BLE001 - publication must not break analysis
            logger.exception("failed to publish %s", event.event_type)

    # ── Introspection ─────────────────────────────────────────────────────
    @property
    def config(self) -> PlatformConfig:
        """The configuration this platform was composed from."""
        return self._config

    @property
    def is_running(self) -> bool:
        """Whether the platform is started and not yet closed."""
        return self._started and not self._closed

    # ── Subsystem accessors (return the public abstractions) ──────────────
    @property
    def event_bus(self) -> EventBus:
        """The shared event bus every subsystem is wired to."""
        return self._require_started("event bus", self._bus)

    @property
    def storage(self) -> StorageStack:
        """The wired storage stack (repository + persistence bridge)."""
        return self._require_started("storage", self._storage)

    @property
    def repository(self) -> EventRepository:
        """The event repository the platform persists to and reads from."""
        return self._require_repository()

    @property
    def analytics(self) -> AnalyticsEngine:
        """The Analytics Engine façade over the repository."""
        return self._require_analytics()

    @property
    def realtime(self) -> RealtimeAnalytics:
        """The live realtime-analytics reader attached to the bus."""
        return self._require_started("realtime", self._realtime)

    @property
    def dashboard(self) -> Dashboard:
        """The Dashboard aggregator (the abstraction)."""
        return self._require_started("dashboard", self._dashboard)

    @property
    def rule_engine(self) -> RuleEngine:
        """The Business Rule Engine (the abstraction)."""
        return self._require_started("business", self._rule_engine)

    @property
    def recommendation_engine(self) -> RecommendationEngine:
        """The Recommendation Engine (the abstraction)."""
        return self._require_started(
            "recommendation", self._recommendation_engine
        )

    # ── Guards ────────────────────────────────────────────────────────────
    def _ensure_running(self) -> None:
        if self._closed:
            raise PlatformLifecycleError("platform is closed")
        if not self._started:
            raise PlatformLifecycleError("platform is not started")

    def _require_started(self, name: str, value: Optional[_T]) -> _T:
        self._ensure_running()
        if value is None:
            raise PlatformLifecycleError(
                f"the {name!r} subsystem is disabled in this platform's "
                "configuration"
            )
        return value

    def _require_repository(self) -> EventRepository:
        return self._require_started("storage", self._storage).repository

    def _require_analytics(self) -> AnalyticsEngine:
        return self._require_started("analytics", self._analytics)


def build_platform(
    config: Optional[PlatformConfig] = None,
    *,
    event_bus: Optional[EventBus] = None,
    start: bool = False,
) -> RetailIntelligencePlatform:
    """
    Convenience: construct a :class:`RetailIntelligencePlatform`.

    Args:
        config: The composition to build (defaults to all-defaults).
        event_bus: An event bus to wire onto (defaults to an owned
            ``LocalEventBus``).
        start: When ``True``, start the platform before returning it.

    Returns:
        The platform, started when ``start`` is ``True``.
    """
    platform = RetailIntelligencePlatform(config, event_bus=event_bus)
    if start:
        platform.start()
    return platform


__all__ = [
    "RetailIntelligencePlatform",
    "PlatformAnalysis",
    "build_platform",
]
