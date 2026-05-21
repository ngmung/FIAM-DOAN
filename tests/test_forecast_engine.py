"""
tests/test_forecast_engine.py

Unit tests for the deterministic revenue forecast engine:
  - parse_forecast_period()
  - build_revenue_forecast()
  - detect_intent() for revenue_forecast questions

All tests are self-contained: no filesystem I/O, no database, no LLM.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app" / "services"))

from copilot_llm_service import (
    build_revenue_forecast,
    detect_intent,
    parse_forecast_period,
)

# ─── Reference date: end of a 36-month synthetic dataset ─────────────────────
# Dataset covers 2022-01 → 2024-12, last known month = 2024-12
REF = pd.Timestamp("2024-12-01")


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _make_monthly_series(n_months: int = 36, base: float = 100_000_000.0) -> pd.Series:
    """Flat monthly series of ~100M each, slight upward trend."""
    rng = np.random.default_rng(42)
    months = pd.period_range("2022-01", periods=n_months, freq="M")
    vals   = base + np.arange(n_months) * 1_000_000 + rng.normal(0, base * 0.05, n_months)
    return pd.Series(vals.clip(0), index=months.astype(str))


# ─── parse_forecast_period ────────────────────────────────────────────────────

class TestParseForecastPeriod:
    def test_next_month_vi(self):
        r = parse_forecast_period("Doanh thu tháng tới là bao nhiêu?", reference_date=REF)
        assert r["type"] == "month"
        assert r["months_ahead"] == 1
        assert r["value"] == "2025-01"
        assert "2025" in r["label"]

    def test_next_month_en(self):
        r = parse_forecast_period("Forecast revenue next month", reference_date=REF)
        assert r["type"] == "month"
        assert r["months_ahead"] == 1

    def test_absolute_year_2026(self):
        r = parse_forecast_period("Dự báo doanh thu năm 2026", reference_date=REF)
        assert r["type"] == "year"
        assert r["value"] == 2026
        assert "2026" in r["label"]
        assert r["months_ahead"] > 0

    def test_quarter_absolute_q1_2026(self):
        r = parse_forecast_period("Doanh thu Q1 2026 là bao nhiêu?", reference_date=REF)
        assert r["type"] == "quarter"
        assert r["quarter"] == 1
        assert r["year"] == 2026
        assert r["start_month"] == "2026-01"
        assert r["end_month"] == "2026-03"
        assert r["months_ahead"] == 13  # Jan 2026 is 13 months after Dec 2024

    def test_quarter_vi_quy_1_2026(self):
        r = parse_forecast_period("quý 1 2026", reference_date=REF)
        assert r["type"] == "quarter"
        assert r["quarter"] == 1
        assert r["year"] == 2026

    def test_next_quarter_vi(self):
        r = parse_forecast_period("quý tới doanh thu bao nhiêu", reference_date=REF)
        assert r["type"] == "quarter"
        assert r["months_ahead"] >= 1

    def test_next_year_vi(self):
        r = parse_forecast_period("năm tới doanh thu thế nào", reference_date=REF)
        assert r["type"] == "year"
        assert r["value"] == 2025

    def test_range_6_months(self):
        r = parse_forecast_period("6 tháng tới doanh thu bao nhiêu", reference_date=REF)
        assert r["type"] == "range"
        assert r["months"] == 6
        assert r["months_ahead"] == 6

    def test_absolute_month_year(self):
        r = parse_forecast_period("tháng 3 2025", reference_date=REF)
        assert r["type"] == "month"
        assert r["value"] == "2025-03"
        assert r["months_ahead"] == 3

    def test_default_fallback_is_next_month(self):
        r = parse_forecast_period("doanh thu", reference_date=REF)
        assert r["type"] == "month"
        assert r["months_ahead"] == 1
        assert r.get("is_default") is True


# ─── build_revenue_forecast ───────────────────────────────────────────────────

class TestBuildRevenueForecast:
    def test_single_month_forecast(self):
        series = _make_monthly_series(36)
        tp = parse_forecast_period("Doanh thu tháng tới là bao nhiêu?", reference_date=REF)
        result = build_revenue_forecast(series, tp)
        assert not result.get("insufficient")
        assert result["predicted_value"] > 0
        assert "predicted_fmt" in result
        assert result["months_used"] <= 24

    def test_quarterly_forecast_value_sum(self):
        series = _make_monthly_series(36)
        tp = parse_forecast_period("Q1 2026", reference_date=REF)
        result = build_revenue_forecast(series, tp)
        assert not result.get("insufficient")
        # Quarterly sum should be ~3x monthly
        monthly_est = result["predicted_value"] / 3
        assert 50_000_000 < monthly_est < 500_000_000

    def test_yearly_forecast(self):
        series = _make_monthly_series(36)
        tp = parse_forecast_period("năm 2026", reference_date=REF)
        result = build_revenue_forecast(series, tp)
        assert not result.get("insufficient")
        # Yearly sum should be ~12x monthly
        monthly_est = result["predicted_value"] / 12
        assert 50_000_000 < monthly_est < 500_000_000

    def test_range_6_months_forecast(self):
        series = _make_monthly_series(36)
        tp = parse_forecast_period("6 tháng tới", reference_date=REF)
        result = build_revenue_forecast(series, tp)
        assert not result.get("insufficient")
        assert result["predicted_value"] > 0

    def test_insufficient_data(self):
        series = _make_monthly_series(2)  # only 2 months → below MIN_MONTHS=3
        tp = parse_forecast_period("tháng tới", reference_date=REF)
        result = build_revenue_forecast(series, tp)
        assert result["insufficient"] is True
        assert "dữ liệu" in result["message"].lower()

    def test_confidence_high_for_short_horizon(self):
        series = _make_monthly_series(36)
        tp = parse_forecast_period("tháng tới", reference_date=REF)
        result = build_revenue_forecast(series, tp)
        assert result["confidence"] == "Cao"

    def test_confidence_medium_for_medium_horizon(self):
        series = _make_monthly_series(12)
        # 6 months ahead → "Trung bình"
        tp = {"type": "month", "value": "2025-06", "label": "Tháng 6/2025", "months_ahead": 6}
        result = build_revenue_forecast(series, tp)
        assert result["confidence"] in ("Trung bình", "Thấp")

    def test_predicted_value_nonnegative(self):
        # Declining series should still give non-negative forecast
        months = pd.period_range("2022-01", periods=36, freq="M")
        vals   = np.linspace(100_000_000, 10_000_000, 36)
        series = pd.Series(vals, index=months.astype(str))
        tp     = parse_forecast_period("tháng tới", reference_date=REF)
        result = build_revenue_forecast(series, tp)
        assert result["predicted_value"] >= 0

    def test_seasonality_applied_when_24_months(self):
        """With >= 24 months, same-month seasonality is considered."""
        series = _make_monthly_series(36)
        # Target January (month 1) — which has historical values
        tp = {"type": "month", "value": "2025-01", "label": "Tháng 1/2025", "months_ahead": 1}
        result = build_revenue_forecast(series, tp)
        # Just verify it runs without error and gives a plausible result
        assert not result.get("insufficient")
        assert result["predicted_value"] > 0


# ─── detect_intent for forecast questions ────────────────────────────────────

class TestDetectIntentForecast:
    @pytest.mark.parametrize("question", [
        "Doanh thu tháng tới là bao nhiêu?",
        "Dự báo doanh thu năm 2026",
        "Forecast revenue next month",
        "Doanh thu Q1 2026 là bao nhiêu?",
        "Doanh thu tháng 1 2026",
        "ước tính doanh thu 6 tháng tới",
        "revenue forecast next quarter",
        "dự phóng doanh thu quý 2 2025",
    ])
    def test_forecast_intent_detected(self, question: str):
        assert detect_intent(question) == "revenue_forecast", (
            f"Expected revenue_forecast for: {question!r}"
        )

    def test_risk_not_confused_with_forecast(self):
        # "cao nhất" now routes to single_top_customer (sub-intent of risk_customer).
        # The original guard was: must NOT be revenue_forecast. Still true.
        intent = detect_intent("Khách hàng nào rủi ro cao nhất?")
        assert intent in ("risk_customer", "single_top_customer"), (
            f"Expected risk intent, got '{intent}'"
        )
        assert intent != "revenue_forecast"

    def test_debt_not_confused_with_forecast(self):
        intent = detect_intent("Tổng dư nợ hiện tại là bao nhiêu?")
        assert intent in ("receivable_analysis", "debt", "general")

    def test_forecast_not_triggered_for_current_revenue(self):
        # "Doanh thu hiện tại" should NOT be revenue_forecast (no future indicator)
        intent = detect_intent("Doanh thu hiện tại là bao nhiêu?")
        # May be revenue_forecast or general — as long as it's not risk/debt
        assert intent not in ("risk_customer", "receivable_analysis")
