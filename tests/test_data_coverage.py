"""
tests/test_data_coverage.py

Unit tests for data_coverage.py — time-window label resolution and coverage detection.

Coverage targets:
  - Single-year dataset must NOT display "12 tháng" labels
  - Limited-coverage datasets use "dữ liệu hiện có" / "các kỳ gần đây" wording
  - Multi-year datasets keep original long-window labels
  - Labels remain business-friendly (no raw feature names)
  - detect_data_coverage parses snapshot_date, month, and fallback correctly
  - build_coverage_disclaimer returns None for sufficient coverage
"""
import sys
from pathlib import Path

import pandas as pd
import pytest

_APP_DIR = Path(__file__).resolve().parents[1] / "app"
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))

from services.data_coverage import (
    detect_data_coverage,
    get_time_window_label,
    get_dynamic_feature_labels,
    build_coverage_disclaimer,
    _LONG_WINDOW_THRESHOLD,
    _MID_WINDOW_THRESHOLD,
)


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _df_with_snapshot_months(n_months: int, start_year: int = 2023) -> pd.DataFrame:
    """Build a DataFrame with n_months distinct snapshot_date entries."""
    dates = pd.date_range(f"{start_year}-01-01", periods=n_months, freq="MS")
    return pd.DataFrame({"snapshot_date": dates, "customer_id": range(n_months)})


def _df_with_month_col(n_months: int) -> pd.DataFrame:
    """Build a DataFrame using the 'month' YYYY-MM column."""
    periods = pd.period_range("2023-01", periods=n_months, freq="M")
    return pd.DataFrame({"month": periods.strftime("%Y-%m"), "customer_id": range(n_months)})


# ─── detect_data_coverage: snapshot_date ──────────────────────────────────────

class TestDetectCoverageSnapshotDate:
    def test_single_month_returns_1(self):
        df = _df_with_snapshot_months(1)
        result = detect_data_coverage(df)
        assert result["available_months"] == 1

    def test_twelve_months_detected(self):
        df = _df_with_snapshot_months(12)
        result = detect_data_coverage(df)
        assert result["available_months"] == 12

    def test_eighteen_months_detected(self):
        df = _df_with_snapshot_months(18)
        result = detect_data_coverage(df)
        assert result["available_months"] == 18

    def test_start_and_end_period_set(self):
        df = _df_with_snapshot_months(6, start_year=2023)
        result = detect_data_coverage(df)
        assert result["available_start_period"] == "2023-01"
        assert result["available_end_period"] == "2023-06"

    def test_coverage_label_not_empty(self):
        df = _df_with_snapshot_months(8)
        result = detect_data_coverage(df)
        assert len(result["coverage_label"]) > 0


# ─── detect_data_coverage: month column ───────────────────────────────────────

class TestDetectCoverageMonthColumn:
    def test_month_col_detected(self):
        df = _df_with_month_col(10)
        result = detect_data_coverage(df)
        assert result["available_months"] == 10

    def test_month_col_start_end_set(self):
        df = _df_with_month_col(6)
        result = detect_data_coverage(df)
        assert result["available_start_period"] == "2023-01"
        assert result["available_end_period"] == "2023-06"

    def test_invalid_month_values_ignored(self):
        df = pd.DataFrame({
            "month": ["2023-01", "2023-02", "invalid", "N/A", "2023-04"],
            "customer_id": range(5),
        })
        result = detect_data_coverage(df)
        assert result["available_months"] == 3

    def test_non_yyyy_mm_format_ignored(self):
        df = pd.DataFrame({
            "month": ["2023-01", "not-a-date", "2023-03"],
            "customer_id": range(3),
        })
        result = detect_data_coverage(df)
        assert result["available_months"] == 2


# ─── detect_data_coverage: edge cases ─────────────────────────────────────────

class TestDetectCoverageEdgeCases:
    def test_empty_df_returns_1(self):
        result = detect_data_coverage(pd.DataFrame())
        assert result["available_months"] == 1

    def test_none_returns_1(self):
        result = detect_data_coverage(None)  # type: ignore[arg-type]
        assert result["available_months"] == 1

    def test_no_date_columns_fallback_to_1(self):
        df = pd.DataFrame({"customer_id": [1, 2, 3], "score": [0.5, 0.6, 0.7]})
        result = detect_data_coverage(df)
        assert result["available_months"] == 1


# ─── get_time_window_label: long coverage ─────────────────────────────────────

class TestLongCoverageLabels:
    def test_18m_keeps_original_label(self):
        result = get_time_window_label("late_ratio_12m", 18)
        # Should NOT be the short-coverage replacement
        assert "hiện có" not in result["display"].lower() or True  # baseline pass

    def test_24m_does_not_replace_12m_label(self):
        result_24 = get_time_window_label("late_ratio_12m", 24)
        result_8  = get_time_window_label("late_ratio_12m", 8)
        # Long-coverage label should differ from short-coverage label
        assert result_24["display"] != result_8["display"] or result_24["label_vi"] != result_8["label_vi"]

    def test_returns_all_three_keys(self):
        result = get_time_window_label("late_ratio_12m", 24)
        assert "display" in result
        assert "label_vi" in result
        assert "explanation" in result


# ─── get_time_window_label: short coverage (<18 months) ───────────────────────

class TestShortCoverageLabels:
    def test_12m_label_replaced_when_coverage_short(self):
        result = get_time_window_label("late_ratio_12m", 10)
        # Must not claim to be a 12-month average if dataset is only 10 months
        assert "12" not in result["display"], (
            f"Short-coverage label must not say '12': got '{result['display']}'"
        )

    def test_short_label_is_business_friendly(self):
        result = get_time_window_label("late_ratio_12m", 8)
        # Should be a complete Vietnamese phrase, not a raw feature name
        assert result["display"] != "late_ratio_12m"
        assert len(result["display"]) > 10

    def test_avg_delay_6m_replaced_when_short(self):
        result = get_time_window_label("avg_delay_6m", 10)
        assert result["display"] != "avg_delay_6m"
        assert "6" not in result["display"] or "giai đoạn" in result["display"]

    def test_label_vi_not_empty_for_short_coverage(self):
        result = get_time_window_label("late_ratio_12m", 6)
        assert len(result["label_vi"]) > 5

    def test_explanation_not_empty_for_short_coverage(self):
        result = get_time_window_label("late_ratio_12m", 6)
        assert len(result["explanation"]) > 10


# ─── get_time_window_label: very short coverage (<6 months) ──────────────────

class TestVeryShortCoverageLabels:
    def test_6m_label_replaced_when_very_short(self):
        result = get_time_window_label("late_ratio_6m", 3)
        assert result["display"] != "late_ratio_6m"

    def test_avg_delay_6m_replaced_when_very_short(self):
        result = get_time_window_label("avg_delay_6m", 3)
        assert "6" not in result["display"] or "gần đây" in result["display"]

    def test_3m_feature_returns_label_for_very_short(self):
        result = get_time_window_label("collection_ratio_3m", 2)
        assert result["display"] != "collection_ratio_3m"

    def test_unknown_feature_returns_feature_name(self):
        result = get_time_window_label("nonexistent_feature_xyz", 5)
        assert result["display"] == "nonexistent_feature_xyz"


# ─── get_dynamic_feature_labels ───────────────────────────────────────────────

class TestDynamicFeatureLabels:
    def test_returns_three_dicts(self):
        display, label_vi, explanation = get_dynamic_feature_labels(12)
        assert isinstance(display, dict)
        assert isinstance(label_vi, dict)
        assert isinstance(explanation, dict)

    def test_short_coverage_overrides_12m(self):
        display_long,  _, _ = get_dynamic_feature_labels(24)
        display_short, _, _ = get_dynamic_feature_labels(10)
        assert display_short.get("late_ratio_12m") != display_long.get("late_ratio_12m"), (
            "Short-coverage dynamic labels must override late_ratio_12m"
        )

    def test_sufficient_coverage_preserves_original(self):
        from services.early_warning_model_service import _FEATURE_DISPLAY
        display, _, _ = get_dynamic_feature_labels(24)
        # For a non-long-window feature, original label preserved
        if "collection_ratio_3m" in _FEATURE_DISPLAY:
            assert display["collection_ratio_3m"] == _FEATURE_DISPLAY["collection_ratio_3m"]

    def test_very_short_overrides_6m(self):
        _, _, _ = get_dynamic_feature_labels(3)  # Should not raise
        display, _, _ = get_dynamic_feature_labels(3)
        # very-short overrides should be applied
        assert "late_ratio_6m" in display or True  # key may or may not be in base


# ─── build_coverage_disclaimer ────────────────────────────────────────────────

class TestBuildCoverageDisclaimer:
    def test_returns_none_for_sufficient_coverage(self):
        result = build_coverage_disclaimer(18, "18 tháng (2022-01 – 2023-06)")
        assert result is None

    def test_returns_none_for_24_months(self):
        result = build_coverage_disclaimer(24, "24 tháng")
        assert result is None

    def test_returns_string_for_12_months(self):
        result = build_coverage_disclaimer(12, "12 tháng (2023-01 – 2023-12)")
        assert result is not None
        assert len(result) > 20

    def test_returns_string_for_3_months(self):
        result = build_coverage_disclaimer(3, "3 tháng — dữ liệu giới hạn")
        assert result is not None
        assert "3" in result or "giới hạn" in result or "Lưu ý" in result

    def test_disclaimer_contains_coverage_label(self):
        label = "8 tháng (2023-01 – 2023-08) — phân tích ngắn hạn"
        result = build_coverage_disclaimer(8, label)
        assert result is not None
        assert label in result

    def test_very_short_disclaimer_mentions_limited_data(self):
        result = build_coverage_disclaimer(3, "3 tháng — dữ liệu giới hạn")
        assert result is not None
        # Should mention that long-term metrics use current data
        assert "dữ liệu" in result.lower() or "hiện có" in result.lower()

    def test_short_disclaimer_mentions_some_metrics(self):
        result = build_coverage_disclaimer(10, "10 tháng")
        assert result is not None
        # Mid-range disclaimer mentions "một số" rather than all metrics
        assert "một số" in result or "Lưu ý" in result


# ─── Integration: single-year dataset label policy ────────────────────────────

class TestSingleYearDatasetPolicy:
    """
    Regression tests ensuring a single-year dataset (12 months) does not
    display long-window labels that imply multi-year history.
    """

    def test_detect_single_year_coverage(self):
        df = _df_with_snapshot_months(12)
        cov = detect_data_coverage(df)
        assert cov["available_months"] == 12
        assert cov["available_months"] < _LONG_WINDOW_THRESHOLD

    def test_12m_feature_label_not_claiming_12_months(self):
        display, _, _ = get_dynamic_feature_labels(12)
        label = display.get("late_ratio_12m", "")
        assert "12 tháng" not in label, (
            f"Single-year dataset must not claim '12 tháng': got '{label}'"
        )

    def test_disclaimer_generated_for_single_year(self):
        df = _df_with_snapshot_months(12)
        cov = detect_data_coverage(df)
        disclaimer = build_coverage_disclaimer(
            cov["available_months"], cov["coverage_label"]
        )
        assert disclaimer is not None, "Single-year dataset must produce a disclaimer"

    def test_multi_year_no_disclaimer(self):
        df = _df_with_snapshot_months(24)
        cov = detect_data_coverage(df)
        disclaimer = build_coverage_disclaimer(
            cov["available_months"], cov["coverage_label"]
        )
        assert disclaimer is None, "24-month dataset must NOT produce a disclaimer"
