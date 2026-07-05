"""
Unit tests for the Recommendation Engine composition helpers and configuration.
"""

from __future__ import annotations

import pytest

from recommendation import (
    IncreaseStaffingConfig,
    RecommendationEngine,
    RecommendationEngineConfig,
    ThresholdRecommendationConfig,
    build_default_providers,
    build_recommendation_engine,
)


class TestBuildDefaultProviders:
    def test_deterministic_default_order(self) -> None:
        ids = [p.provider_id for p in build_default_providers()]
        assert ids == [
            "investigate_suspicious_activity",
            "open_additional_checkout",
            "increase_staffing",
            "improve_conversion",
            "reduce_excessive_dwell_time",
            "optimize_inactive_zones",
            "monitor_high_conversion",
        ]

    def test_threshold_recommendations_appended(self) -> None:
        config = RecommendationEngineConfig(
            threshold_recommendations=(
                ThresholdRecommendationConfig(
                    recommendation_id="a",
                    source_rule_id="threshold_alert:a",
                    title="A",
                    description="d",
                ),
                ThresholdRecommendationConfig(
                    recommendation_id="b",
                    source_rule_id="threshold_alert:b",
                    title="B",
                    description="d",
                ),
            )
        )
        ids = [p.provider_id for p in build_default_providers(config)]
        assert ids[-2:] == [
            "threshold_recommendation:a",
            "threshold_recommendation:b",
        ]

    def test_config_overrides_priority_and_enabled(self) -> None:
        config = RecommendationEngineConfig(
            increase_staffing=IncreaseStaffingConfig(priority=1, enabled=False)
        )
        providers = {p.provider_id: p for p in build_default_providers(config)}
        staffing = providers["increase_staffing"]
        assert staffing.metadata.priority == 1
        assert staffing.metadata.enabled is False


class TestEngineConfig:
    def test_duplicate_threshold_id_rejected(self) -> None:
        with pytest.raises(ValueError):
            RecommendationEngineConfig(
                threshold_recommendations=(
                    ThresholdRecommendationConfig(
                        recommendation_id="dup",
                        source_rule_id="threshold_alert:x",
                        title="X",
                        description="d",
                    ),
                    ThresholdRecommendationConfig(
                        recommendation_id="dup",
                        source_rule_id="threshold_alert:y",
                        title="Y",
                        description="d",
                    ),
                )
            )


class TestBuildRecommendationEngine:
    def test_returns_abstraction(self) -> None:
        engine = build_recommendation_engine()
        assert isinstance(engine, RecommendationEngine)

    def test_disabled_provider_not_enabled(self) -> None:
        config = RecommendationEngineConfig(
            increase_staffing=IncreaseStaffingConfig(enabled=False)
        )
        engine = build_recommendation_engine(config)
        assert not engine.is_enabled("increase_staffing")
        assert engine.is_enabled("investigate_suspicious_activity")
