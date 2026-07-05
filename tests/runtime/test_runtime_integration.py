"""
tests/runtime/test_integration.py
---------------------------------
End-to-end integration tests for the live platform.

They exercise the runtime flow the milestone specifies — camera → processing job
→ frame source → pipeline → EventBus → storage → analytics — on the one shared
bus the runtime wires:

* a real ``offline_batch`` processing job runs the placeholder pipeline to
  completion and publishes its events onto the shared bus;
* concrete CV events published onto that same bus are persisted by the analytics
  stack's storage bridge and are then visible to storage/analytics.

No mocks and no OpenCV: the placeholder pipeline is deterministic and finite.
"""

from __future__ import annotations

from event import Event
from event_types import EntryEvent, PurchaseEvent
from processing.api.container import ProcessingContainer
from processing.domain import ProcessingProfile, ProcessingState
from processing.pipeline import PLACEHOLDER_EVENT_TYPE
from processing.sources import DEFAULT_BATCH_FRAMES
from runtime.platform_runtime import PlatformRuntime
from storage import EventQuery

from tests.runtime.conftest import seed_camera_job, wait_until


def _make_entry(track_id: int) -> EntryEvent:
    """A visitor-entry CV event (the kind a real pipeline would emit)."""
    return EntryEvent(
        source="entrance_camera",
        payload={
            "track_id": track_id,
            "frame": track_id,
            "time_sec": float(track_id),
            "zone": "entrance",
            "x": 10.0 + track_id,
            "y": 20.0 + track_id,
        },
    )


def _make_purchase(track_id: int) -> PurchaseEvent:
    """A purchase CV event carrying a dwell value and a zone."""
    return PurchaseEvent(
        source="cashier_camera",
        payload={
            "track_id": track_id,
            "frame": track_id,
            "time_sec": float(track_id),
            "cashier_seconds": 6.0,
            "zone": "cashier",
            "x": 30.0 + track_id,
            "y": 40.0 + track_id,
        },
    )


def test_cv_events_flow_through_shared_bus_to_storage(
    runtime: PlatformRuntime,
) -> None:
    """Events published on the shared bus are persisted by the storage bridge."""
    for i in range(1, 6):
        runtime.event_bus.publish(_make_entry(i))
    for i in range(1, 3):
        runtime.event_bus.publish(_make_purchase(i))
    runtime.platform.storage.bridge.flush()

    total = runtime.platform.storage.repository.count(EventQuery())
    assert total == 7
    entries = runtime.platform.storage.repository.count(
        EventQuery(event_types=("entry",))
    )
    assert entries == 5


def test_batch_job_runs_pipeline_to_completion(
    runtime: PlatformRuntime, container: ProcessingContainer
) -> None:
    """A finite job drives the placeholder pipeline and publishes to the bus."""
    published: list[Event] = []
    runtime.event_bus.subscribe(Event, published.append)

    _, job_id = seed_camera_job(container, profile=ProcessingProfile.offline_batch())
    assert job_id is not None

    runtime.processing_supervisor.start_job(job_id)

    engine = runtime.processing_container.engine
    assert wait_until(
        lambda: (session := engine.status(job_id)) is not None
        and session.state is ProcessingState.COMPLETED
    )

    session = engine.status(job_id)
    assert session is not None
    assert session.events_published == DEFAULT_BATCH_FRAMES

    placeholder = [
        event for event in published if event.event_type == PLACEHOLDER_EVENT_TYPE
    ]
    assert len(placeholder) == DEFAULT_BATCH_FRAMES


def test_status_reflects_a_live_continuous_job(
    runtime: PlatformRuntime, container: ProcessingContainer
) -> None:
    """A started continuous job is reported as running in the status snapshot."""
    _, job_id = seed_camera_job(container, profile=ProcessingProfile.realtime())
    assert job_id is not None

    runtime.processing_supervisor.start_job(job_id)
    assert wait_until(lambda: runtime.processing_supervisor.running_job_ids() == [job_id])

    status = runtime.status()
    assert status.jobs_total == 1
    assert status.jobs_running == 1
    assert status.cameras_total == 1

    runtime.processing_supervisor.stop_job(job_id)
    assert wait_until(lambda: runtime.processing_supervisor.running_job_ids() == [])
