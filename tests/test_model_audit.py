"""
tests/test_model_audit.py

Phase 8 — Model Audit Tests
============================

Tests:
  - No centered rolling windows in feature engineering
  - No future timestamps in features (forward-looking name patterns absent)
  - Customer holdout split produces non-overlapping customer sets
  - Hybrid holdout test contains only unseen customers in future months
  - Calibration probabilities are within [0, 100]
  - Reliability curve can be generated from calibration output
  - Audit reports (feature_leakage_report.csv, calibration_report.md,
    model_governance_summary.md) are generated when training runs
  - Calibrated model file is saved
  - Copilot wording changes based on calibration status
  - [TRACE_*] markers are emitted
"""

import json
import pickle
import sys
from io import StringIO
from pathlib import Path
from typing import List
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.ml.calibration_wrappers import (
    _BetaCalibrated,
    _BinSmoothedIsotonic,
    _IsotonicCalibrated,
    _PlattCalibrated,
    _PlattWeightedCalibrated,
    _TemperatureScaled,
    fit_beta_calibration,
    fit_bin_smoothed_isotonic,
    fit_platt_weighted,
    fit_temperature_scaling,
)
from src.ml.train_early_warning_model import (
    ALL_FEATURES,
    AUDIT_DIR,
    CALIBRATED_MODEL_PATH,
    LATE_THRESHOLD,
    TARGET_COL,
    _MCE_THRESHOLD,
    _customer_holdout_split,
    _hybrid_holdout_split,
    audit_features_for_leakage,
    build_target,
    calibrate_and_compare,
    clean_features,
    engineer_features,
    feature_importance_audit,
    generate_calibration_report,
    generate_governance_summary,
    save_calibrated_model,
    time_based_split,
)


# ─── Shared fixtures ──────────────────────────────────────────────────────────

def _make_monthly_df(n_customers: int = 20, n_months: int = 24) -> pd.DataFrame:
    """
    Synthetic monthly customer × month DataFrame that mimics gold_features_invoices.
    All values are backward-looking by construction.
    """
    rng = np.random.default_rng(42)
    months = pd.date_range("2022-01", periods=n_months, freq="MS").strftime("%Y-%m").tolist()
    rows = []
    for cid in range(n_customers):
        base_risk = rng.uniform(0.1, 0.5)
        for m in months:
            rows.append({
                "customer_id":        f"C{cid:03d}",
                "year_month":         m,
                "late_ratio":         float(np.clip(base_risk + rng.normal(0, 0.1), 0, 1)),
                "late_ratio_1m":      float(np.clip(base_risk + rng.normal(0, 0.12), 0, 1)),
                "late_ratio_3m":      float(np.clip(base_risk + rng.normal(0, 0.08), 0, 1)),
                "late_ratio_6m":      float(np.clip(base_risk + rng.normal(0, 0.06), 0, 1)),
                "late_ratio_12m":     float(np.clip(base_risk + rng.normal(0, 0.04), 0, 1)),
                "avg_delay_3m":       float(rng.uniform(0, 60)),
                "avg_delay_6m":       float(rng.uniform(0, 50)),
                "collection_ratio_3m": float(np.clip(1 - base_risk + rng.normal(0, 0.1), 0, 1)),
                "overdue_amt_3m":     float(rng.uniform(0, 1e9)),
                "total_invoiced_3m":  float(rng.uniform(1e6, 5e9)),
                "trend_late_1m_vs_3m": float(rng.uniform(-0.2, 0.2)),
                "invoice_count":      int(rng.integers(1, 20)),
            })
    return pd.DataFrame(rows)


@pytest.fixture()
def monthly_df() -> pd.DataFrame:
    return _make_monthly_df()


@pytest.fixture()
def labeled_df(monthly_df: pd.DataFrame) -> pd.DataFrame:
    df = build_target(monthly_df)
    df = engineer_features(df)
    df = clean_features(df, ALL_FEATURES)
    return df


# ─── 1. No centered rolling windows ───────────────────────────────────────────

class TestNoCenteredRollingWindows:
    def test_engineer_features_uses_no_center_kwarg(self):
        """
        Inspect engineer_features source: must never call .shift() with a
        negative offset (which would look forward) and must not use
        rolling(center=True).
        """
        import inspect
        src = inspect.getsource(engineer_features)
        assert "center=True" not in src, "engineer_features must not use rolling(center=True)"

    def test_derived_features_shift_positive_only(self):
        """shift(-N) indicates a forward look; only shift(N) for N>0 is safe."""
        import inspect
        src = inspect.getsource(engineer_features)
        # We allow shift(-1) only in build_target (which is a different function)
        # engineer_features must only use positive shift values
        import re
        shift_calls = re.findall(r"\.shift\((-?\d+)\)", src)
        for arg in shift_calls:
            val = int(arg)
            assert val > 0, (
                f"engineer_features uses shift({val}) — negative shift looks forward"
            )

    def test_build_target_shift_negative_one_only(self):
        """build_target uses shift(-1) exactly once to get T+1 label."""
        import inspect
        import re
        src = inspect.getsource(build_target)
        shift_calls = re.findall(r"\.shift\((-?\d+)\)", src)
        assert shift_calls == ["-1"], (
            "build_target should use exactly shift(-1) for label construction"
        )


# ─── 2. No future timestamps in features ─────────────────────────────────────

class TestNoFutureTimestampsInFeatures:
    def test_feature_names_have_no_forward_looking_prefix(self):
        forward_prefixes = ("next_", "future_", "lead_", "fwd_")
        for feat in ALL_FEATURES:
            assert not feat.lower().startswith(forward_prefixes), (
                f"Feature '{feat}' has a forward-looking name prefix"
            )

    def test_audit_returns_no_findings_for_clean_features(self, labeled_df):
        findings = audit_features_for_leakage(ALL_FEATURES, labeled_df)
        critical = [f for f in findings if f["severity"] == "CRITICAL"]
        assert not critical, f"Critical leakage findings: {critical}"

    def test_audit_flags_next_prefix(self, labeled_df):
        """Injecting a 'next_' feature should be flagged as HIGH or CRITICAL."""
        dirty_features = ALL_FEATURES + ["next_late_ratio_fake"]
        labeled_df["next_late_ratio_fake"] = 0.0
        findings = audit_features_for_leakage(dirty_features, labeled_df)
        flagged = {f["feature_name"] for f in findings}
        assert "next_late_ratio_fake" in flagged

    def test_audit_flags_target_in_feature_list(self, labeled_df):
        """TARGET_COL in features → CRITICAL finding."""
        dirty = ALL_FEATURES + [TARGET_COL]
        findings = audit_features_for_leakage(dirty, labeled_df)
        critical = [f for f in findings if f["severity"] == "CRITICAL"
                    and f["feature_name"] == TARGET_COL]
        assert critical, "TARGET_COL in feature list should be flagged as CRITICAL"

    def test_target_construction_removes_next_late_ratio(self, monthly_df):
        """_next_late_ratio must be dropped before returning from build_target."""
        df = build_target(monthly_df)
        assert "_next_late_ratio" not in df.columns

    def test_target_uses_only_next_period_label(self, monthly_df):
        """For each customer, target at row T equals (late_ratio[T+1] > threshold)."""
        df = monthly_df.sort_values(["customer_id", "year_month"]).copy()
        df["_next_lr"] = df.groupby("customer_id")["late_ratio"].shift(-1)
        df = df.dropna(subset=["_next_lr"])
        expected_target = (df["_next_lr"] > LATE_THRESHOLD).astype(int)

        built = build_target(monthly_df).sort_values(["customer_id", "year_month"])
        built = built.reset_index(drop=True)
        check = df.reset_index(drop=True)

        # Align on customer_id + year_month
        merged = check.merge(
            built[["customer_id", "year_month", TARGET_COL]],
            on=["customer_id", "year_month"],
            how="inner",
        )
        assert len(merged) > 0
        expected = (merged["_next_lr"] > LATE_THRESHOLD).astype(int)
        assert (merged[TARGET_COL] == expected).all()


# ─── 3. Customer holdout split ────────────────────────────────────────────────

class TestCustomerHoldoutSplit:
    def test_no_customer_overlap_in_holdout(self, labeled_df):
        train, test = _customer_holdout_split(labeled_df)
        train_ids = set(train["customer_id"].unique())
        test_ids  = set(test["customer_id"].unique())
        assert train_ids.isdisjoint(test_ids), (
            "Customer holdout: train and test share customer IDs"
        )

    def test_holdout_covers_roughly_20_percent(self, labeled_df):
        all_customers = labeled_df["customer_id"].nunique()
        _, test = _customer_holdout_split(labeled_df)
        holdout_pct = test["customer_id"].nunique() / all_customers
        assert 0.15 <= holdout_pct <= 0.30, (
            f"Expected ~20% holdout, got {holdout_pct:.1%}"
        )

    def test_no_customer_overlap_in_hybrid(self, labeled_df):
        train, test = _hybrid_holdout_split(labeled_df)
        if len(test) == 0:
            pytest.skip("No unseen customers in future months for this fixture size")
        train_ids = set(train["customer_id"].unique())
        test_ids  = set(test["customer_id"].unique())
        assert train_ids.isdisjoint(test_ids), (
            "Hybrid holdout: train and test share customer IDs"
        )

    def test_hybrid_test_is_in_future_months(self, labeled_df):
        train, test = _hybrid_holdout_split(labeled_df)
        if len(test) == 0:
            pytest.skip("No unseen customers in future months")
        months = sorted(labeled_df["year_month"].unique())
        cutoff = months[int(len(months) * 0.85)]
        assert (test["year_month"] >= cutoff).all(), (
            "Hybrid holdout test must only contain future months"
        )

    def test_all_rows_preserved(self, labeled_df):
        train, test = _customer_holdout_split(labeled_df)
        assert len(train) + len(test) == len(labeled_df)


# ─── 4. Calibration probabilities within [0, 100] ────────────────────────────

class TestCalibrationProbabilityRange:
    def _make_mock_model(self, n: int = 100):
        rng = np.random.default_rng(0)
        model = MagicMock()
        model.predict_proba.return_value = np.column_stack(
            [1 - rng.random(n), rng.random(n)]
        )
        model.calibrated_classifiers_ = []
        model.feature_importances_ = np.ones(len(ALL_FEATURES)) / len(ALL_FEATURES)
        return model

    def test_calibrated_probs_in_zero_one(self):
        """Calibrated predict_proba output must be in [0, 1]."""
        rng = np.random.default_rng(1)
        n   = 80
        X   = pd.DataFrame(rng.random((n, len(ALL_FEATURES))), columns=ALL_FEATURES)
        y   = pd.Series((rng.random(n) > 0.7).astype(int))

        # Build a real (tiny) XGBoost model so calibration works
        try:
            from xgboost import XGBClassifier
        except ImportError:
            pytest.skip("XGBoost not installed")

        model = XGBClassifier(n_estimators=5, max_depth=2, verbosity=0, random_state=42)
        model.fit(X[:60], y[:60])

        cal_model, _, cal_metrics = calibrate_and_compare(
            model, X[60:70], y[60:70], X[70:], y[70:]
        )
        probs = cal_model.predict_proba(X[70:])[:, 1]
        assert (probs >= 0.0).all() and (probs <= 1.0).all(), (
            "Calibrated probabilities must be in [0, 1]"
        )
        # As percentage (0–100)
        probs_pct = probs * 100
        assert (probs_pct >= 0).all() and (probs_pct <= 100).all()

    def test_calibration_metrics_structure(self):
        """cal_metrics dict must contain all required keys."""
        try:
            from xgboost import XGBClassifier
        except ImportError:
            pytest.skip("XGBoost not installed")

        rng = np.random.default_rng(2)
        n   = 80
        X   = pd.DataFrame(rng.random((n, len(ALL_FEATURES))), columns=ALL_FEATURES)
        y   = pd.Series((rng.random(n) > 0.7).astype(int))
        model = XGBClassifier(n_estimators=5, max_depth=2, verbosity=0, random_state=42)
        model.fit(X[:60], y[:60])

        _, method, cal_metrics = calibrate_and_compare(
            model, X[60:70], y[60:70], X[70:], y[70:]
        )
        required = {
            "brier_raw", "brier_isotonic", "brier_platt",
            "best_method", "best_brier",
            "mean_calibration_error", "is_well_calibrated",
            "reliability_mean_predicted_value",
            "reliability_fraction_of_positives",
        }
        assert required.issubset(cal_metrics.keys()), (
            f"Missing calibration metric keys: {required - cal_metrics.keys()}"
        )

    def test_brier_score_is_non_negative(self):
        """Brier score must be non-negative."""
        try:
            from xgboost import XGBClassifier
        except ImportError:
            pytest.skip("XGBoost not installed")

        rng = np.random.default_rng(3)
        n   = 80
        X   = pd.DataFrame(rng.random((n, len(ALL_FEATURES))), columns=ALL_FEATURES)
        y   = pd.Series((rng.random(n) > 0.7).astype(int))
        model = XGBClassifier(n_estimators=5, max_depth=2, verbosity=0, random_state=42)
        model.fit(X[:60], y[:60])

        _, _, cal_metrics = calibrate_and_compare(
            model, X[60:70], y[60:70], X[70:], y[70:]
        )
        assert cal_metrics["brier_raw"]      >= 0
        assert cal_metrics["brier_isotonic"] >= 0
        assert cal_metrics["brier_platt"]    >= 0


# ─── 5. Reliability curve generation ─────────────────────────────────────────

class TestReliabilityCurve:
    def test_reliability_curve_lengths_match(self):
        """reliability_mean_predicted_value and reliability_fraction_of_positives
        must be the same length after calibration."""
        try:
            from xgboost import XGBClassifier
        except ImportError:
            pytest.skip("XGBoost not installed")

        rng = np.random.default_rng(4)
        n   = 100
        X   = pd.DataFrame(rng.random((n, len(ALL_FEATURES))), columns=ALL_FEATURES)
        y   = pd.Series((rng.random(n) > 0.6).astype(int))
        model = XGBClassifier(n_estimators=5, max_depth=2, verbosity=0, random_state=42)
        model.fit(X[:70], y[:70])

        _, _, cal_metrics = calibrate_and_compare(
            model, X[70:85], y[70:85], X[85:], y[85:]
        )
        mpv = cal_metrics["reliability_mean_predicted_value"]
        fop = cal_metrics["reliability_fraction_of_positives"]
        assert len(mpv) == len(fop), "Reliability curve arrays must have equal length"
        assert len(mpv) > 0, "Reliability curve must not be empty"

    def test_calibration_report_file_created(self, tmp_path):
        """generate_calibration_report must create calibration_report.md."""
        try:
            from xgboost import XGBClassifier
        except ImportError:
            pytest.skip("XGBoost not installed")

        rng = np.random.default_rng(5)
        n   = 80
        X   = pd.DataFrame(rng.random((n, len(ALL_FEATURES))), columns=ALL_FEATURES)
        y   = pd.Series((rng.random(n) > 0.6).astype(int))
        model = XGBClassifier(n_estimators=5, max_depth=2, verbosity=0, random_state=42)
        model.fit(X[:60], y[:60])

        cal_model, _, cal_metrics = calibrate_and_compare(
            model, X[60:70], y[60:70], X[70:], y[70:]
        )

        with patch("src.ml.train_early_warning_model.AUDIT_DIR", tmp_path):
            generate_calibration_report(cal_metrics, model, cal_model, X[70:], y[70:])

        report = tmp_path / "calibration_report.md"
        assert report.exists(), "calibration_report.md should be created"
        content = report.read_text(encoding="utf-8")
        assert "Reliability Table" in content
        assert "Copilot Wording Policy" in content
        assert "Brier" in content


# ─── 6. Audit reports generated ───────────────────────────────────────────────

class TestAuditReportsGenerated:
    def test_feature_leakage_report_created(self, labeled_df, tmp_path):
        """feature_leakage_report.csv must be created with expected columns."""
        try:
            from xgboost import XGBClassifier
        except ImportError:
            pytest.skip("XGBoost not installed")

        train, _, test = time_based_split(labeled_df)
        if len(train) < 20 or len(test) < 5:
            pytest.skip("Insufficient data for this fixture")

        model = XGBClassifier(n_estimators=5, max_depth=2, verbosity=0, random_state=42)
        model.fit(train[ALL_FEATURES], train[TARGET_COL])

        with patch("src.ml.train_early_warning_model.AUDIT_DIR", tmp_path):
            report_df = feature_importance_audit(
                model,
                train[ALL_FEATURES], train[TARGET_COL],
                test[ALL_FEATURES],  test[TARGET_COL],
            )

        csv_path = tmp_path / "feature_leakage_report.csv"
        assert csv_path.exists(), "feature_leakage_report.csv should be created"

        df = pd.read_csv(csv_path)
        required_cols = {
            "feature_name", "shap_importance", "gain_importance",
            "permutation_importance", "target_correlation", "flags",
        }
        assert required_cols.issubset(df.columns)
        assert len(df) == len(ALL_FEATURES)

    def test_governance_summary_created(self, tmp_path):
        """model_governance_summary.md must be created with required sections."""
        dummy_cal = {
            "best_method": "isotonic", "best_brier": 0.12,
            "mean_calibration_error": 0.04, "is_well_calibrated": True,
            "brier_raw": 0.13, "brier_isotonic": 0.12, "brier_platt": 0.14,
        }
        dummy_holdout = {
            "A_temporal":         {"roc_auc": 0.85},
            "B_customer_holdout": {"roc_auc": 0.78},
            "C_hybrid_holdout":   {"roc_auc": 0.72},
        }
        dummy_test = {"roc_auc": 0.85, "pr_auc": 0.60, "f1": 0.55,
                      "recall_top20": 0.90, "precision_top20": 0.32}

        with patch("src.ml.train_early_warning_model.AUDIT_DIR", tmp_path):
            generate_governance_summary(
                train_period="2022-01 → 2023-06",
                val_period="2023-07 → 2023-09",
                test_period="2023-10 → 2023-12",
                leakage_findings=[],
                cal_metrics=dummy_cal,
                holdout_results=dummy_holdout,
                test_metrics=dummy_test,
                feature_names=ALL_FEATURES,
                late_threshold=LATE_THRESHOLD,
            )

        summary_path = tmp_path / "model_governance_summary.md"
        assert summary_path.exists()
        content = summary_path.read_text(encoding="utf-8")
        for section in ["Leakage Audit", "Calibration Quality",
                         "Customer Memorization", "Known Limitations",
                         "Feature Exclusions"]:
            assert section in content, f"Missing section '{section}' in governance summary"


# ─── 7. Calibrated model saved ────────────────────────────────────────────────

class TestCalibratedModelSaved:
    def test_save_calibrated_model_writes_pkl_and_meta(self, tmp_path):
        """save_calibrated_model must write .pkl and _meta.json."""
        try:
            from xgboost import XGBClassifier
        except ImportError:
            pytest.skip("XGBoost not installed")

        rng   = np.random.default_rng(6)
        n     = 60
        X     = pd.DataFrame(rng.random((n, len(ALL_FEATURES))), columns=ALL_FEATURES)
        y     = pd.Series((rng.random(n) > 0.6).astype(int))
        model = XGBClassifier(n_estimators=5, max_depth=2, verbosity=0, random_state=42)
        model.fit(X[:40], y[:40])

        cal_model, _, cal_metrics = calibrate_and_compare(
            model, X[40:50], y[40:50], X[50:], y[50:]
        )

        pkl_path  = tmp_path / "early_warning_30d_calibrated.pkl"
        meta_path = tmp_path / "early_warning_30d_calibrated_meta.json"

        with (patch("src.ml.train_early_warning_model.CALIBRATED_MODEL_PATH", pkl_path),
              patch("src.ml.train_early_warning_model.CALIBRATED_META_PATH",  meta_path),
              patch("src.ml.train_early_warning_model.MODEL_DIR", tmp_path)):
            save_calibrated_model(cal_model, cal_metrics, ALL_FEATURES)

        assert pkl_path.exists(),  "Calibrated model .pkl must be saved"
        assert meta_path.exists(), "Calibrated model meta .json must be saved"

        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        assert "is_well_calibrated" in meta
        assert "calibration_method"  in meta
        assert "features"            in meta
        assert len(meta["features"]) == len(ALL_FEATURES)

    def test_calibrated_model_loads_and_predicts(self, tmp_path):
        """Saved calibrated model must load and produce valid probabilities."""
        try:
            from xgboost import XGBClassifier
        except ImportError:
            pytest.skip("XGBoost not installed")

        rng   = np.random.default_rng(7)
        n     = 60
        X     = pd.DataFrame(rng.random((n, len(ALL_FEATURES))), columns=ALL_FEATURES)
        y     = pd.Series((rng.random(n) > 0.6).astype(int))
        model = XGBClassifier(n_estimators=5, max_depth=2, verbosity=0, random_state=42)
        model.fit(X[:40], y[:40])

        cal_model, _, cal_metrics = calibrate_and_compare(
            model, X[40:50], y[40:50], X[50:], y[50:]
        )

        pkl_path  = tmp_path / "early_warning_30d_calibrated.pkl"
        meta_path = tmp_path / "early_warning_30d_calibrated_meta.json"

        with (patch("src.ml.train_early_warning_model.CALIBRATED_MODEL_PATH", pkl_path),
              patch("src.ml.train_early_warning_model.CALIBRATED_META_PATH",  meta_path),
              patch("src.ml.train_early_warning_model.MODEL_DIR", tmp_path)):
            save_calibrated_model(cal_model, cal_metrics, ALL_FEATURES)

        with open(pkl_path, "rb") as f:
            loaded = pickle.load(f)

        probs = loaded.predict_proba(X[50:])[:, 1]
        assert (probs >= 0).all() and (probs <= 1).all()


# ─── 8. Copilot wording changes based on calibration ─────────────────────────

class TestCopilotWordingCalibration:
    def test_wording_is_muc_canh_bao_when_not_calibrated(self, tmp_path):
        """When no calibrated model exists, label must be 'mức cảnh báo nội bộ'."""
        from app.services.early_warning_model_service import get_probability_label

        with patch("app.services.early_warning_model_service._CALIBRATED_MODEL_PATH",
                   tmp_path / "nonexistent_calibrated.pkl"):
            label = get_probability_label()
        assert label == "mức cảnh báo nội bộ", (
            f"Expected 'mức cảnh báo nội bộ' when uncalibrated, got '{label}'"
        )

    def test_wording_is_xac_suat_when_calibrated(self, tmp_path):
        """When calibrated model with is_well_calibrated=True exists, label must be
        'Xác suất phát sinh quá hạn'."""
        try:
            from xgboost import XGBClassifier
        except ImportError:
            pytest.skip("XGBoost not installed")

        # Create a dummy calibrated model file
        rng   = np.random.default_rng(8)
        n     = 60
        X     = pd.DataFrame(rng.random((n, len(ALL_FEATURES))), columns=ALL_FEATURES)
        y     = pd.Series((rng.random(n) > 0.6).astype(int))
        model = XGBClassifier(n_estimators=5, max_depth=2, verbosity=0, random_state=42)
        model.fit(X, y)

        pkl_path  = tmp_path / "early_warning_30d_calibrated.pkl"
        meta_path = tmp_path / "early_warning_30d_calibrated_meta.json"

        with open(pkl_path, "wb") as f:
            pickle.dump(model, f)
        meta = {"is_well_calibrated": True, "calibration_method": "isotonic",
                "brier_score": 0.10, "features": ALL_FEATURES}
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f)

        from app.services import early_warning_model_service as svc
        with (patch.object(svc, "_CALIBRATED_MODEL_PATH", pkl_path),
              patch.object(svc, "_CALIBRATED_META_PATH",  meta_path)):
            label = svc.get_probability_label()
        assert label == "Xác suất phát sinh quá hạn", (
            f"Expected 'Xác suất phát sinh quá hạn' when calibrated, got '{label}'"
        )

    def test_predict_early_warning_includes_probability_label(self, tmp_path):
        """predict_early_warning result dicts must include 'probability_label'."""
        try:
            from xgboost import XGBClassifier
        except ImportError:
            pytest.skip("XGBoost not installed")

        rng   = np.random.default_rng(9)
        n     = 60
        X_df  = pd.DataFrame(rng.random((n, len(ALL_FEATURES))), columns=ALL_FEATURES)
        y     = pd.Series((rng.random(n) > 0.6).astype(int))
        model = XGBClassifier(n_estimators=5, max_depth=2, verbosity=0, random_state=42)
        model.fit(X_df, y)

        pkl_path  = tmp_path / "early_warning_30d.pkl"
        meta_path = tmp_path / "early_warning_30d_meta.json"
        with open(pkl_path, "wb") as f:
            pickle.dump(model, f)
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump({"features": ALL_FEATURES, "warning_bands": {}}, f)

        from app.services import early_warning_model_service as svc

        mart_df = pd.DataFrame([{
            "customer_id": "C001", "customer_name": "Test Co",
            "risk_probability": 0.6, "risk_score_100": 60.0,
            "aging_days_since_last_payment": 45.0, "avg_delay_days": 30.0,
            "outstanding": 1e8, "cumulative_sales": 1e9, "cumulative_payment": 8e8,
            "collection_gap": 0.2,
        }])

        with (patch.object(svc, "_MODEL_PATH", pkl_path),
              patch.object(svc, "_META_PATH",  meta_path),
              patch.object(svc, "_CALIBRATED_MODEL_PATH",
                           tmp_path / "no_calibrated.pkl"),
              patch.object(svc, "_model_cache", None),
              patch.object(svc, "_model_mtime", None),
              patch.object(svc, "_calibrated_model_cache", None),
              patch.object(svc, "_calibrated_mtime", None)):
            results = svc.predict_early_warning(mart_df)

        assert results, "Expected at least one result"
        assert "probability_label" in results[0], (
            "predict_early_warning result must include 'probability_label'"
        )
        assert "is_calibrated" in results[0], (
            "predict_early_warning result must include 'is_calibrated'"
        )


# ─── 9. Trace logging ─────────────────────────────────────────────────────────

class TestTraceLogging:
    def _capture(self, func, *args, **kwargs):
        captured = StringIO()
        with patch("sys.stdout", captured):
            func(*args, **kwargs)
        return captured.getvalue()

    def test_trace_leakage_audit_emitted(self, labeled_df):
        out = self._capture(audit_features_for_leakage, ALL_FEATURES, labeled_df)
        assert "[TRACE_LEAKAGE_AUDIT]" in out

    def test_trace_customer_holdout_emitted(self, labeled_df):
        from src.ml.train_early_warning_model import customer_memorization_audit
        dummy_temporal = {"roc_auc": 0.85, "pr_auc": 0.5,
                          "f1": 0.5, "precision_top20": 0.3, "recall_top20": 0.9}
        out = self._capture(customer_memorization_audit, labeled_df, dummy_temporal)
        assert "[TRACE_CUSTOMER_HOLDOUT]" in out

    def test_trace_calibration_emitted(self):
        try:
            from xgboost import XGBClassifier
        except ImportError:
            pytest.skip("XGBoost not installed")

        rng   = np.random.default_rng(10)
        n     = 60
        X     = pd.DataFrame(rng.random((n, len(ALL_FEATURES))), columns=ALL_FEATURES)
        y     = pd.Series((rng.random(n) > 0.6).astype(int))
        model = XGBClassifier(n_estimators=5, max_depth=2, verbosity=0, random_state=42)
        model.fit(X[:40], y[:40])

        out = self._capture(
            calibrate_and_compare,
            model, X[40:50], y[40:50], X[50:], y[50:],
        )
        assert "[TRACE_CALIBRATION]" in out

    def test_trace_model_governance_emitted(self, tmp_path):
        dummy_cal = {"best_method": "raw", "best_brier": 0.15,
                     "mean_calibration_error": 0.08, "is_well_calibrated": False,
                     "brier_raw": 0.15, "brier_isotonic": 0.16, "brier_platt": 0.17}
        dummy_holdout = {"A_temporal": {"roc_auc": 0.80}}
        dummy_test    = {"roc_auc": 0.80}

        with patch("src.ml.train_early_warning_model.AUDIT_DIR", tmp_path):
            out = self._capture(
                generate_governance_summary,
                "2022-01 → 2023-06", "2023-07 → 2023-09", "2023-10 → 2023-12",
                [], dummy_cal, dummy_holdout, dummy_test,
                ALL_FEATURES, LATE_THRESHOLD,
            )
        assert "[TRACE_MODEL_GOVERNANCE]" in out


# ─── 10. New calibration strategies ───────────────────────────────────────────

class TestNewCalibrationStrategies:
    """Tests for temperature scaling, beta, bin-smoothed isotonic, Platt-weighted."""

    @pytest.fixture()
    def tiny_model_and_data(self):
        try:
            from xgboost import XGBClassifier
        except ImportError:
            pytest.skip("XGBoost not installed")
        rng   = np.random.default_rng(11)
        n     = 120
        X     = pd.DataFrame(rng.random((n, len(ALL_FEATURES))), columns=ALL_FEATURES)
        y     = pd.Series((rng.random(n) > 0.65).astype(int))
        model = XGBClassifier(n_estimators=10, max_depth=2, verbosity=0, random_state=42)
        model.fit(X[:80], y[:80])
        return model, X, y

    # ── Temperature scaling ──────────────────────────────────────────────────

    def test_temperature_wrapper_preserves_ranking(self, tiny_model_and_data):
        """Temperature scaling must not change the relative ranking of predictions."""
        from sklearn.metrics import roc_auc_score
        model, X, y = tiny_model_and_data
        X_val, y_val = X[80:100], y[80:100]
        X_test, y_test = X[100:], y[100:]

        temp_model, T = fit_temperature_scaling(model, X_val, y_val)
        raw_probs  = model.predict_proba(X_test)[:, 1]
        temp_probs = temp_model.predict_proba(X_test)[:, 1]

        auc_raw  = roc_auc_score(y_test, raw_probs)
        auc_temp = roc_auc_score(y_test, temp_probs)
        # ROC AUC is rank-invariant; for a monotone transform it must be identical
        assert abs(auc_raw - auc_temp) < 1e-6, (
            f"Temperature scaling changed ROC AUC: {auc_raw:.6f} vs {auc_temp:.6f}"
        )

    def test_temperature_gt_1_softens_overconfident_probs(self, tiny_model_and_data):
        """If T > 1 the max probability decreases and min probability increases."""
        model, X, y = tiny_model_and_data
        X_val, y_val = X[80:100], y[80:100]
        X_test = X[100:]

        temp_model, T = fit_temperature_scaling(model, X_val, y_val)
        raw_probs  = model.predict_proba(X_test)[:, 1]
        temp_probs = temp_model.predict_proba(X_test)[:, 1]

        if T > 1.0:
            assert temp_probs.max() <= raw_probs.max() + 1e-6, (
                "T>1 should soften: max probability should not increase"
            )
            assert temp_probs.min() >= raw_probs.min() - 1e-6, (
                "T>1 should soften: min probability should not decrease"
            )

    def test_temperature_probs_in_range(self, tiny_model_and_data):
        model, X, y = tiny_model_and_data
        X_val, y_val = X[80:100], y[80:100]
        temp_model, _ = fit_temperature_scaling(model, X_val, y_val)
        probs = temp_model.predict_proba(X[100:])[:, 1]
        assert (probs >= 0).all() and (probs <= 1).all()

    # ── Beta calibration ─────────────────────────────────────────────────────

    def test_beta_calibration_probs_in_range(self, tiny_model_and_data):
        model, X, y = tiny_model_and_data
        beta_model = fit_beta_calibration(model, X[80:100], y[80:100])
        probs = beta_model.predict_proba(X[100:])[:, 1]
        assert (probs >= 0).all() and (probs <= 1).all()

    def test_beta_calibration_preserves_ranking(self, tiny_model_and_data):
        """Beta calibration is monotone → Spearman rank correlation ≈ 1."""
        from scipy.stats import spearmanr
        model, X, y = tiny_model_and_data
        beta_model  = fit_beta_calibration(model, X[80:100], y[80:100])
        raw_probs   = model.predict_proba(X[100:])[:, 1]
        beta_probs  = beta_model.predict_proba(X[100:])[:, 1]
        rho, _      = spearmanr(raw_probs, beta_probs)
        assert rho > 0.95, f"Beta calibration should be near-monotone, got Spearman rho={rho:.4f}"

    # ── Bin-smoothed isotonic ────────────────────────────────────────────────

    def test_bin_smoothed_isotonic_probs_in_range(self, tiny_model_and_data):
        model, X, y = tiny_model_and_data
        bsi_model = fit_bin_smoothed_isotonic(model, X[80:100], y[80:100])
        probs = bsi_model.predict_proba(X[100:])[:, 1]
        assert (probs >= 0).all() and (probs <= 1).all()

    # ── Platt weighted ───────────────────────────────────────────────────────

    def test_platt_weighted_probs_in_range(self, tiny_model_and_data):
        model, X, y = tiny_model_and_data
        pw_model = fit_platt_weighted(model, X[80:100], y[80:100])
        probs = pw_model.predict_proba(X[100:])[:, 1]
        assert (probs >= 0).all() and (probs <= 1).all()

    # ── Full comparison selects lowest MCE ───────────────────────────────────

    def test_calibrate_and_compare_all_methods_tried(self, tiny_model_and_data):
        """calibrate_and_compare must populate method_summary for all 7 methods."""
        model, X, y = tiny_model_and_data
        _, method, cal_metrics = calibrate_and_compare(
            model, X[80:100], y[80:100], X[100:], y[100:]
        )
        summary = cal_metrics.get("method_summary", {})
        expected_methods = {
            "raw", "isotonic", "platt", "platt_weighted",
            "temperature", "beta", "bin_smoothed"
        }
        assert expected_methods.issubset(summary.keys()), (
            f"Missing methods in summary: {expected_methods - summary.keys()}"
        )

    def test_mce_threshold_governs_is_well_calibrated(self, tiny_model_and_data):
        """is_well_calibrated must be True iff best MCE < _MCE_THRESHOLD."""
        model, X, y = tiny_model_and_data
        _, _, cal_metrics = calibrate_and_compare(
            model, X[80:100], y[80:100], X[100:], y[100:]
        )
        mce    = cal_metrics["mean_calibration_error"]
        is_cal = cal_metrics["is_well_calibrated"]
        if mce < _MCE_THRESHOLD:
            assert is_cal is True, f"MCE={mce} < threshold but is_well_calibrated=False"
        else:
            assert is_cal is False, f"MCE={mce} >= threshold but is_well_calibrated=True"

    def test_ranking_guard_pr_auc_preserved(self, tiny_model_and_data):
        """After calibration, PR AUC must not drop > 2% vs raw."""
        from sklearn.metrics import average_precision_score
        model, X, y = tiny_model_and_data
        X_val, y_val = X[80:100], y[80:100]
        X_test, y_test = X[100:], y[100:]

        best_model, _, _ = calibrate_and_compare(model, X_val, y_val, X_test, y_test)

        raw_probs  = model.predict_proba(X_test)[:, 1]
        best_probs = best_model.predict_proba(X_test)[:, 1]
        pr_raw  = average_precision_score(y_test, raw_probs)
        pr_best = average_precision_score(y_test, best_probs)

        drop = (pr_raw - pr_best) / max(pr_raw, 1e-6)
        assert drop <= 0.02, (
            f"PR AUC dropped {drop:.1%} after calibration — exceeds 2% guard"
        )

    def test_calibration_report_has_before_after_tables(self, tmp_path):
        """calibration_report.md must contain both before and after reliability tables."""
        try:
            from xgboost import XGBClassifier
        except ImportError:
            pytest.skip("XGBoost not installed")

        rng   = np.random.default_rng(12)
        n     = 120
        X     = pd.DataFrame(rng.random((n, len(ALL_FEATURES))), columns=ALL_FEATURES)
        y     = pd.Series((rng.random(n) > 0.65).astype(int))
        model = XGBClassifier(n_estimators=10, max_depth=2, verbosity=0, random_state=42)
        model.fit(X[:80], y[:80])

        cal_model, _, cal_metrics = calibrate_and_compare(
            model, X[80:100], y[80:100], X[100:], y[100:]
        )
        with patch("src.ml.train_early_warning_model.AUDIT_DIR", tmp_path):
            generate_calibration_report(
                cal_metrics, model, cal_model, X[100:], y[100:]
            )

        content = (tmp_path / "calibration_report.md").read_text(encoding="utf-8")
        assert "BEFORE" in content, "Report must contain BEFORE reliability table"
        assert "AFTER"  in content, "Report must contain AFTER reliability table"
        assert "Method Comparison" in content, "Report must contain method comparison table"
        assert "Copilot Wording Policy" in content

    def test_calibration_wording_not_exact_probability(self, tmp_path):
        """When not calibrated, report must NOT say 'xac suat chinh xac'."""
        cal_metrics = {
            "best_method": "raw", "best_brier": 0.20,
            "mean_calibration_error": 0.09, "mce_raw": 0.09,
            "is_well_calibrated": False, "brier_raw": 0.20,
            "brier_isotonic": 0.21, "brier_platt": 0.22,
            "reliability_mean_predicted_value": [],
            "reliability_fraction_of_positives": [],
            "method_summary": {},
        }
        try:
            from xgboost import XGBClassifier
        except ImportError:
            pytest.skip("XGBoost not installed")

        rng   = np.random.default_rng(13)
        X     = pd.DataFrame(rng.random((30, len(ALL_FEATURES))), columns=ALL_FEATURES)
        y     = pd.Series((rng.random(30) > 0.7).astype(int))
        model = XGBClassifier(n_estimators=5, max_depth=2, verbosity=0, random_state=0)
        model.fit(X, y)

        with patch("src.ml.train_early_warning_model.AUDIT_DIR", tmp_path):
            generate_calibration_report(cal_metrics, model, model, X, y)

        content = (tmp_path / "calibration_report.md").read_text(encoding="utf-8")
        # When not calibrated the word "chinh xac" (exact) must not appear
        assert "chính xác" not in content.lower() and "chinh xac" not in content.lower(), (
            "Uncalibrated report must not promise exact probability"
        )
        # Must contain safe alternatives
        has_safe_wording = (
            "uoc tinh" in content.lower() or
            "canh bao" in content.lower() or
            "NOT well calibrated" in content or
            "not well calibrated" in content.lower()
        )
        assert has_safe_wording, "Uncalibrated report must use safe wording"
