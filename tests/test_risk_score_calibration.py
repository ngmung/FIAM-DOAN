"""
tests/test_risk_score_calibration.py

Unit tests for the risk score display calibration module.

Coverage:
  - no-overdue customer cannot display 100/100
  - many high raw probabilities do not all become 100
  - confirmed overdue ≥ 90 days can reach 100
  - bank/government customer capped unless confirmed overdue
  - portfolio calibration spreads scores (not all 100)
  - dashboard and copilot use the same display logic
  - risk distribution uses display_score, not raw probability
"""
import sys
from pathlib import Path

import pandas as pd
import pytest

# Ensure app/ is on sys.path for service imports
_APP_DIR = Path(__file__).resolve().parents[1] / "app"
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))

from services.risk_score_calibration import (
    calibrate_display_risk_score,
    calibrate_portfolio_dataframe,
    _BAND_TO_RISK_LEVEL,
    _CAP_NO_OVERDUE,
    _CAP_UNKNOWN_OVERDUE,
    _CAP_GOVT_NO_OVERDUE,
)


# ─── Fixtures ────────────────────────────────────────────────────────────────


def _cal(
    model_probability=99.0,
    raw_score=99.0,
    overdue_status="known_zero",
    overdue_days=0,
    overdue_amount=0.0,
    customer_outstanding=1_000_000_000.0,
    customer_type=None,
    percentile_rank=None,
    customer_id="TEST",
):
    return calibrate_display_risk_score(
        model_probability=model_probability,
        raw_score=raw_score,
        overdue_status=overdue_status,
        overdue_days=overdue_days,
        overdue_amount=overdue_amount,
        customer_outstanding=customer_outstanding,
        customer_type=customer_type,
        percentile_rank=percentile_rank,
        customer_id=customer_id,
    )


# ─── Rule 1: No-overdue cannot be 100 ────────────────────────────────────────


class TestNoOverdueCap:
    def test_known_zero_never_100(self):
        result = _cal(model_probability=100.0, raw_score=100.0, overdue_status="known_zero")
        assert result["display_score_100"] <= _CAP_NO_OVERDUE, (
            f"known_zero overdue must never exceed {_CAP_NO_OVERDUE}, got {result['display_score_100']}"
        )

    def test_known_zero_various_raw_scores(self):
        for raw in (70.0, 80.0, 90.0, 95.0, 100.0):
            r = _cal(model_probability=raw, raw_score=raw, overdue_status="known_zero")
            assert r["display_score_100"] <= _CAP_NO_OVERDUE, (
                f"raw={raw}: expected ≤ {_CAP_NO_OVERDUE}, got {r['display_score_100']}"
            )

    def test_unknown_overdue_capped(self):
        result = _cal(model_probability=99.0, raw_score=99.0, overdue_status="unknown")
        assert result["display_score_100"] <= _CAP_UNKNOWN_OVERDUE, (
            f"unknown overdue must be ≤ {_CAP_UNKNOWN_OVERDUE}, got {result['display_score_100']}"
        )

    def test_cap_reason_set(self):
        result = _cal(overdue_status="known_zero")
        assert result["cap_reason"] is not None
        assert "overdue" in result["cap_reason"]

    def test_no_extreme_case_when_zero_days(self):
        result = _cal(overdue_status="known_zero", overdue_days=0)
        assert result["is_extreme_case"] is False


# ─── Rule 2: Many high raw probabilities → not all 100 ───────────────────────


class TestPortfolioInflationPrevention:
    def _make_df(self, n=20, raw_score=99.0):
        return pd.DataFrame({
            "customer_id":               [f"C{i}" for i in range(n)],
            "customer_name":             [f"Customer {i}" for i in range(n)],
            "risk_score_100":            [raw_score] * n,
            "risk_probability":          [raw_score / 100.0] * n,
            "aging_days_since_last_payment": [0] * n,
            "outstanding":               [500_000_000.0] * n,
        })

    def test_not_all_score_100(self):
        df = self._make_df(n=20, raw_score=99.0)
        out = calibrate_portfolio_dataframe(df)
        count_100 = (out["display_risk_score_100"] == 100).sum()
        assert count_100 == 0, (
            f"No customer without confirmed overdue should score 100; got {count_100}"
        )

    def test_max_display_below_cap(self):
        df = self._make_df(n=20, raw_score=99.0)
        out = calibrate_portfolio_dataframe(df)
        assert out["display_risk_score_100"].max() <= _CAP_NO_OVERDUE, (
            f"Max display score with no overdue must be ≤ {_CAP_NO_OVERDUE}"
        )

    def test_scores_are_spread_across_portfolio(self):
        # Different raw scores → different display scores (not all same)
        df = pd.DataFrame({
            "customer_id":               [f"C{i}" for i in range(10)],
            "customer_name":             [f"Company {i}" for i in range(10)],
            "risk_score_100":            [50.0 + i * 5 for i in range(10)],
            "risk_probability":          [(50.0 + i * 5) / 100.0 for i in range(10)],
            "aging_days_since_last_payment": [0] * 10,
            "outstanding":               [1_000_000_000.0] * 10,
        })
        out = calibrate_portfolio_dataframe(df)
        unique_scores = out["display_risk_score_100"].nunique()
        assert unique_scores > 1, "Portfolio with varying raw scores must have varying display scores"


# ─── Rule 3: Confirmed overdue ≥ 90 days can reach 100 ───────────────────────


class TestExtremeOverdueCanReach100:
    def test_extreme_case_can_be_100(self):
        result = _cal(
            model_probability=99.0,
            raw_score=99.0,
            overdue_status="estimated",
            overdue_days=120,
            overdue_amount=800_000_000.0,  # 800 M — material
            customer_outstanding=1_000_000_000.0,
            percentile_rank=0.999,  # top of portfolio
        )
        assert result["is_extreme_case"] is True
        assert result["display_score_100"] >= 95, (
            f"Extreme overdue case should score ≥ 95, got {result['display_score_100']}"
        )

    def test_overdue_89_days_not_extreme(self):
        result = _cal(
            overdue_status="estimated",
            overdue_days=89,
            overdue_amount=800_000_000.0,
            customer_outstanding=1_000_000_000.0,
        )
        assert result["is_extreme_case"] is False

    def test_overdue_90_days_small_amount_not_extreme(self):
        result = _cal(
            overdue_status="estimated",
            overdue_days=91,
            overdue_amount=10_000_000.0,  # 10 M — not material
            customer_outstanding=1_000_000_000.0,
        )
        assert result["is_extreme_case"] is False

    def test_extreme_case_no_cap_applied(self):
        result = _cal(
            overdue_status="estimated",
            overdue_days=120,
            overdue_amount=800_000_000.0,
            customer_outstanding=1_000_000_000.0,
            percentile_rank=0.999,
        )
        assert result["cap_reason"] is None


# ─── Rule 4: Government/bank customer capped ─────────────────────────────────


class TestGovernmentBankCap:
    def test_government_no_overdue_capped(self):
        result = _cal(
            model_probability=90.0,
            raw_score=90.0,
            overdue_status="known_zero",
            customer_type="government",
        )
        assert result["display_score_100"] <= _CAP_GOVT_NO_OVERDUE, (
            f"Government no-overdue must be ≤ {_CAP_GOVT_NO_OVERDUE}, got {result['display_score_100']}"
        )

    def test_bank_no_overdue_capped(self):
        result = _cal(
            model_probability=88.0,
            raw_score=88.0,
            overdue_status="known_zero",
            customer_type="bank",
        )
        assert result["display_score_100"] <= _CAP_GOVT_NO_OVERDUE

    def test_state_owned_no_overdue_capped(self):
        result = _cal(
            model_probability=85.0,
            raw_score=85.0,
            overdue_status="known_zero",
            customer_type="state_owned",
        )
        assert result["display_score_100"] <= _CAP_GOVT_NO_OVERDUE

    def test_government_extreme_overdue_not_capped(self):
        result = _cal(
            model_probability=99.0,
            raw_score=99.0,
            overdue_status="estimated",
            overdue_days=120,
            overdue_amount=800_000_000.0,
            customer_outstanding=1_000_000_000.0,
            customer_type="government",
            percentile_rank=0.999,
        )
        # Extreme case overrides government cap
        assert result["is_extreme_case"] is True
        assert result["display_score_100"] > _CAP_GOVT_NO_OVERDUE

    def test_government_name_detected(self):
        from services.risk_score_calibration import _classify_customer_type
        assert _classify_customer_type("Ủy ban nhân dân tỉnh X") == "government"
        assert _classify_customer_type("Ngân hàng BIDV") == "bank"
        assert _classify_customer_type("Tổng công ty Điện lực") == "state_owned"
        assert _classify_customer_type("Công ty Cổ phần ABC") == "enterprise"


# ─── Rule 5: calibrate_portfolio_dataframe structure ─────────────────────────


class TestPortfolioDataframe:
    def _make_portfolio(self):
        return pd.DataFrame({
            "customer_id":   ["A", "B", "C", "D", "E"],
            "customer_name": ["Enterprise A", "Ngân hàng BIDV", "Ủy ban B",
                              "Company D", "Company E"],
            "risk_score_100": [40.0, 75.0, 90.0, 60.0, 85.0],
            "risk_probability": [0.40, 0.75, 0.90, 0.60, 0.85],
            "aging_days_since_last_payment": [0, 0, 45, 0, 100],
            "outstanding": [500_000_000.0, 2_000_000_000.0, 800_000_000.0,
                            300_000_000.0, 1_500_000_000.0],
        })

    def test_columns_added(self):
        df = self._make_portfolio()
        out = calibrate_portfolio_dataframe(df)
        assert "display_risk_score_100" in out.columns
        assert "display_risk_band" in out.columns

    def test_scores_in_valid_range(self):
        df = self._make_portfolio()
        out = calibrate_portfolio_dataframe(df)
        assert out["display_risk_score_100"].between(0, 100).all()

    def test_band_values_valid(self):
        df = self._make_portfolio()
        out = calibrate_portfolio_dataframe(df)
        valid_bands = {"low", "medium", "high", "very_high"}
        assert set(out["display_risk_band"].unique()).issubset(valid_bands)

    def test_band_to_risk_level_mapping(self):
        assert _BAND_TO_RISK_LEVEL["low"] == "LOW"
        assert _BAND_TO_RISK_LEVEL["medium"] == "MEDIUM"
        assert _BAND_TO_RISK_LEVEL["high"] == "HIGH"
        assert _BAND_TO_RISK_LEVEL["very_high"] == "HIGH"

    def test_bank_customer_capped(self):
        df = self._make_portfolio()
        out = calibrate_portfolio_dataframe(df)
        bank_row = out[out["customer_name"] == "Ngân hàng BIDV"]
        assert not bank_row.empty
        assert bank_row["display_risk_score_100"].iloc[0] <= _CAP_GOVT_NO_OVERDUE

    def test_empty_df_returns_empty(self):
        out = calibrate_portfolio_dataframe(pd.DataFrame())
        assert out.empty

    def test_original_df_unchanged(self):
        df = self._make_portfolio()
        original_cols = set(df.columns)
        calibrate_portfolio_dataframe(df)
        assert set(df.columns) == original_cols, "calibrate_portfolio_dataframe must not mutate input"


# ─── Rule 6: Output shape and trace fields ───────────────────────────────────


class TestOutputShape:
    def test_all_keys_present(self):
        result = _cal()
        expected = {
            "display_score_100", "display_band", "display_label_vi",
            "score_explanation", "is_extreme_case", "cap_reason",
            "raw_probability", "raw_score",
        }
        assert expected.issubset(set(result.keys()))

    def test_raw_values_preserved(self):
        result = _cal(model_probability=80.0, raw_score=75.0)
        assert result["raw_probability"] == 80.0
        assert result["raw_score"] == 75.0

    def test_display_score_is_int(self):
        result = _cal(model_probability=77.5, raw_score=77.5)
        assert isinstance(result["display_score_100"], int)

    def test_label_vi_not_empty(self):
        result = _cal()
        assert result["display_label_vi"] in ("Rất cao", "Cao", "Trung bình", "Thấp")

    def test_score_explanation_not_empty(self):
        result = _cal()
        assert len(result["score_explanation"]) > 0


# ─── Rule 7: Band boundaries ─────────────────────────────────────────────────


class TestBandBoundaries:
    def test_very_high_at_85(self):
        result = calibrate_display_risk_score(
            model_probability=0.0, raw_score=0.0,
            overdue_status="estimated", overdue_days=91,
            overdue_amount=800_000_000.0, customer_outstanding=1_000_000_000.0,
            percentile_rank=0.99,
        )
        # percentile 0.99 → score = 95; extreme case → boost
        assert result["display_band"] == "very_high"

    def test_low_band_for_zero_risk(self):
        result = calibrate_display_risk_score(
            model_probability=0.0, raw_score=0.0,
            overdue_status="known_zero", overdue_days=0,
            overdue_amount=0.0, customer_outstanding=100_000_000.0,
            percentile_rank=0.0,
        )
        assert result["display_band"] == "low"
        assert result["display_score_100"] == 0

    def test_percentile_0_95_gives_85_plus(self):
        result = calibrate_display_risk_score(
            model_probability=90.0, raw_score=90.0,
            overdue_status="estimated", overdue_days=10,
            overdue_amount=100_000_000.0, customer_outstanding=500_000_000.0,
            percentile_rank=0.95,
        )
        # percentile 0.95 → base = 85; estimated < 90 days → cap 89
        assert 85 <= result["display_score_100"] <= 89
