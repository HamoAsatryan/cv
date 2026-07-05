"""
Unit tests for :class:`ProviderRecommendationEngine`.

Covers deterministic provider order, executed / skipped tracking, per-provider
enable / disable, unknown-provider errors, ``requires_snapshot`` skipping,
provider-failure translation to a domain error, input validation, clock
injection, and thread safety.
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone

import pytest

from business import Severity
from business.rules.low_conversion import RULE_ID as LOW_CONVERSION_RULE_ID
from business.rules.queue_congestion import RULE_ID as QUEUE_CONGESTION_RULE_ID
from business.rules.suspicious_activity import (
    RULE_ID as SUSPICIOUS_ACTIVITY_RULE_ID,
)
from recommendation import (
    ProviderMetadata,
    ProviderRecommendationEngine,
    Recommendation,
    RecommendationCategory,
    RecommendationConfigurationError,
    RecommendationContext,
    RecommendationGenerationError,
    RecommendationProvider,
    build_recommendation_engine,
)

GEN_AT = datetime(2026, 1, 1, 12, 0, 5, tzinfo=timezone.utc)


def _fixed_clock() -> datetime:
    return GEN_AT


class _StubProvider(RecommendationProvider):
    """A provider that emits one recommendation with a fixed id."""

    def __init__(
        self,
        provider_id: str,
        *,
        priority: int = 10,
        enabled: bool = True,
        requires_snapshot: bool = False,
        emit: bool = True,
    ) -> None:
        self._meta = ProviderMetadata(
            provider_id=provider_id,
            title=provider_id,
            category=RecommendationCategory.CUSTOM,
            default_severity=Severity.INFO,
            priority=priority,
            confidence=0.5,
            enabled=enabled,
        )
        self._requires_snapshot = requires_snapshot
        self._emit = emit

    @property
    def metadata(self) -> ProviderMetadata:
        return self._meta

    @property
    def requires_snapshot(self) -> bool:
        return self._requires_snapshot

    def recommend(
        self, context: RecommendationContext
    ) -> tuple[Recommendation, ...]:
        if not self._emit:
            return ()
        return (
            self.recommendation(
                context,
                recommendation_id=self._meta.provider_id,
                title="t",
                description="d",
                rationale="r",
                supporting_rule_ids=(),
            ),
        )


class _BoomProvider(RecommendationProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            provider_id="boom",
            title="boom",
            category=RecommendationCategory.CUSTOM,
            default_severity=Severity.INFO,
            priority=1,
            confidence=0.5,
        )

    def recommend(
        self, context: RecommendationContext
    ) -> tuple[Recommendation, ...]:
        raise RuntimeError("kaboom")


class TestConstruction:
    def test_duplicate_provider_id_rejected(self):
        with pytest.raises(RecommendationConfigurationError):
            ProviderRecommendationEngine(
                [_StubProvider("dup"), _StubProvider("dup")]
            )

    def test_non_provider_rejected(self):
        with pytest.raises(RecommendationConfigurationError):
            ProviderRecommendationEngine([object()])  # type: ignore[list-item]


class TestRecommend:
    def test_deterministic_order_preserved(self, make_evaluation):
        engine = ProviderRecommendationEngine(
            [_StubProvider("a"), _StubProvider("b"), _StubProvider("c")],
            clock=_fixed_clock,
        )
        report = engine.recommend(make_evaluation([]))
        assert [r.recommendation_id for r in report.recommendations] == [
            "a",
            "b",
            "c",
        ]
        assert report.executed_provider_ids == ("a", "b", "c")
        assert report.generated_at == GEN_AT

    def test_empty_provider_is_skipped(self, make_evaluation):
        engine = ProviderRecommendationEngine(
            [_StubProvider("a", emit=True), _StubProvider("b", emit=False)],
            clock=_fixed_clock,
        )
        report = engine.recommend(make_evaluation([]))
        assert report.executed_provider_ids == ("a",)
        assert report.skipped_provider_ids == ("b",)

    def test_requires_snapshot_skipped_without_snapshot(self, make_evaluation):
        engine = ProviderRecommendationEngine(
            [_StubProvider("needs", requires_snapshot=True)],
            clock=_fixed_clock,
        )
        report = engine.recommend(make_evaluation([]))
        assert report.is_empty
        assert report.skipped_provider_ids == ("needs",)

    def test_not_an_evaluation_rejected(self):
        engine = ProviderRecommendationEngine([_StubProvider("a")])
        with pytest.raises(RecommendationGenerationError):
            engine.recommend(object())  # type: ignore[arg-type]

    def test_bad_snapshot_rejected(self, make_evaluation):
        engine = ProviderRecommendationEngine([_StubProvider("a")])
        with pytest.raises(RecommendationGenerationError):
            engine.recommend(make_evaluation([]), snapshot=object())  # type: ignore[arg-type]

    def test_provider_failure_translated(self, make_evaluation):
        engine = ProviderRecommendationEngine([_BoomProvider()])
        with pytest.raises(RecommendationGenerationError) as exc:
            engine.recommend(make_evaluation([]))
        assert isinstance(exc.value.__cause__, RuntimeError)

    def test_naive_clock_rejected(self, make_evaluation):
        engine = ProviderRecommendationEngine(
            [_StubProvider("a")], clock=lambda: datetime(2026, 1, 1)
        )
        with pytest.raises(RecommendationConfigurationError):
            engine.recommend(make_evaluation([]))


class TestEnableDisable:
    def test_disable_excludes_provider(self, make_evaluation):
        engine = ProviderRecommendationEngine(
            [_StubProvider("a"), _StubProvider("b")], clock=_fixed_clock
        )
        engine.disable("a")
        assert not engine.is_enabled("a")
        report = engine.recommend(make_evaluation([]))
        assert [r.recommendation_id for r in report.recommendations] == ["b"]
        engine.enable("a")
        assert engine.is_enabled("a")

    def test_disabled_by_default(self, make_evaluation):
        engine = ProviderRecommendationEngine(
            [_StubProvider("a", enabled=False)], clock=_fixed_clock
        )
        assert not engine.is_enabled("a")
        assert engine.recommend(make_evaluation([])).is_empty

    def test_unknown_provider_rejected(self):
        engine = ProviderRecommendationEngine([_StubProvider("a")])
        for op in (engine.is_enabled, engine.enable, engine.disable):
            with pytest.raises(RecommendationConfigurationError):
                op("nope")


class TestThreadSafety:
    def test_concurrent_recommend_and_toggle(self, make_evaluation, make_result):
        engine = build_recommendation_engine(clock=_fixed_clock)
        evaluation = make_evaluation(
            [
                make_result(
                    SUSPICIOUS_ACTIVITY_RULE_ID, severity=Severity.CRITICAL
                ),
                make_result(
                    QUEUE_CONGESTION_RULE_ID, subject="q", severity=Severity.HIGH
                ),
                make_result(LOW_CONVERSION_RULE_ID),
            ]
        )
        errors: list[BaseException] = []
        barrier = threading.Barrier(8)

        def reader() -> None:
            try:
                barrier.wait()
                for _ in range(200):
                    report = engine.recommend(evaluation)
                    assert isinstance(report.recommendations, tuple)
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        def toggler() -> None:
            try:
                barrier.wait()
                for _ in range(200):
                    engine.disable("increase_staffing")
                    engine.enable("increase_staffing")
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=reader) for _ in range(6)]
        threads += [threading.Thread(target=toggler) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert not errors


class TestReadOnly:
    def test_recommend_does_not_mutate_evaluation(
        self, make_evaluation, make_result
    ):
        evaluation = make_evaluation(
            [make_result(SUSPICIOUS_ACTIVITY_RULE_ID, severity=Severity.CRITICAL)]
        )
        before = evaluation.results
        engine = build_recommendation_engine(clock=_fixed_clock)
        engine.recommend(evaluation)
        assert evaluation.results is before
