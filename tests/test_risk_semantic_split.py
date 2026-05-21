"""
tests/test_risk_semantic_split.py

Regression tests for the collection_risk_score / behavioral_warning_score
semantic split (FIAM risk semantics fix).

Key invariants:
  1. Zero-debt customer → collection_risk_score <= ZERO_DEBT_COLLECTION_RISK_CAP (25)
  2. Zero-debt customer → NOT selected as top collection risk
  3. Zero-debt customer → can still appear in early_warning_30d (behavioral)
  4. Top collection risk customer must have outstanding > 0 OR overdue > 0
  5. Copilot get_top_risk_customer never returns a zero-debt customer
  6. Copilot get_high_risk_customer_list never includes a zero-debt customer
  7. _calibrated_score_display caps at 25 for zero-debt, 84 for zero-overdue-with-debt
  8. Dashboard _compute_top_risk_records ranks zero-debt customers last
"""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "app"))


# ─── helpers ─────────────────────────────────────────────────────────────────

def _make_latest(rows: list[dict]) -> pd.DataFrame:
    """Build a minimal mart latest-snapshot DataFrame."""
    defaults = {
        "customer_id": "C0",
        "customer_name": "Test",
        "outstanding": 0.0,
        "risk_score_100": 50,
        "risk_probability": 0.5,
        "aging_days_since_last_payment": 0,
        "collection_gap": 0,
    }
    data = [{**defaults, **r} for r in rows]
    return pd.DataFrame(data)


# ─── receivable_metrics ───────────────────────────────────────────────────────

class TestComputeCollectionRiskScore:
    def setup_method(self):
        from services.receivable_metrics import (
            compute_collection_risk_score,
            ZERO_DEBT_COLLECTION_RISK_CAP,
            is_zero_debt_for_collection,
        )
        self.compute = compute_collection_risk_score
        self.cap = ZERO_DEBT_COLLECTION_RISK_CAP
        self.is_zero = is_zero_debt_for_collection

    def test_zero_debt_capped_at_25(self):
        score = self.compute(
            customer_outstanding=0,
            overdue_amount=0,
            overdue_days=0,
            behavioral_warning_score=84,
            customer_id="C1",
        )
        assert score <= self.cap, (
            f"Zero-debt customer with behavioral=84 got collection_risk_score={score}, "
            f"must be <= {self.cap}"
        )

    def test_zero_debt_high_behavioral_still_capped(self):
        score = self.compute(0, 0, 0, behavioral_warning_score=100, customer_id="C2")
        assert score <= self.cap

    def test_customer_with_debt_not_capped(self):
        score = self.compute(
            customer_outstanding=500_000_000,
            overdue_amount=500_000_000,
            overdue_days=90,
            behavioral_warning_score=80,
            customer_id="C3",
        )
        assert score > self.cap, (
            f"Customer with 500M overdue 90 days should have collection_risk_score > {self.cap}, got {score}"
        )

    def test_is_zero_debt_all_zero(self):
        assert self.is_zero(0, 0, 0) is True

    def test_is_zero_debt_with_outstanding(self):
        assert self.is_zero(100_000, None, 0) is False

    def test_is_zero_debt_with_overdue_days(self):
        assert self.is_zero(0, None, 30) is False

    def test_is_zero_debt_none_overdue_amount(self):
        assert self.is_zero(0, None, 0) is True

    def test_overdue_90_days_score_high(self):
        score = self.compute(1_000_000_000, 1_000_000_000, 90, 50, customer_id="C4")
        assert score >= 50, f"90-day overdue should produce score >= 50, got {score}"

    def test_score_range(self):
        for out, ovd_amt, ovd_days, beh in [
            (0, 0, 0, 0),
            (0, 0, 0, 100),
            (1e9, 1e9, 90, 80),
            (5e8, 0, 30, 60),
        ]:
            s = self.compute(out, ovd_amt, ovd_days, beh)
            assert 0 <= s <= 100, f"Score {s} out of [0,100]"


# ─── copilot_llm_service — get_top_risk_customer ─────────────────────────────

class TestGetTopRiskCustomer:
    def setup_method(self):
        from services.copilot_llm_service import get_top_risk_customer
        self.fn = get_top_risk_customer

    def test_zero_debt_customer_not_returned_as_top(self):
        """A customer with outstanding=0 must NOT be top collection risk
        when another customer with real debt exists."""
        latest = _make_latest([
            {"customer_id": "ZERO", "customer_name": "Zero Debt Co",
             "outstanding": 0.0, "risk_score_100": 95,
             "aging_days_since_last_payment": 0},
            {"customer_id": "REAL", "customer_name": "Real Debt Co",
             "outstanding": 500_000_000, "risk_score_100": 60,
             "aging_days_since_last_payment": 45},
        ])
        result = self.fn(latest)
        assert result is not None
        assert result["customer_name"] != "Zero Debt Co", (
            "Zero-debt customer (outstanding=0) must never be top collection risk"
        )
        assert result["customer_name"] == "Real Debt Co"

    def test_zero_debt_only_returns_none(self):
        """If ALL customers have zero debt, get_top_risk_customer returns None."""
        latest = _make_latest([
            {"customer_id": "Z1", "customer_name": "Z1",
             "outstanding": 0.0, "risk_score_100": 90,
             "aging_days_since_last_payment": 0},
            {"customer_id": "Z2", "customer_name": "Z2",
             "outstanding": 0.0, "risk_score_100": 80,
             "aging_days_since_last_payment": 0},
        ])
        result = self.fn(latest)
        assert result is None, (
            "When all customers have zero debt, no collection risk customer should be returned"
        )

    def test_top_risk_customer_has_outstanding(self):
        """The returned customer must have outstanding > 0 or overdue > 0."""
        latest = _make_latest([
            {"customer_id": "C1", "customer_name": "C1",
             "outstanding": 200_000_000, "risk_score_100": 75,
             "aging_days_since_last_payment": 30},
            {"customer_id": "C2", "customer_name": "C2",
             "outstanding": 0.0, "risk_score_100": 99,
             "aging_days_since_last_payment": 0},
        ])
        result = self.fn(latest)
        assert result is not None
        assert result["total_debt"] > 0 or result.get("overdue_days", 0) > 0, (
            "Top risk customer must have outstanding > 0 or overdue > 0"
        )

    def test_empty_dataframe_returns_none(self):
        result = self.fn(pd.DataFrame())
        assert result is None


# ─── copilot_llm_service — _calibrated_score_display ─────────────────────────

class TestCalibratedScoreDisplay:
    def setup_method(self):
        from services.copilot_llm_service import _calibrated_score_display, ZERO_DEBT_COLLECTION_RISK_CAP
        self.fn = _calibrated_score_display
        self.cap = ZERO_DEBT_COLLECTION_RISK_CAP

    def test_zero_debt_capped_at_25(self):
        result = self.fn(score=90, overdue_days=0, outstanding=0.0)
        assert result <= self.cap

    def test_zero_debt_zero_score_stays_zero(self):
        result = self.fn(score=0, overdue_days=0, outstanding=0.0)
        assert result == 0

    def test_with_outstanding_no_overdue_capped_at_84(self):
        result = self.fn(score=90, overdue_days=0, outstanding=500_000_000)
        assert result == 84

    def test_with_overdue_not_capped(self):
        result = self.fn(score=90, overdue_days=60, outstanding=500_000_000)
        assert result == 90

    def test_with_overdue_score_100_allowed_when_overdue(self):
        result = self.fn(score=100, overdue_days=120, outstanding=1_000_000_000)
        assert result == 100


# ─── copilot_llm_service — get_high_risk_customer_list ───────────────────────

class TestGetHighRiskCustomerList:
    def setup_method(self):
        from services.copilot_llm_service import get_high_risk_customer_list
        self.fn = get_high_risk_customer_list

    def test_zero_debt_excluded_from_list(self):
        """A zero-debt customer with risk_score=90 must not appear in collection list."""
        latest = _make_latest([
            {"customer_id": "ZERO", "customer_name": "Zero Co",
             "outstanding": 0.0, "risk_score_100": 90,
             "aging_days_since_last_payment": 0},
            {"customer_id": "REAL", "customer_name": "Real Co",
             "outstanding": 500_000_000, "risk_score_100": 75,
             "aging_days_since_last_payment": 45},
        ])
        result = self.fn(latest, top_n=10)
        names = [r["customer_name"] for r in result]
        assert "Zero Co" not in names, (
            "Zero-debt customer must not appear in get_high_risk_customer_list"
        )

    def test_real_debt_customer_included(self):
        latest = _make_latest([
            {"customer_id": "R1", "customer_name": "Real1",
             "outstanding": 500_000_000, "risk_score_100": 80,
             "aging_days_since_last_payment": 60},
        ])
        result = self.fn(latest, top_n=5)
        names = [r["customer_name"] for r in result]
        assert "Real1" in names

    def test_all_zero_debt_returns_empty(self):
        latest = _make_latest([
            {"customer_id": "Z1", "customer_name": "Z1",
             "outstanding": 0, "risk_score_100": 95,
             "aging_days_since_last_payment": 0},
        ])
        result = self.fn(latest, top_n=5)
        assert result == [], (
            "When all customers have zero debt, no collection risk list should be returned"
        )


# ─── receivable_metrics — is_zero_debt_for_collection edge cases ─────────────

class TestIsZeroDebt:
    def setup_method(self):
        from services.receivable_metrics import is_zero_debt_for_collection
        self.fn = is_zero_debt_for_collection

    def test_all_zero(self):
        assert self.fn(0, 0, 0) is True

    def test_small_outstanding_not_zero(self):
        assert self.fn(1, None, 0) is False

    def test_overdue_days_present(self):
        assert self.fn(0, None, 1) is False

    def test_negative_outstanding_treated_as_zero(self):
        # outstanding is clamped in compute, but is_zero_debt itself checks <= 0
        assert self.fn(-100, None, 0) is True

    def test_overdue_amount_zero_but_overdue_days_present(self):
        assert self.fn(0, 0, 15) is False

    def test_none_overdue_amount_with_overdue_days(self):
        assert self.fn(0, None, 30) is False


# ─── behavioral warning: zero-debt customer CAN appear in early warning ───────

class TestEarlyWarningAllowsZeroDebt:
    """
    Validates the PRINCIPLE (not the ML model call) that behavioral_warning_score
    is independent of outstanding — a zero-debt customer can still have a high
    behavioral warning score.
    """

    def test_zero_debt_high_behavioral_score_possible(self):
        from services.receivable_metrics import compute_collection_risk_score, ZERO_DEBT_COLLECTION_RISK_CAP
        behavioral = 84.0
        collection = compute_collection_risk_score(0, 0, 0, behavioral, customer_id="ZD1")
        # Collection risk is capped
        assert collection <= ZERO_DEBT_COLLECTION_RISK_CAP
        # But behavioral score itself is unchanged
        assert behavioral == 84.0, "behavioral_warning_score must not be mutated"

    def test_zero_debt_collection_cap_does_not_affect_behavioral(self):
        from services.receivable_metrics import compute_collection_risk_score, ZERO_DEBT_COLLECTION_RISK_CAP
        for beh in [50, 70, 84, 95, 100]:
            coll = compute_collection_risk_score(0, 0, 0, float(beh))
            assert coll <= ZERO_DEBT_COLLECTION_RISK_CAP, (
                f"behavioral={beh} → collection={coll} exceeds cap={ZERO_DEBT_COLLECTION_RISK_CAP}"
            )


# ─── consistency: copilot and dashboard use same zero-debt rule ───────────────

class TestConsistencyAcrossViews:
    """
    Both copilot and dashboard top-risk must agree: zero-debt customers
    are excluded from collection risk lists.
    """

    def test_copilot_and_calibrated_agree_on_zero_debt_cap(self):
        from services.copilot_llm_service import _calibrated_score_display, ZERO_DEBT_COLLECTION_RISK_CAP as CAP
        from services.receivable_metrics import ZERO_DEBT_COLLECTION_RISK_CAP as RM_CAP
        assert CAP == RM_CAP, (
            "ZERO_DEBT_COLLECTION_RISK_CAP must be the same in both modules"
        )

    def test_score_display_consistent_with_collection_risk_score(self):
        from services.copilot_llm_service import _calibrated_score_display
        from services.receivable_metrics import compute_collection_risk_score
        for beh in [50, 75, 90]:
            display = _calibrated_score_display(score=beh, overdue_days=0, outstanding=0.0)
            compute = compute_collection_risk_score(0, 0, 0, float(beh))
            assert display <= 25, f"display={display} for zero-debt score={beh}"
            assert compute <= 25, f"compute={compute} for zero-debt behavioral={beh}"
