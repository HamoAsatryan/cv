"""
tests/api/conftest.py
---------------------
Shared fixtures for the REST API test suite.

Every fixture wires a **real** platform (a real ``LocalEventBus`` + in-memory
``SQLiteEventRepository`` + the real Analytics / Dashboard / Business /
Recommendation subsystems) and adapts it with the real FastAPI app — no mocks.
The platform is injected into :func:`~api.factory.create_app`, so the test owns
its lifecycle while the app adopts it. Camera processing is simulated by
publishing the platform's concrete CV events onto its own bus.

Isolation: in-memory SQLite + immediate persistence (deterministic, no sleeps).
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from api.config import ApiSettings
from api.factory import create_app
from composition import (
    PlatformConfig,
    RetailIntelligencePlatform,
    SubsystemToggles,
)
from event_types import EntryEvent, PurchaseEvent
from storage import BridgeMode, StorageConfig


# ── Event helpers (simulate the camera pipeline) ────────────────────────────
def make_entry(track_id: int, *, zone: str = "cashier") -> EntryEvent:
    """A visitor-entry event carrying a zone and a heatmap position."""
    return EntryEvent(
        source="entrance_camera",
        payload={
            "track_id": track_id,
            "frame": track_id,
            "time_sec": float(track_id),
            "zone": zone,
            "x": 100.0 + track_id,
            "y": 200.0 + track_id,
        },
    )


def make_purchase(track_id: int, *, cashier_seconds: float = 6.0) -> PurchaseEvent:
    """A purchase event carrying a dwell-time value and a zone."""
    return PurchaseEvent(
        source="indoor_camera",
        payload={
            "track_id": track_id,
            "frame": track_id,
            "time_sec": float(track_id),
            "cashier_seconds": cashier_seconds,
            "zone": "cashier",
            "x": 300.0 + track_id,
            "y": 400.0 + track_id,
        },
    )


# ── Platform configurations ─────────────────────────────────────────────────
def full_config(*, realtime: bool = True) -> PlatformConfig:
    """A fully-enabled, deterministic in-memory platform config."""
    return PlatformConfig(
        toggles=SubsystemToggles(realtime=realtime),
        storage=StorageConfig.sqlite(":memory:"),
        bridge_mode=BridgeMode.IMMEDIATE,
    )


def minimal_config() -> PlatformConfig:
    """Storage + analytics only; dashboard/business/recommendation disabled."""
    return PlatformConfig(
        toggles=SubsystemToggles(
            storage=True,
            analytics=True,
            realtime=False,
            dashboard=False,
            business=False,
            recommendation=False,
        ),
        storage=StorageConfig.sqlite(":memory:"),
        bridge_mode=BridgeMode.IMMEDIATE,
    )


# ── Platform + client fixtures ──────────────────────────────────────────────
@pytest.fixture
def settings() -> ApiSettings:
    """Deterministic API settings (CORS off to keep responses lean)."""
    return ApiSettings(enable_cors=False)


@pytest.fixture
def platform() -> Iterator[RetailIntelligencePlatform]:
    """A fully-enabled, started, in-memory platform."""
    p = RetailIntelligencePlatform(full_config()).start()
    try:
        yield p
    finally:
        p.close()


@pytest.fixture
def fed_platform(
    platform: RetailIntelligencePlatform,
) -> RetailIntelligencePlatform:
    """A started platform pre-loaded with a congested store's worth of events."""
    for i in range(1, 11):
        platform.event_bus.publish(make_entry(i))
    for i in range(1, 4):
        platform.event_bus.publish(make_purchase(i))
    platform.storage.bridge.flush()
    return platform


@pytest.fixture
def client(
    platform: RetailIntelligencePlatform, settings: ApiSettings
) -> Iterator[TestClient]:
    """A TestClient over an empty (but fully wired) platform."""
    app = create_app(settings=settings, platform=platform)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def fed_client(
    fed_platform: RetailIntelligencePlatform, settings: ApiSettings
) -> Iterator[TestClient]:
    """A TestClient over a platform pre-loaded with events."""
    app = create_app(settings=settings, platform=fed_platform)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def minimal_client(settings: ApiSettings) -> Iterator[TestClient]:
    """A TestClient over a platform with dashboard/business/recs disabled."""
    p = RetailIntelligencePlatform(minimal_config()).start()
    app = create_app(settings=settings, platform=p)
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        p.close()
