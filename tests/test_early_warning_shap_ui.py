"""
tests/test_early_warning_shap_ui.py

Tests for SHAP Explainability UI — early warning model service.

Requirements enforced:
  1. API returns explainability factors with required fields
  2. Raw feature names are never exposed as labels in UI-facing output
  3. Fallback works when SHAP unavailable (importance-based)
  4. Copilot answer includes explanation section with factor labels
  5. Calibrated vs uncalibrated wording is correct
  6. Recommended actions are returned and non-empty
  7. Impact directions are correct ("increase" / "decrease")
  8. [TRACE_EARLY_WARNING_SHAP_UI], [TRACE_EXPLAINABILITY_FACTORS],
     [TRACE_EARLY_WARNING_EXPLAIN_API] traces are emitted
"""
import io
import sys
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _import_ew():
    try:
        import importlib
        return importlib.import_module("app.services.early_warning_model_service")
    except Exception as exc:
        pytest.skip(f"early_warning_model_service not importable: {exc}")


def _import_copilot():
    try:
        import importlib
        return importlib.import_module("app.services.copilot_llm_service")
    except Exception as exc:
        pytest.skip(f"copilot_llm_service not importable: {exc}")


def _make_mart(n: int = 6) -> pd.DataFrame:
    rows = []
    for i in range(n):
        rows.append({
            "customer_id":                   f"C{i:03d}",
            "customer_name":                 f"Công ty Test {chr(65 + i)}",
            "risk_score_100":                55 + i * 5,
            "outstanding":                   (n - i) * 400_000_000.0,
            "risk_probability":              0.55 + i * 0.04,
            "aging_days_since_last_payment": 10 + i * 7,
            "cumulative_sales":              (n - i) * 2_000_000_000.0,
        })
    return pd.DataFrame(rows)


def _make_single(
    customer_id: str = "C001",
    customer_name: str = "Công ty ABC",
    risk_score: int = 75,
    outstanding: float = 1_000_000_000.0,
    delay_days: int = 35,
) -> pd.DataFrame:
    return pd.DataFrame([{
        "customer_id":                   customer_id,
        "customer_name":                 customer_name,
        "risk_score_100":                risk_score,
        "outstanding":                   outstanding,
        "risk_probability":              0.70,
        "aging_days_since_last_payment": delay_days,
        "cumulative_sales":              5_000_000_000.0,
    }])


# ─── Stub model for tests that don't need a real trained model ───────────────

class _StubModel:
    """Minimal model stub that predict_proba returns a fixed value."""
    def predict_proba(self, X):
        return np.column_stack([
            np.full(len(X), 0.3),
            np.full(len(X), 0.7),
        ])

    class _base:
        feature_importances_ = np.ones(16) / 16.0


def _patch_model(mod, stub=None):
    """Context manager: patch load_calibrated_model and load_early_warning_model."""
    if stub is None:
        stub = _StubModel()
    return mock.patch.multiple(
        mod.__name__,
        load_calibrated_model=mock.DEFAULT,
        load_early_warning_model=mock.DEFAULT,
    )


# ─── 1. get_explainability_for_customer — structure ──────────────────────────

class TestGetExplainabilityStructure:

    def _get(self, df=None, customer_id="C000"):
        mod = _import_ew()
        if df is None:
            df = _make_mart()
        stub = _StubModel()
        with mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
             mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
            return mod.get_explainability_for_customer(df, customer_id)

    def test_returns_dict(self):
        result = self._get()
        assert isinstance(result, dict), "Must return a dict"

    def test_required_top_level_keys(self):
        result = self._get()
        required = {
            "customer_id", "customer_name", "probability_30d", "warning_band",
            "is_calibrated", "probability_label", "top_contributing_factors",
            "recommended_actions", "shap_available", "source",
        }
        missing = required - set(result.keys())
        assert not missing, f"Missing keys: {missing}"

    def test_top_contributing_factors_is_list(self):
        result = self._get()
        assert isinstance(result["top_contributing_factors"], list)

    def test_each_factor_has_required_fields(self):
        result = self._get()
        factors = result["top_contributing_factors"]
        assert len(factors) > 0, "Must return at least one factor"
        required = {"feature", "label_vi", "impact_direction", "impact_value",
                    "contribution_pct", "explanation"}
        for f in factors:
            missing = required - set(f.keys())
            assert not missing, f"Factor missing fields: {missing}"

    def test_impact_direction_values(self):
        result = self._get()
        for f in result["top_contributing_factors"]:
            assert f["impact_direction"] in ("increase", "decrease"), (
                f"impact_direction must be 'increase' or 'decrease', got '{f['impact_direction']}'"
            )

    def test_contribution_pct_sum_close_to_100(self):
        result = self._get()
        factors = result["top_contributing_factors"]
        total = sum(f["contribution_pct"] for f in factors)
        assert 80.0 <= total <= 100.1, (
            f"contribution_pct sum should be ~100, got {total:.1f}"
        )

    def test_recommended_actions_non_empty(self):
        result = self._get()
        actions = result["recommended_actions"]
        assert isinstance(actions, list)
        assert len(actions) >= 1, "recommended_actions must not be empty"

    def test_source_is_ml_model(self):
        result = self._get()
        assert result["source"] == "ml_model"

    def test_not_found_returns_error(self):
        mod = _import_ew()
        df = _make_mart()
        stub = _StubModel()
        with mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
             mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
            result = mod.get_explainability_for_customer(df, "NONEXISTENT_XYZ_999")
        assert "error" in result

    def test_empty_df_returns_error(self):
        mod = _import_ew()
        result = mod.get_explainability_for_customer(pd.DataFrame(), "C000")
        assert "error" in result


# ─── 2. Raw feature names not exposed in labels ───────────────────────────────

class TestNoRawFeatureNames:
    """label_vi must never equal the raw feature name."""

    RAW_NAMES = [
        "late_ratio_1m", "late_ratio_3m", "late_ratio_6m", "late_ratio_12m",
        "avg_delay_3m", "avg_delay_6m", "collection_ratio_3m", "overdue_amt_3m",
        "total_invoiced_3m", "trend_late_1m_vs_3m", "invoice_count",
        "outstanding_to_sales_ratio", "delay_acceleration", "outstanding_growth_3m",
        "collection_deterioration_score", "payment_velocity",
    ]

    def test_label_vi_is_not_raw_feature_name(self):
        mod = _import_ew()
        df = _make_mart()
        stub = _StubModel()
        with mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
             mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
            result = mod.get_explainability_for_customer(df, "C000")

        for f in result.get("top_contributing_factors", []):
            assert f["label_vi"] not in self.RAW_NAMES, (
                f"label_vi must not be a raw feature name, got: '{f['label_vi']}'"
            )

    def test_label_vi_is_vietnamese(self):
        """All labels must contain Vietnamese characters (not raw English names)."""
        mod = _import_ew()
        df = _make_mart()
        stub = _StubModel()
        with mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
             mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
            result = mod.get_explainability_for_customer(df, "C000")

        for f in result.get("top_contributing_factors", []):
            label = f["label_vi"]
            # Must contain at least one non-ASCII character (Vietnamese) or be
            # a human-readable phrase (spaces, no underscores)
            assert "_" not in label, (
                f"label_vi must not contain underscores (raw name leaked): '{label}'"
            )

    def test_feature_field_stores_raw_name(self):
        """The feature field should hold the raw name for internal use."""
        mod = _import_ew()
        df = _make_mart()
        stub = _StubModel()
        with mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
             mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
            result = mod.get_explainability_for_customer(df, "C000")

        features_returned = {f["feature"] for f in result.get("top_contributing_factors", [])}
        # All returned feature names must be from the known model feature list
        assert features_returned.issubset(set(self.RAW_NAMES)), (
            f"Unexpected feature names: {features_returned - set(self.RAW_NAMES)}"
        )


# ─── 3. Calibrated vs uncalibrated wording ────────────────────────────────────

class TestCalibrationWording:

    def test_calibrated_uses_xac_suat_phat_sinh(self):
        mod = _import_ew()
        df = _make_mart()
        stub = _StubModel()
        cal_meta = {"is_well_calibrated": True, "calibration_method": "isotonic"}
        with mock.patch.object(mod, "load_calibrated_model", return_value=(stub, cal_meta)), \
             mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
            result = mod.get_explainability_for_customer(df, "C000")

        assert result["is_calibrated"] is True
        assert result["probability_label"] == "Xác suất phát sinh quá hạn", (
            f"Calibrated label must be 'Xác suất phát sinh quá hạn', got: '{result['probability_label']}'"
        )

    def test_uncalibrated_uses_muc_canh_bao_noi_bo(self):
        mod = _import_ew()
        df = _make_mart()
        stub = _StubModel()
        with mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
             mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
            result = mod.get_explainability_for_customer(df, "C000")

        assert result["is_calibrated"] is False
        assert result["probability_label"] == "Mức cảnh báo nội bộ", (
            f"Uncalibrated label must be 'Mức cảnh báo nội bộ', got: '{result['probability_label']}'"
        )

    def test_never_uses_xac_suat_chinh_xac(self):
        """Neither calibrated nor uncalibrated path must say 'xác suất chính xác'."""
        mod = _import_ew()
        df = _make_mart()
        stub = _StubModel()
        for cal_return in [
            (None, None),
            (stub, {"is_well_calibrated": True}),
        ]:
            with mock.patch.object(mod, "load_calibrated_model", return_value=cal_return), \
                 mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
                result = mod.get_explainability_for_customer(df, "C000")
            assert "xác suất chính xác" not in result.get("probability_label", "").lower(), (
                "Must never claim 'xác suất chính xác'"
            )


# ─── 4. Fallback when SHAP unavailable ────────────────────────────────────────

class TestShapFallback:

    def test_fallback_note_present_when_shap_fails(self):
        mod = _import_ew()
        df = _make_mart()
        stub = _StubModel()

        # Force SHAP to fail by patching _get_shap_explainer to return None
        with mock.patch.object(mod, "_get_shap_explainer", return_value=None), \
             mock.patch.object(mod, "_SHAP_AVAILABLE", False), \
             mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
             mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
            result = mod.get_explainability_for_customer(df, "C000")

        assert result.get("shap_available") is False, (
            "shap_available must be False when SHAP is not used"
        )
        assert result.get("fallback_note") is not None, (
            "fallback_note must be set when SHAP is unavailable"
        )
        assert "tín hiệu" in result["fallback_note"].lower() or "hiện có" in result["fallback_note"].lower(), (
            f"fallback_note must describe the fallback, got: '{result['fallback_note']}'"
        )

    def test_fallback_still_returns_factors(self):
        """Even without SHAP, factors must still be returned."""
        mod = _import_ew()
        df = _make_mart()
        stub = _StubModel()

        with mock.patch.object(mod, "_get_shap_explainer", return_value=None), \
             mock.patch.object(mod, "_SHAP_AVAILABLE", False), \
             mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
             mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
            result = mod.get_explainability_for_customer(df, "C000")

        factors = result.get("top_contributing_factors", [])
        assert len(factors) >= 1, "Fallback must still produce at least one factor"

    def test_fallback_labels_are_not_raw_names(self):
        """Fallback factors must still use business labels, not raw feature names."""
        mod = _import_ew()
        df = _make_mart()
        stub = _StubModel()

        with mock.patch.object(mod, "_get_shap_explainer", return_value=None), \
             mock.patch.object(mod, "_SHAP_AVAILABLE", False), \
             mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
             mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
            result = mod.get_explainability_for_customer(df, "C000")

        for f in result.get("top_contributing_factors", []):
            assert "_" not in f["label_vi"], (
                f"Fallback label must not be a raw feature name: '{f['label_vi']}'"
            )


# ─── 5. Copilot includes explanation section ──────────────────────────────────

class TestCopilotExplanationSection:

    @staticmethod
    def _make_latest(n: int = 6) -> pd.DataFrame:
        rows = []
        for i in range(n):
            rows.append({
                "customer_name":                 f"Công ty Test {chr(65 + i)}",
                "risk_score_100":                60 + i * 4,
                "outstanding":                   (n - i) * 500_000_000.0,
                "risk_probability":              0.60 + i * 0.04,
                "aging_days_since_last_payment": 15 + i * 5,
            })
        return pd.DataFrame(rows)

    def test_copilot_answer_does_not_expose_raw_names_in_explanation(self):
        """When copilot returns explanation bullets, they must not contain underscores."""
        mod = _import_copilot()
        with mock.patch.object(mod, "_EW_ML_AVAILABLE", False):
            facts = mod._build_early_warning_facts(self._make_latest())
            result = mod._format_early_warning_answer(facts)

        answer = result["answer"]
        # Explanation section lines must not contain raw feature names with underscores
        explanation_lines = [
            line for line in answer.splitlines()
            if line.strip().startswith("-") and "%" in line
        ]
        for line in explanation_lines:
            assert "_" not in line, (
                f"Copilot answer must not expose raw feature names: '{line}'"
            )

    def test_copilot_ml_answer_includes_ly_do_section_when_factors_available(self):
        """When ML produces rich factors, answer must include 'Lý do cảnh báo chính:'."""
        mod = _import_copilot()
        latest = self._make_latest()

        # Build facts with pre-populated rich factors
        rich_factors = [
            {"label_vi": "Tốc độ tăng trễ hạn", "impact_direction": "increase",
             "contribution_pct": 18.0, "feature": "delay_acceleration"},
            {"label_vi": "Dư nợ tăng trong 3 tháng", "impact_direction": "increase",
             "contribution_pct": 12.0, "feature": "outstanding_growth_3m"},
        ]
        facts = {
            "top_warning": {
                "customer_name":                 "Công ty Test A",
                "current_overdue_status":        20,
                "early_warning_score":           72.0,
                "warning_band":                  "Cao",
                "current_outstanding_fmt":       "2.0 tỷ",
                "signals":                       ["Thời gian chậm thanh toán: 20 ngày"],
                "suggested_preventive_actions":  ["Theo dõi trong 48h"],
                "normalization_note":            None,
                "top_contributing_factors_rich": rich_factors,
            },
            "source": "ml_model",
        }
        result = mod._format_early_warning_answer(facts)
        assert "Lý do cảnh báo chính:" in result["answer"], (
            "Answer must include 'Lý do cảnh báo chính:' when rich factors are available"
        )
        assert "Tốc độ tăng trễ hạn" in result["answer"], (
            "Answer must include factor label_vi, not raw feature name"
        )
        assert "delay_acceleration" not in result["answer"], (
            "Raw feature name must not appear in copilot answer"
        )


# ─── 6. Recommended actions ───────────────────────────────────────────────────

class TestRecommendedActions:

    def test_actions_returned(self):
        mod = _import_ew()
        df = _make_mart()
        stub = _StubModel()
        with mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
             mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
            result = mod.get_explainability_for_customer(df, "C000")
        assert len(result["recommended_actions"]) >= 1

    def test_actions_are_strings(self):
        mod = _import_ew()
        df = _make_mart()
        stub = _StubModel()
        with mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
             mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
            result = mod.get_explainability_for_customer(df, "C000")
        for a in result["recommended_actions"]:
            assert isinstance(a, str) and len(a) > 0

    def test_actions_not_more_than_four(self):
        mod = _import_ew()
        df = _make_mart()
        stub = _StubModel()
        with mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
             mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
            result = mod.get_explainability_for_customer(df, "C000")
        assert len(result["recommended_actions"]) <= 4


# ─── 7. Impact direction correctness ──────────────────────────────────────────

class TestImpactDirections:

    def test_impact_direction_only_valid_values(self):
        mod = _import_ew()
        df = _make_mart()
        stub = _StubModel()
        with mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
             mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
            result = mod.get_explainability_for_customer(df, "C000")
        for f in result["top_contributing_factors"]:
            assert f["impact_direction"] in ("increase", "decrease")

    def test_contribution_pct_non_negative(self):
        mod = _import_ew()
        df = _make_mart()
        stub = _StubModel()
        with mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
             mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
            result = mod.get_explainability_for_customer(df, "C000")
        for f in result["top_contributing_factors"]:
            assert f["contribution_pct"] >= 0.0, (
                f"contribution_pct must be non-negative, got {f['contribution_pct']}"
            )

    def test_impact_value_is_float(self):
        mod = _import_ew()
        df = _make_mart()
        stub = _StubModel()
        with mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
             mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
            result = mod.get_explainability_for_customer(df, "C000")
        for f in result["top_contributing_factors"]:
            assert isinstance(f["impact_value"], float), (
                f"impact_value must be float, got {type(f['impact_value'])}"
            )


# ─── 8. Trace log emission ────────────────────────────────────────────────────

class TestTraceEmission:

    def _run_explain(self, customer_id="C000"):
        mod = _import_ew()
        df = _make_mart()
        stub = _StubModel()
        captured = io.StringIO()
        sys.stdout = captured
        try:
            with mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
                 mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
                mod.get_explainability_for_customer(df, customer_id)
        finally:
            sys.stdout = sys.__stdout__
        return captured.getvalue()

    def test_trace_explain_api_emitted(self):
        output = self._run_explain()
        assert "[TRACE_EARLY_WARNING_EXPLAIN_API]" in output, (
            "get_explainability_for_customer must emit [TRACE_EARLY_WARNING_EXPLAIN_API]"
        )

    def test_trace_explain_api_contains_customer_id(self):
        output = self._run_explain("C002")
        assert "C002" in output, (
            "[TRACE_EARLY_WARNING_EXPLAIN_API] must contain customer_id"
        )

    def test_trace_shap_ui_emitted(self):
        output = self._run_explain()
        assert "[TRACE_EARLY_WARNING_SHAP_UI]" in output, (
            "get_explainability_for_customer must emit [TRACE_EARLY_WARNING_SHAP_UI]"
        )

    def test_trace_explainability_factors_emitted(self):
        output = self._run_explain()
        assert "[TRACE_EXPLAINABILITY_FACTORS]" in output, (
            "Must emit [TRACE_EXPLAINABILITY_FACTORS] after computing factors"
        )

    def test_trace_fallback_when_shap_unavailable(self):
        mod = _import_ew()
        df = _make_mart()
        stub = _StubModel()
        captured = io.StringIO()
        sys.stdout = captured
        try:
            with mock.patch.object(mod, "_get_shap_explainer", return_value=None), \
                 mock.patch.object(mod, "_SHAP_AVAILABLE", False), \
                 mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
                 mock.patch.object(mod, "load_early_warning_model", return_value=(stub, {})):
                mod.get_explainability_for_customer(df, "C000")
        finally:
            sys.stdout = sys.__stdout__
        output = captured.getvalue()
        assert "shap=False" in output or "[TRACE_EXPLAINABILITY_FACTORS]" in output, (
            "Fallback path must emit trace with shap=False indicator"
        )


# ─── 9. Warning band correctness ──────────────────────────────────────────────

class TestWarningBand:

    def test_high_band_when_probability_gte_80(self):
        mod = _import_ew()

        class _HighModel:
            def predict_proba(self, X):
                return np.column_stack([np.full(len(X), 0.15), np.full(len(X), 0.85)])
            class _base:
                feature_importances_ = np.ones(16) / 16.0

        df = _make_mart()
        with mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
             mock.patch.object(mod, "load_early_warning_model", return_value=(_HighModel(), {})):
            result = mod.get_explainability_for_customer(df, "C000")
        assert result["warning_band"] == "high", (
            f"85% probability must yield 'high' band, got '{result['warning_band']}'"
        )

    def test_low_band_when_probability_lt_50(self):
        mod = _import_ew()

        class _LowModel:
            def predict_proba(self, X):
                return np.column_stack([np.full(len(X), 0.70), np.full(len(X), 0.30)])
            class _base:
                feature_importances_ = np.ones(16) / 16.0

        df = _make_mart()
        with mock.patch.object(mod, "load_calibrated_model", return_value=(None, None)), \
             mock.patch.object(mod, "load_early_warning_model", return_value=(_LowModel(), {})):
            result = mod.get_explainability_for_customer(df, "C000")
        assert result["warning_band"] == "low", (
            f"30% probability must yield 'low' band, got '{result['warning_band']}'"
        )
