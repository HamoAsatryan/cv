"""
Unit tests for the Recommendation Engine's immutable value objects.

Covers construction, validation, normalisation (sorted / de-duplicated
collections), immutability, and the query helpers on
:class:`Recommendation` / :class:`RecommendationReport`.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import datetime, timezone

import pytest

from business import Severity
from recommendation import (
    ProviderMetadata,
    Recommendation,
    RecommendationCategory,
    RecommendationReport,
    SuggestedAction,
)

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _rec(
    recommendation_id: str = "r1",
    *,
    severity: Severity = Severity.MEDIUM,
    priority: int = 10,
    category: RecommendationCategory = RecommendationCategory.STAFFING,
    confidence: float = 0.7,
    supporting: tuple[str, ...] = ("rule_a",),
    metadata: tuple[tuple[str, str], ...] = (),
) -> Recommendation:
    return Recommendation(
        recommendation_id=recommendation_id,
        title="Title",
        description="Description",
        severity=severity,
        priority=priority,
        category=category,
        confidence=confidence,
        rationale="Rationale",
        supporting_rule_ids=supporting,
        created_at=NOW,
        metadata=metadata,
    )


class TestSuggestedAction:
    def test_valid(self) -> None:
        action = SuggestedAction("a1", "Do the thing")
        assert action.action_id == "a1"

    @pytest.mark.parametrize("action_id,description", [("", "d"), ("a", "")])
    def test_empty_rejected(self, action_id: str, description: str) -> None:
        with pytest.raises(ValueError):
            SuggestedAction(action_id, description)


class TestProviderMetadata:
    def test_valid(self) -> None:
        meta = ProviderMetadata(
            provider_id="p",
            title="P",
            category=RecommendationCategory.SECURITY,
            default_severity=Severity.HIGH,
            priority=5,
            confidence=0.5,
        )
        assert meta.provider_id == "p"
        assert meta.source_rule_ids == ()

    @pytest.mark.parametrize("confidence", [-0.1, 1.1])
    def test_confidence_range(self, confidence: float) -> None:
        with pytest.raises(ValueError):
            ProviderMetadata(
                provider_id="p",
                title="P",
                category=RecommendationCategory.SECURITY,
                default_severity=Severity.HIGH,
                priority=5,
                confidence=confidence,
            )

    def test_negative_priority_rejected(self) -> None:
        with pytest.raises(ValueError):
            ProviderMetadata(
                provider_id="p",
                title="P",
                category=RecommendationCategory.SECURITY,
                default_severity=Severity.HIGH,
                priority=-1,
                confidence=0.5,
            )


class TestRecommendation:
    def test_immutable(self) -> None:
        rec = _rec()
        with pytest.raises(FrozenInstanceError):
            rec.title = "new"  # type: ignore[misc]

    def test_supporting_rule_ids_sorted_and_deduped(self) -> None:
        rec = _rec(supporting=("b", "a", "b", "a"))
        assert rec.supporting_rule_ids == ("a", "b")

    def test_metadata_sorted_by_key(self) -> None:
        rec = _rec(metadata=(("z", "1"), ("a", "2")))
        assert rec.metadata == (("a", "2"), ("z", "1"))
        assert rec.metadata_map == {"a": "2", "z": "1"}

    def test_supports_rule(self) -> None:
        rec = _rec(supporting=("rule_a", "rule_b"))
        assert rec.supports_rule("rule_a")
        assert not rec.supports_rule("rule_c")

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"recommendation_id": ""},
            {"confidence": 1.5},
            {"priority": -3},
        ],
    )
    def test_validation(self, kwargs: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            _rec(**kwargs)  # type: ignore[arg-type]

    def test_naive_timestamp_rejected(self) -> None:
        with pytest.raises(ValueError):
            Recommendation(
                recommendation_id="r",
                title="T",
                description="D",
                severity=Severity.LOW,
                priority=1,
                category=RecommendationCategory.STAFFING,
                confidence=0.5,
                rationale="R",
                supporting_rule_ids=("a",),
                created_at=datetime(2026, 1, 1),  # naive
            )


class TestRecommendationReport:
    def test_empty(self) -> None:
        report = RecommendationReport(generated_at=NOW, recommendations=())
        assert report.is_empty
        assert report.worst_severity is None

    def test_worst_severity(self) -> None:
        report = RecommendationReport(
            generated_at=NOW,
            recommendations=(
                _rec("a", severity=Severity.LOW),
                _rec("b", severity=Severity.CRITICAL),
                _rec("c", severity=Severity.MEDIUM),
            ),
        )
        assert report.worst_severity is Severity.CRITICAL

    def test_by_category_and_severity(self) -> None:
        report = RecommendationReport(
            generated_at=NOW,
            recommendations=(
                _rec("a", category=RecommendationCategory.SECURITY, severity=Severity.CRITICAL),
                _rec("b", category=RecommendationCategory.STAFFING, severity=Severity.LOW),
            ),
        )
        assert len(report.by_category(RecommendationCategory.SECURITY)) == 1
        assert len(report.by_severity(Severity.HIGH)) == 1
        assert len(report.by_severity()) == 2

    def test_supporting_rule(self) -> None:
        report = RecommendationReport(
            generated_at=NOW,
            recommendations=(
                _rec("a", supporting=("rule_x",)),
                _rec("b", supporting=("rule_y",)),
            ),
        )
        assert len(report.supporting_rule("rule_x")) == 1

    def test_by_priority_is_deterministic_total_order(self) -> None:
        report = RecommendationReport(
            generated_at=NOW,
            recommendations=(
                _rec("low", priority=10, severity=Severity.LOW),
                _rec("high", priority=90, severity=Severity.HIGH),
                _rec("mid_b", priority=50, severity=Severity.MEDIUM),
                _rec("mid_a", priority=50, severity=Severity.MEDIUM),
            ),
        )
        ordered = [r.recommendation_id for r in report.by_priority()]
        # Highest priority first; equal priority/severity broken by id ascending.
        assert ordered == ["high", "mid_a", "mid_b", "low"]
