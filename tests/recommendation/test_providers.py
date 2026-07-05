"""
Unit tests for the built-in recommendation providers.

Each provider is exercised against a hand-built ``RecommendationContext`` (no
engine, business, or analytics wiring), proving it: reacts only to its source
rules, groups findings per subject deterministically, inherits severity from the
worst supporting finding (unless overridden), carries the supporting rule ids,
and emits stable, immutable recommendations.
"""

from __future__ import annotations

from business import Severity
from business.rules.excessive_dwell_time import (
    RULE_ID as EXCESSIVE_DWELL_TIME_RULE_ID,
)
from business.rules.high_conversion import RULE_ID as HIGH_CONVERSION_RULE_ID
from business.rules.inactive_zones import RULE_ID as INACTIVE_ZONES_RULE_ID
from business.rules.low_conversion import RULE_ID as LOW_CONVERSION_RULE_ID
from business.rules.queue_congestion import RULE_ID as QUEUE_CONGESTION_RULE_ID
from business.rules.suspicious_activity import (
    RULE_ID as SUSPICIOUS_ACTIVITY_RULE_ID,
)
from business.rules.zone_overload import RULE_ID as ZONE_OVERLOAD_RULE_ID
from recommendation import (
    ImproveConversionProvider,
    IncreaseStaffingConfig,
    IncreaseStaffingProvider,
    InvestigateSuspiciousActivityProvider,
    MonitorHighConversionProvider,
    OpenAdditionalCheckoutProvider,
    OptimizeInactiveZonesProvider,
    Recommendation,
    RecommendationCategory,
    ReduceExcessiveDwellTimeProvider,
    ThresholdRecommendationConfig,
    ThresholdRecommendationProvider,
)


class TestIncreaseStaffing:
    def test_groups_by_subject_and_merges_rules(self, make_context, make_result):
        results = [
            make_result(
                QUEUE_CONGESTION_RULE_ID,
                subject="checkout",
                severity=Severity.HIGH,
                metrics=(("visitor_count", 12.0),),
            ),
            make_result(
                ZONE_OVERLOAD_RULE_ID,
                subject="checkout",
                severity=Severity.CRITICAL,
                metrics=(("utilization", 0.7),),
            ),
            make_result(
                ZONE_OVERLOAD_RULE_ID, subject="aisle", severity=Severity.HIGH
            ),
        ]
        recs = IncreaseStaffingProvider().recommend(make_context(results))
        # Two subjects, alphabetical: "aisle" then "checkout".
        assert [r.recommendation_id for r in recs] == [
            "increase_staffing:aisle",
            "increase_staffing:checkout",
        ]
        checkout = recs[1]
        assert checkout.category is RecommendationCategory.STAFFING
        # Merged supporting rules, worst severity inherited.
        assert checkout.supporting_rule_ids == tuple(
            sorted({QUEUE_CONGESTION_RULE_ID, ZONE_OVERLOAD_RULE_ID})
        )
        assert checkout.severity is Severity.CRITICAL
        assert checkout.suggested_actions  # has actions
        assert checkout.metadata_map["subject"] == "checkout"

    def test_ignores_unrelated_findings(self, make_context, make_result):
        recs = IncreaseStaffingProvider().recommend(
            make_context([make_result(LOW_CONVERSION_RULE_ID)])
        )
        assert recs == ()

    def test_severity_override(self, make_context, make_result):
        provider = IncreaseStaffingProvider(
            IncreaseStaffingConfig(severity=Severity.LOW, priority=5)
        )
        recs = provider.recommend(
            make_context(
                [
                    make_result(
                        QUEUE_CONGESTION_RULE_ID,
                        subject="q",
                        severity=Severity.CRITICAL,
                    )
                ]
            )
        )
        assert recs[0].severity is Severity.LOW
        assert recs[0].priority == 5


class TestOpenAdditionalCheckout:
    def test_reacts_to_queue(self, make_context, make_result):
        recs = OpenAdditionalCheckoutProvider().recommend(
            make_context(
                [
                    make_result(
                        QUEUE_CONGESTION_RULE_ID,
                        subject="cashier",
                        severity=Severity.HIGH,
                    )
                ]
            )
        )
        assert len(recs) == 1
        assert recs[0].category is RecommendationCategory.CHECKOUT
        assert recs[0].recommendation_id == "open_additional_checkout:cashier"

    def test_does_not_react_to_zone_overload(self, make_context, make_result):
        recs = OpenAdditionalCheckoutProvider().recommend(
            make_context([make_result(ZONE_OVERLOAD_RULE_ID, subject="z")])
        )
        assert recs == ()


class TestInvestigateSuspiciousActivity:
    def test_reacts_and_is_critical(self, make_context, make_result):
        recs = InvestigateSuspiciousActivityProvider().recommend(
            make_context(
                [
                    make_result(
                        SUSPICIOUS_ACTIVITY_RULE_ID, severity=Severity.CRITICAL
                    )
                ]
            )
        )
        assert len(recs) == 1
        rec = recs[0]
        assert rec.category is RecommendationCategory.SECURITY
        assert rec.severity is Severity.CRITICAL
        assert rec.recommendation_id == "investigate_suspicious_activity"
        assert len(rec.suggested_actions) == 3


class TestOptimizeInactiveZones:
    def test_per_zone(self, make_context, make_result):
        recs = OptimizeInactiveZonesProvider().recommend(
            make_context(
                [
                    make_result(INACTIVE_ZONES_RULE_ID, subject="produce"),
                    make_result(INACTIVE_ZONES_RULE_ID, subject="bakery"),
                ]
            )
        )
        assert [r.recommendation_id for r in recs] == [
            "optimize_inactive_zones:bakery",
            "optimize_inactive_zones:produce",
        ]
        assert recs[0].category is RecommendationCategory.LAYOUT


class TestReduceExcessiveDwellTime:
    def test_store_wide(self, make_context, make_result):
        # Excessive dwell findings are store-wide (subject None).
        recs = ReduceExcessiveDwellTimeProvider().recommend(
            make_context(
                [
                    make_result(
                        EXCESSIVE_DWELL_TIME_RULE_ID,
                        severity=Severity.MEDIUM,
                        metrics=(("average_seconds", 420.0),),
                    ),
                    make_result(
                        EXCESSIVE_DWELL_TIME_RULE_ID, severity=Severity.HIGH
                    ),
                ]
            )
        )
        assert len(recs) == 1  # both findings share subject None -> one rec
        rec = recs[0]
        assert rec.recommendation_id == "reduce_excessive_dwell_time"
        assert rec.category is RecommendationCategory.EXPERIENCE
        assert rec.severity is Severity.HIGH  # worst of the two
        assert rec.metadata_map["finding_count"] == "2"


class TestImproveConversion:
    def test_reacts_to_low_conversion(self, make_context, make_result):
        recs = ImproveConversionProvider().recommend(
            make_context([make_result(LOW_CONVERSION_RULE_ID)])
        )
        assert len(recs) == 1
        assert recs[0].category is RecommendationCategory.CONVERSION


class TestMonitorHighConversion:
    def test_reacts_to_high_conversion(self, make_context, make_result):
        recs = MonitorHighConversionProvider().recommend(
            make_context(
                [make_result(HIGH_CONVERSION_RULE_ID, severity=Severity.INFO)]
            )
        )
        assert len(recs) == 1
        assert recs[0].category is RecommendationCategory.MONITORING
        assert recs[0].severity is Severity.INFO


class TestThresholdRecommendation:
    def test_reacts_to_configured_rule(self, make_context, make_result):
        config = ThresholdRecommendationConfig(
            recommendation_id="restock",
            source_rule_id="threshold_alert:low_stock",
            title="Restock shelves",
            description="Inventory is running low.",
            priority=45,
            confidence=0.55,
        )
        provider = ThresholdRecommendationProvider(config)
        assert provider.provider_id == "threshold_recommendation:restock"

        recs = provider.recommend(
            make_context([make_result("threshold_alert:low_stock")])
        )
        assert len(recs) == 1
        rec = recs[0]
        assert isinstance(rec, Recommendation)
        assert rec.title == "Restock shelves"
        assert rec.category is RecommendationCategory.CUSTOM
        assert rec.priority == 45
        assert rec.confidence == 0.55

    def test_ignores_other_rules(self, make_context, make_result):
        config = ThresholdRecommendationConfig(
            recommendation_id="restock",
            source_rule_id="threshold_alert:low_stock",
            title="Restock",
            description="Low.",
        )
        recs = ThresholdRecommendationProvider(config).recommend(
            make_context([make_result("threshold_alert:other")])
        )
        assert recs == ()


class TestSubjectOrdering:
    def test_store_wide_before_named_subjects(self, make_context, make_result):
        recs = IncreaseStaffingProvider().recommend(
            make_context(
                [
                    make_result(ZONE_OVERLOAD_RULE_ID, subject="b"),
                    make_result(ZONE_OVERLOAD_RULE_ID, subject=None),
                    make_result(ZONE_OVERLOAD_RULE_ID, subject="a"),
                ]
            )
        )
        ids = [r.recommendation_id for r in recs]
        assert ids == [
            "increase_staffing",  # store-wide (subject None) first
            "increase_staffing:a",
            "increase_staffing:b",
        ]
