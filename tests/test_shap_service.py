"""Unit tests for shap_service — mocked file I/O."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from services.shap_service import (
    SHAP_FEATURES,
    _FEATURE_LABELS,
    get_beeswarm_data,
    get_dependence_data,
    get_global_bar_data,
)


# ── constants ─────────────────────────────────────────────────────────────────

class TestConstants:
    def test_shap_features_count(self):
        assert len(SHAP_FEATURES) == 12

    def test_feature_labels_complete(self):
        for feat in SHAP_FEATURES:
            assert feat in _FEATURE_LABELS, f"No label for '{feat}'"

    def test_no_future_keywords(self):
        for feat in SHAP_FEATURES:
            assert "next" not in feat and "lead" not in feat


# ── get_global_bar_data ───────────────────────────────────────────────────────

class TestGetGlobalBarData:
    def test_empty_when_no_file(self, mocker):
        mocker.patch("services.shap_service._load_df", return_value=pd.DataFrame())
        assert get_global_bar_data("CMP_1") == []

    def test_empty_when_missing_columns(self, mocker):
        mocker.patch("services.shap_service._load_df",
                     return_value=pd.DataFrame({"x": [1]}))
        assert get_global_bar_data("CMP_1") == []

    def test_sorted_descending_by_mean_abs_shap(self, mocker):
        df = pd.DataFrame({
            "feature":      ["late_ratio_3m", "avg_delay_3m", "overdue_amt_3m"],
            "mean_abs_shap": [0.05, 0.15, 0.08],
            "mean_shap":     [0.03, 0.10, 0.05],
        })
        mocker.patch("services.shap_service._load_df", return_value=df)
        result = get_global_bar_data("CMP_1")

        assert len(result) == 3
        assert result[0]["feature"] == "avg_delay_3m"
        assert result[0]["rank"] == 1
        assert result[1]["feature"] == "overdue_amt_3m"
        assert result[2]["feature"] == "late_ratio_3m"

    def test_label_lookup(self, mocker):
        df = pd.DataFrame({
            "feature":      ["late_ratio_3m"],
            "mean_abs_shap": [0.1],
            "mean_shap":     [0.05],
        })
        mocker.patch("services.shap_service._load_df", return_value=df)
        result = get_global_bar_data("CMP_1")
        assert result[0]["label"] == "Tỷ lệ trễ 3T"

    def test_unknown_feature_uses_feature_name_as_label(self, mocker):
        df = pd.DataFrame({
            "feature":      ["custom_metric"],
            "mean_abs_shap": [0.05],
            "mean_shap":     [0.02],
        })
        mocker.patch("services.shap_service._load_df", return_value=df)
        result = get_global_bar_data("CMP_1")
        assert result[0]["label"] == "custom_metric"

    def test_output_has_required_keys(self, mocker):
        df = pd.DataFrame({
            "feature":      ["late_ratio_3m"],
            "mean_abs_shap": [0.1],
            "mean_shap":     [0.05],
        })
        mocker.patch("services.shap_service._load_df", return_value=df)
        row = get_global_bar_data("CMP_1")[0]
        for key in ("rank", "feature", "label", "mean_abs_shap", "mean_shap"):
            assert key in row

    def test_handles_missing_mean_shap_column(self, mocker):
        df = pd.DataFrame({
            "feature":      ["late_ratio_3m"],
            "mean_abs_shap": [0.1],
        })
        mocker.patch("services.shap_service._load_df", return_value=df)
        result = get_global_bar_data("CMP_1")
        assert len(result) == 1


# ── get_beeswarm_data ─────────────────────────────────────────────────────────

class TestGetBeeswarmData:
    def test_empty_when_no_file(self, mocker):
        mocker.patch("services.shap_service._load_df", return_value=pd.DataFrame())
        assert get_beeswarm_data("CMP_1") == []

    def test_empty_when_no_shap_columns(self, mocker):
        df = pd.DataFrame({"customer_id": ["C1"], "predicted_prob": [0.5]})
        mocker.patch("services.shap_service._load_df", return_value=df)
        assert get_beeswarm_data("CMP_1") == []

    def test_long_format_expansion(self, mocker):
        df = pd.DataFrame({
            "customer_id":        ["C1"],
            "predicted_prob":     [0.7],
            "shap_late_ratio_3m": [0.12],
            "shap_avg_delay_3m":  [0.07],
        })
        mocker.patch("services.shap_service._load_df", return_value=df)
        result = get_beeswarm_data("CMP_1")

        assert len(result) == 2
        features = {r["feature"] for r in result}
        assert "late_ratio_3m" in features
        assert "avg_delay_3m" in features

    def test_row_has_required_keys(self, mocker):
        df = pd.DataFrame({
            "customer_id":        ["C1"],
            "predicted_prob":     [0.7],
            "shap_late_ratio_3m": [0.12],
        })
        mocker.patch("services.shap_service._load_df", return_value=df)
        row = get_beeswarm_data("CMP_1")[0]
        for key in ("feature", "label", "shap_value", "predicted_prob", "customer_id"):
            assert key in row

    def test_values_rounded(self, mocker):
        df = pd.DataFrame({
            "customer_id":        ["C1"],
            "predicted_prob":     [0.123456789],
            "shap_late_ratio_3m": [0.123456789],
        })
        mocker.patch("services.shap_service._load_df", return_value=df)
        row = get_beeswarm_data("CMP_1")[0]
        assert len(str(row["shap_value"]).split(".")[-1]) <= 6

    def test_max_rows_sampling(self, mocker):
        df = pd.DataFrame({
            "customer_id":        [f"C{i}" for i in range(300)],
            "predicted_prob":     [0.5] * 300,
            "shap_late_ratio_3m": [0.1] * 300,
        })
        mocker.patch("services.shap_service._load_df", return_value=df)
        result = get_beeswarm_data("CMP_1", max_rows=50)
        assert len(result) == 50

    def test_label_is_vietnamese(self, mocker):
        df = pd.DataFrame({
            "customer_id":        ["C1"],
            "predicted_prob":     [0.5],
            "shap_late_ratio_3m": [0.1],
        })
        mocker.patch("services.shap_service._load_df", return_value=df)
        result = get_beeswarm_data("CMP_1")
        assert result[0]["label"] == "Tỷ lệ trễ 3T"


# ── get_dependence_data ───────────────────────────────────────────────────────

class TestGetDependenceData:
    def test_unknown_feature_returns_empty(self, mocker):
        result = get_dependence_data("CMP_1", "nonexistent_xyz")
        assert result == []

    def test_empty_when_no_file(self, mocker):
        mocker.patch("services.shap_service._load_df", return_value=pd.DataFrame())
        assert get_dependence_data("CMP_1", "late_ratio_3m") == []

    def test_empty_when_shap_col_missing(self, mocker):
        df = pd.DataFrame({"customer_id": ["C1"], "predicted_prob": [0.5]})
        mocker.patch("services.shap_service._load_df", return_value=df)
        assert get_dependence_data("CMP_1", "late_ratio_3m") == []

    def test_correct_output_structure(self, mocker):
        df = pd.DataFrame({
            "customer_id":        ["C1", "C2"],
            "customer_name":      ["KH A", "KH B"],
            "predicted_prob":     [0.8, 0.3],
            "shap_late_ratio_3m": [0.15, -0.05],
        })
        mocker.patch("services.shap_service._load_df", return_value=df)
        result = get_dependence_data("CMP_1", "late_ratio_3m")

        assert len(result) == 2
        row = result[0]
        for key in ("feature", "label", "shap_value", "predicted_prob",
                    "customer_id", "customer_name"):
            assert key in row
        assert row["feature"] == "late_ratio_3m"
        assert row["label"] == "Tỷ lệ trễ 3T"

    def test_all_shap_features_accepted(self, mocker):
        for feat in SHAP_FEATURES:
            df = pd.DataFrame({
                "customer_id":         ["C1"],
                "predicted_prob":      [0.5],
                f"shap_{feat}":        [0.1],
            })
            mocker.patch("services.shap_service._load_df", return_value=df)
            result = get_dependence_data("CMP_1", feat)
            assert len(result) == 1, f"Failed for feature '{feat}'"


# ── _load_df direct test ──────────────────────────────────────────────────────

class TestLoadDf:
    def test_returns_empty_when_file_missing(self, mocker, tmp_path):
        mocker.patch("services.shap_service.get_company_path",
                     return_value=str(tmp_path / "nonexistent.csv"))
        from services.shap_service import _load_df
        result = _load_df("CMP_1", "gold/shap_global.csv")
        assert result.empty

    def test_reads_csv_when_exists(self, mocker, tmp_path):
        csv = tmp_path / "shap_global.csv"
        csv.write_text("feature,mean_abs_shap\nlate_ratio_3m,0.1\n")
        mocker.patch("services.shap_service.get_company_path", return_value=str(csv))
        from services.shap_service import _load_df
        result = _load_df("CMP_1", "gold/shap_global.csv")
        assert len(result) == 1
        assert result.iloc[0]["feature"] == "late_ratio_3m"
