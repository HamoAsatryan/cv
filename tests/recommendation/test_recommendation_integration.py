"""
tests/recommendation/test_integration.py
------------------------------------------
Integration tests for the Recommendation Engine against the *real* Business
Logic Layer, which in turn reads through the *real* Analytics Engine over a
*real* ``SQLiteEventRepository`` (no mocks).

These prove the composition-root scenario the architecture intends: events are
persisted by the Storage System, the Analytics Engine derives metrics over them,
the Business Logic Layer evaluates its pluggable rules into a ``RuleEvaluation``,
and the Recommendation Engine transforms that evaluation into actionable
recommendations — depending only on the Business Logic abstraction (the reused
``RuleEvaluation``) and, optionally, the Dashboard abstraction (a reused
``DashboardSnapshot``) for presentation context. The Recommendation Engine has no
knowledge of SQLite, SQL, the repository, or the analytics readers.

Isolation: in-memory SQLite; deterministic and CI-friendly.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pytest

from analytics import AnalyticsEngine, AnalyticsWindow
from business import build_rule_engine_from_analytics
from dashboard import build_dashboard
from event import Event
from recommendation import (
    RecommendationCategory,
    build_recommendation_engine,
)
from storage import EventQuery, SQLiteEventRepository

GEN_AT = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


def _event(
    *,
    event_type: str = "entry",
    source: str = "entrance_camera",
    zone: Any = None,
    visitor: int = 1,
    cashier_seconds: Any = None,
) -> Event:
    payload: dict[str, Any] = {"track_id": visitor, "frame": 1, "time_sec": 1.0}
    if zone is not None:
        payload["zone"] = zone
    if cashier_seconds is None and event_type == "purchase":
        cashier_seconds = 5.0
    if cashier_seconds is not None:
        payload["cashier_seconds"] = cashier_seconds
    return Event(event_type=event_type, source=source, payload=payload)


@pytest.fixture
def repo():
    repository = SQLiteEventRepository(":memory:")
    try:
        yield repository
    finally:
        repository.close()


def _fixed_clock() -> datetime:
    return GEN_AT


def _congested_store(repo: SQLiteEventRepository) -> None:
    # Ten distinct visitors all funnelled through the cashier zone: this triggers
    # queue congestion + zone overload (one busy zone) and low conversion (no
    # purchases against a large visitor sample).
    repo.save_many(
        [
            _event(event_type="entry", zone="cashier", visitor=i)
            for i in range(1, 11)
        ]
    )


class TestEndToEnd:
    def test_congestion_produces_expected_recommendations(
        self, repo: SQLiteEventRepository
    ) -> None:
        _congested_store(repo)

        # Real Business Logic layer over the real Analytics Engine.
        analytics = AnalyticsEngine(repo)
        rule_engine = build_rule_engine_from_analytics(analytics)
        evaluation = rule_engine.evaluate(AnalyticsWindow())
        assert evaluation.is_triggered

        rec_engine = build_recommendation_engine(clock=_fixed_clock)
        report = rec_engine.recommend(evaluation)

        assert not report.is_empty
        categories = {rec.category for rec in report.recommendations}
        assert RecommendationCategory.CHECKOUT in categories
        assert RecommendationCategory.STAFFING in categories
        assert RecommendationCategory.CONVERSION in categories

        ids = {rec.recommendation_id for rec in report.recommendations}
        assert "open_additional_checkout:cashier" in ids
        assert "increase_staffing:cashier" in ids
        assert "improve_conversion" in ids

    def test_recommendations_only_cite_evaluated_rules(
        self, repo: SQLiteEventRepository
    ) -> None:
        # Reuse, not duplication: every supporting rule id must come from the
        # evaluation the Business Logic layer actually produced.
        _congested_store(repo)
        analytics = AnalyticsEngine(repo)
        evaluation = build_rule_engine_from_analytics(analytics).evaluate()
        evaluated_rule_ids = {result.rule_id for result in evaluation.results}

        report = build_recommendation_engine(clock=_fixed_clock).recommend(
            evaluation
        )
        for rec in report.recommendations:
            assert set(rec.supporting_rule_ids).issubset(evaluated_rule_ids)

    def test_increase_staffing_merges_queue_and_overload(
        self, repo: SQLiteEventRepository
    ) -> None:
        _congested_store(repo)
        analytics = AnalyticsEngine(repo)
        evaluation = build_rule_engine_from_analytics(analytics).evaluate()

        report = build_recommendation_engine(clock=_fixed_clock).recommend(
            evaluation
        )
        staffing = report.supporting_rule("queue_congestion")
        # The cashier staffing recommendation is supported by both the queue and
        # zone-overload findings.
        cashier = next(
            r for r in staffing if r.recommendation_id == "increase_staffing:cashier"
        )
        assert "queue_congestion" in cashier.supporting_rule_ids
        assert "zone_overload" in cashier.supporting_rule_ids

    def test_empty_store_yields_no_recommendations(
        self, repo: SQLiteEventRepository
    ) -> None:
        analytics = AnalyticsEngine(repo)
        evaluation = build_rule_engine_from_analytics(analytics).evaluate()
        report = build_recommendation_engine(clock=_fixed_clock).recommend(
            evaluation
        )
        assert report.is_empty

    def test_recommend_does_not_mutate_store(
        self, repo: SQLiteEventRepository
    ) -> None:
        _congested_store(repo)
        before = repo.count(EventQuery())
        analytics = AnalyticsEngine(repo)
        evaluation = build_rule_engine_from_analytics(analytics).evaluate()
        build_recommendation_engine(clock=_fixed_clock).recommend(evaluation)
        assert repo.count(EventQuery()) == before


class TestWithDashboardSnapshot:
    def test_snapshot_enriches_conversion_recommendation(
        self, repo: SQLiteEventRepository
    ) -> None:
        _congested_store(repo)
        analytics = AnalyticsEngine(repo)
        evaluation = build_rule_engine_from_analytics(analytics).evaluate()

        # Reuse a real DashboardSnapshot for presentation context.
        dashboard = build_dashboard(analytics)
        snapshot = dashboard.snapshot(AnalyticsWindow())

        report = build_recommendation_engine(clock=_fixed_clock).recommend(
            evaluation, snapshot=snapshot
        )
        conversion = next(
            r
            for r in report.recommendations
            if r.recommendation_id == "improve_conversion"
        )
        assert "store_conversion_rate" in conversion.metadata_map
        assert "store_visitors" in conversion.metadata_map
        assert conversion.metadata_map["store_visitors"] == "10"
