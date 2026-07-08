"""
notifications/dispatcher.py
---------------------------
The delivery dispatcher and its execution runners.

:class:`DeliveryDispatcher` owns the retry model: it attempts delivery through a
provider up to the configured ceiling, applying exponential backoff between
attempts, recording every :class:`~notifications.domain.DeliveryAttempt` (with
its failure reason) into the :class:`~notifications.domain.Notification`
aggregate, persisting each transition through the
:class:`~notifications.ports.NotificationJournal`, and moving a notification to
the terminal ``DEAD_LETTER`` state once its retries are exhausted (the dead
letter queue is simply the set of dead-lettered rows).

Delivery must not block the synchronous EventBus dispatch thread (which also
drives the CV pipeline), so the engine submits work through a
:class:`DispatchRunner`. Two runners are provided: an
:class:`InlineDispatchRunner` (deterministic, used in tests) and a
:class:`ThreadedDispatchRunner` (a single background worker, used at runtime).
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from abc import ABC, abstractmethod
from collections.abc import Callable

from identity.ports.clock import Clock

from notifications.domain import (
    DeliveryAttempt,
    DeliveryStatus,
    Notification,
)
from notifications.config import RetryConfig
from notifications.errors import DeliveryError
from notifications.ports import NotificationJournal, NotificationProvider

logger = logging.getLogger(__name__)

#: A unit of deferred delivery work.
DispatchTask = Callable[[], None]


class DispatchRunner(ABC):
    """Runs deferred delivery work off (or on) the caller's thread."""

    @abstractmethod
    def submit(self, task: DispatchTask) -> None:
        """Schedule ``task`` for execution."""
        raise NotImplementedError

    def start(self) -> None:
        """Start the runner (no-op unless overridden)."""

    def stop(self) -> None:
        """Stop the runner and release resources (no-op unless overridden)."""


class InlineDispatchRunner(DispatchRunner):
    """Runs each task synchronously in the calling thread (deterministic)."""

    def submit(self, task: DispatchTask) -> None:
        task()


class ThreadedDispatchRunner(DispatchRunner):
    """
    Runs tasks on a single background worker thread.

    A single worker preserves per-notification ordering and keeps backoff sleeps
    off the EventBus thread. :meth:`stop` drains and joins the worker.
    """

    def __init__(self) -> None:
        self._queue: queue.Queue[DispatchTask | None] = queue.Queue()
        self._worker: threading.Thread | None = None
        self._lock = threading.Lock()

    def start(self) -> None:
        with self._lock:
            if self._worker is not None:
                return
            worker = threading.Thread(
                target=self._run, name="notification-dispatch", daemon=True
            )
            self._worker = worker
            worker.start()

    def _run(self) -> None:
        while True:
            task = self._queue.get()
            try:
                if task is None:
                    return
                task()
            except Exception:  # noqa: BLE001 - a worker must never die
                logger.exception("notification dispatch task failed")
            finally:
                self._queue.task_done()

    def submit(self, task: DispatchTask) -> None:
        self._queue.put(task)

    def stop(self) -> None:
        with self._lock:
            worker = self._worker
            if worker is None:
                return
            self._queue.put(None)
            worker.join()
            self._worker = None


class DeliveryDispatcher:
    """
    Delivers a notification through a provider with retry + dead-lettering.

    Args:
        retry: The exponential-backoff policy.
        clock: The time source stamped on attempts / transitions.
        journal: The transactional seam each state change is persisted through.
        sleep: The blocking sleep used between retries (injected so tests run
            instantly). Defaults to :func:`time.sleep`.
    """

    def __init__(
        self,
        *,
        retry: RetryConfig,
        clock: Clock,
        journal: NotificationJournal,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._retry = retry
        self._clock = clock
        self._journal = journal
        self._sleep = sleep

    def dispatch(
        self, notification: Notification, provider: NotificationProvider
    ) -> Notification:
        """
        Deliver ``notification`` through ``provider``, retrying on failure.

        Returns the final :class:`Notification` (``DELIVERED`` on success,
        ``DEAD_LETTER`` once retries are exhausted). Each transition is
        persisted through the journal as it happens.
        """
        message = notification.message()
        for attempt_number in range(1, self._retry.max_attempts + 1):
            try:
                detail = provider.deliver(message)
            except DeliveryError as exc:
                notification = self._record(
                    notification,
                    provider,
                    attempt_number,
                    DeliveryStatus.FAILURE,
                    str(exc),
                )
                if attempt_number >= self._retry.max_attempts:
                    now = self._clock.now()
                    notification = notification.mark_dead_letter(
                        str(exc), now=now
                    )
                    self._journal.save(notification)
                    logger.warning(
                        "notification %s dead-lettered after %d attempts: %s",
                        notification.notification_id,
                        attempt_number,
                        exc,
                    )
                    return notification
                notification = notification.mark_failed(
                    str(exc), now=self._clock.now()
                )
                self._journal.save(notification)
                self._sleep(self._retry.delay_before_retry(attempt_number))
                continue
            notification = self._record(
                notification,
                provider,
                attempt_number,
                DeliveryStatus.SUCCESS,
                detail,
            )
            notification = notification.mark_delivered(now=self._clock.now())
            self._journal.save(notification)
            return notification
        return notification  # pragma: no cover - loop always returns

    def _record(
        self,
        notification: Notification,
        provider: NotificationProvider,
        attempt_number: int,
        status: DeliveryStatus,
        detail: str,
    ) -> Notification:
        attempt = DeliveryAttempt(
            attempt_number=attempt_number,
            channel=provider.channel,
            provider_id=provider.provider_id,
            status=status,
            detail=detail,
            occurred_at=self._clock.now(),
        )
        updated = notification.with_attempt(attempt, now=self._clock.now())
        self._journal.save(updated)
        return updated


__all__ = [
    "DispatchTask",
    "DispatchRunner",
    "InlineDispatchRunner",
    "ThreadedDispatchRunner",
    "DeliveryDispatcher",
]
