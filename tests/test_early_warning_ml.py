"""
tests/test_early_warning_ml.py

Tests for the ML-based Early Warning 30-day prediction pipeline.

Coverage:
  1. No temporal leakage in training label construction
  2. Training pipeline runs and produces a valid model
  3. Probabilities returned between 0 and 100
  4. Bank / government customer-type normalization still applies
  5. Inference works on empty or missing-column DataFrames
  6. MLflow is called when available
  7. Copilot uses the ML model when it is available
  8. Copilot falls back to rule-based when model is missing
  9. TRACE log lines are emitted
"""
import importlib
import io
import json
import os
import pickle
import sys
import tempfile
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "app"))

# ─── Helpers ─────────────────────────────────────────────────────────────────


def _make_gold_df(n_customers: int = 10, n_months: int = 15) -> pd.DataFrame:
    """
    Synthetic gold_features_invoices DataFrame with enough months for time-based split.
    """
    rng = np.random.default_rng(42)
    rows = []
    months = [f"2023-{m:02d}" for m in range(1, n_months + 1)]
    for cid in range(n_customers):
        for ym in months:
            late_ratio = float(rng.uniform(0, 0.6))
            rows.append({
                "customer_id":          f"CUS_{cid:04d}",
                "year_month":           ym,
                "invoice_count":        int(rng.integers(5, 30)),
                "total_invoiced":       float(rng.uniform(1e8, 5e9)),
                "total_paid":           float(rng.uniform(5e7, 4e9)),
                "overdue_amount":       float(rng.uniform(0, 5e8)),
                "late_count":           int(rng.integers(0, 10)),
                "avg_delay_days":       float(rng.uniform(0, 60)),
                "max_delay_days":       float(rng.uniform(0, 90)),
                "paid_count":           int(rng.integers(5, 25)),
                "late_ratio":           late_ratio,
                "collection_ratio":     float(rng.uniform(0.5, 1.0)),
                "year_month_dt":        f"2023-{int(ym[-2:]):02d}-01",
                "late_ratio_1m":        late_ratio,
                "late_ratio_3m":        float(rng.uniform(0, 0.5)),
                "late_ratio_6m":        float(rng.uniform(0, 0.4)),
                "late_ratio_12m":       float(rng.uniform(0, 0.35)),
                "avg_delay_3m":         float(rng.uniform(0, 50)),
                "avg_delay_6m":         float(rng.uniform(0, 45)),
                "total_invoiced_3m":    float(rng.uniform(3e8, 1.5e10)),
                "total_paid_3m":        float(rng.uniform(2e8, 1.3e10)),
                "overdue_amt_3m":       float(rng.uniform(0, 1.5e9)),
                "collection_ratio_3m":  float(rng.uniform(0.5, 1.0)),
                "trend_late_1m_vs_3m":  float(rng.uniform(-0.3, 0.3)),
                "label_high_risk":      int(late_ratio > 0.3),
            })
    return pd.DataFrame(rows)


def _make_mart_df(n: int = 8) -> pd.DataFrame:
    """Minimal mart snapshot (what copilot / inference service receives)."""
    rng = np.random.default_rng(7)
    rows = []
    for i in range(n):
        rows.append({
            "customer_id":                 f"CUS_{i:04d}",
            "customer_name":               f"Công ty Test {chr(65 + i)}",
            "risk_score_100":              float(40 + i * 6),
            "risk_probability":            float(0.40 + i * 0.06),
            "outstanding":                 float((n - i) * 3e8),
            "aging_days_since_last_payment": int(i * 7),
            "avg_delay_days":              float(i * 4),
        })
    return pd.DataFrame(rows)


def _import_train_module():
    spec = importlib.util.spec_from_file_location(
        "train_early_warning_model",
        ROOT / "src" / "ml" / "train_early_warning_model.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _import_service():
    try:
        return importlib.import_module("services.early_warning_model_service")
    except ModuleNotFoundError:
        return importlib.import_module("app.services.early_warning_model_service")


def _import_copilot():
    try:
        return importlib.import_module("services.copilot_llm_service")
    except ModuleNotFoundError:
        return importlib.import_module("app.services.copilot_llm_service")


# ─── 1. No temporal leakage ───────────────────────────────────────────────────

class TestNoTemporalLeakage:

    def test_target_uses_only_future_shift(self):
        """Target at row T must come from row T+1, not T itself."""
        mod = _import_train_module()
        df  = _make_gold_df(n_customers=3, n_months=5)
        out = mod.build_target(df)

        # Verify: for each (customer, month) in output, the target is the next month's
        # late_ratio > threshold, not the current month's
        for cid, grp in out.groupby("customer_id"):
            grp = grp.sort_values("year_month").reset_index(drop=True)
            orig = df[df["customer_id"] == cid].sort_values("year_month").reset_index(drop=True)

            for idx, row in grp.iterrows():
                ym  = row["year_month"]
                # Find the NEXT month in original df
                orig_idx = orig[orig["year_month"] == ym].index
                if len(orig_idx) == 0:
                    continue
                orig_pos = orig_idx[0]
                if orig_pos + 1 >= len(orig):
                    # Last month should be dropped (no future)
                    assert ym not in grp["year_month"].values or False, (
                        f"Last month {ym} for {cid} should be excluded"
                    )
                    continue
                next_late = orig.loc[orig_pos + 1, "late_ratio"]
                expected_target = int(next_late > mod.LATE_THRESHOLD)
                assert row[mod.TARGET_COL] == expected_target, (
                    f"Target mismatch at {cid}/{ym}: got {row[mod.TARGET_COL]}, "
                    f"expected {expected_target} (next_late={next_late:.3f})"
                )

    def test_last_month_per_customer_excluded(self):
        """The final snapshot period per customer has no T+1 and must be dropped."""
        mod = _import_train_module()
        df  = _make_gold_df(n_customers=5, n_months=4)
        out = mod.build_target(df)

        last_months = df.groupby("customer_id")["year_month"].max()
        for cid, last_ym in last_months.items():
            rows_in_output = out[
                (out["customer_id"] == cid) & (out["year_month"] == last_ym)
            ]
            assert len(rows_in_output) == 0, (
                f"Last month {last_ym} for {cid} should be excluded from target set"
            )

    def test_no_future_feature_in_training_rows(self):
        """
        Features used are only from columns present at time T (no look-ahead).
        Verify the training module only accesses lag/window features, not raw T+1 data.
        """
        mod = _import_train_module()
        # ALL_FEATURES must not contain anything with "next_" prefix
        for f in mod.ALL_FEATURES:
            assert "next_" not in f.lower(), (
                f"Feature '{f}' looks like future leakage (contains 'next_')"
            )

    def test_time_split_is_chronological(self):
        """Val months must come strictly after train months."""
        mod = _import_train_module()
        df  = _make_gold_df(n_customers=5, n_months=20)
        df  = mod.build_target(df)
        train, val, test = mod.time_based_split(df)

        if len(val) > 0 and len(train) > 0:
            assert train["year_month"].max() < val["year_month"].min(), (
                "Validation months overlap with training months — temporal leakage!"
            )
        if len(test) > 0 and len(val) > 0:
            assert val["year_month"].max() < test["year_month"].min(), (
                "Test months overlap with validation months — temporal leakage!"
            )


# ─── 2. Training pipeline ─────────────────────────────────────────────────────

class TestTrainingPipeline:

    def test_model_trains_successfully(self, tmp_path):
        """End-to-end training produces a model file and valid metadata."""
        mod = _import_train_module()

        gold_df = _make_gold_df(n_customers=20, n_months=20)

        # Monkey-patch paths to tmp_path
        model_path = tmp_path / "early_warning_30d.pkl"
        meta_path  = tmp_path / "early_warning_30d_meta.json"

        with (
            mock.patch.object(mod, "GOLD_INVOICES_PATH", return_value=None),
            mock.patch.object(mod, "MODEL_PATH", model_path),
            mock.patch.object(mod, "META_PATH",  meta_path),
            mock.patch.object(mod, "MODEL_DIR",  tmp_path),
            mock.patch.object(mod, "load_gold_features", return_value=gold_df),
            mock.patch.object(mod, "_log_mlflow", return_value=None),
        ):
            mod.main()

        assert model_path.exists(), "Model pickle not saved"
        assert meta_path.exists(),  "Metadata JSON not saved"

        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        assert "features" in meta
        assert "test_metrics" in meta
        assert "roc_auc" in meta["test_metrics"]

    def test_feature_engineering_no_inf(self):
        """Derived features must not contain infinities after clean_features."""
        mod = _import_train_module()
        df  = _make_gold_df(n_customers=10, n_months=12)
        df  = mod.build_target(df)
        df  = mod.engineer_features(df)
        df  = mod.clean_features(df, mod.ALL_FEATURES)

        for col in mod.ALL_FEATURES:
            assert not np.isinf(df[col]).any(), f"Inf in column '{col}'"
            assert not df[col].isna().any(),    f"NaN in column '{col}'"

    def test_derived_features_present(self):
        """All derived features appear in the output after engineer_features."""
        mod = _import_train_module()
        df  = _make_gold_df(n_customers=5, n_months=8)
        df  = mod.build_target(df)
        df  = mod.engineer_features(df)
        for feat in mod.DERIVED_FEATURES:
            assert feat in df.columns, f"Derived feature '{feat}' missing after engineer_features"


# ─── 3. Probability range ─────────────────────────────────────────────────────

class TestProbabilityRange:

    def _make_and_save_dummy_model(self, tmp_path) -> Path:
        """Train a minimal model and save it to tmp_path."""
        from xgboost import XGBClassifier

        mod = _import_train_module()
        df  = _make_gold_df(n_customers=30, n_months=18)
        df  = mod.build_target(df)
        df  = mod.engineer_features(df)
        df  = mod.clean_features(df, mod.ALL_FEATURES)

        X = df[mod.ALL_FEATURES].values
        y = df[mod.TARGET_COL].values

        model = XGBClassifier(n_estimators=10, random_state=42, verbosity=0,
                              eval_metric="logloss")
        model.fit(X, y)

        model_path = tmp_path / "early_warning_30d.pkl"
        with open(model_path, "wb") as f:
            pickle.dump(model, f)
        return model_path

    def test_probabilities_in_0_100_range(self, tmp_path):
        """All returned probability_30d values must be in [0, 100]."""
        model_path = self._make_and_save_dummy_model(tmp_path)
        svc = _import_service()

        with mock.patch.object(svc, "_MODEL_PATH", model_path):
            # Reset cache so the patched path is used
            svc._model_cache = None
            svc._model_mtime = None

            df = _make_mart_df(n=10)
            results = svc.predict_early_warning(df)

        assert len(results) > 0, "Expected at least one result"
        for r in results:
            p = r["probability_30d"]
            assert 0.0 <= p <= 100.0, f"Probability out of range: {p}"

    def test_warning_band_matches_probability(self, tmp_path):
        """warning_band must be consistent with probability_30d thresholds."""
        model_path = self._make_and_save_dummy_model(tmp_path)
        svc = _import_service()

        with mock.patch.object(svc, "_MODEL_PATH", model_path):
            svc._model_cache = None
            svc._model_mtime = None
            df = _make_mart_df(n=10)
            results = svc.predict_early_warning(df)

        for r in results:
            p    = r["probability_30d"]
            band = r["warning_band"]
            if p >= 80:
                assert band == "high",   f"prob={p} should be 'high', got '{band}'"
            elif p >= 50:
                assert band == "medium", f"prob={p} should be 'medium', got '{band}'"
            else:
                assert band == "low",    f"prob={p} should be 'low', got '{band}'"


# ─── 4. Bank / government normalization ──────────────────────────────────────

class TestCustomerTypeNormalization:

    def _facts_with_ml_source(self, score: float, ctype_name: str) -> dict:
        """Build a minimal facts dict as the ML path would produce."""
        return {
            "source": "ml_model",
            "top_warning": {
                "customer_name":           ctype_name,
                "current_overdue_status":  0,
                "early_warning_score":     score,
                "warning_band":            "Cao" if score >= 80 else "Trung bình",
                "days_since_last_payment": 0,
                "current_outstanding":     1e9,
                "current_outstanding_fmt": "1.0 tỷ",
                "base_risk_score":         85,
                "customer_type":           "bank",
                "normalization_note":      "Ngân hàng thương mại, mức rủi ro được điều chỉnh xuống.",
                "signals":                 [],
                "suggested_preventive_actions": ["Theo dõi lịch thanh toán trong 48h"],
            },
            "warning_list": [],
            "is_rule_based": False,
        }

    def test_bank_score_capped_by_normalization(self):
        """For a bank customer, high ML score must be capped by customer-type logic."""
        try:
            mod = _import_copilot()
        except Exception as exc:
            pytest.skip(f"copilot not importable: {exc}")

        # Apply the normalization function directly
        score_in  = 95.0
        score_out, note = mod._apply_customer_type_normalization(score_in, "bank")
        assert score_out < score_in, (
            f"Bank customer score should be capped below {score_in}, got {score_out}"
        )
        assert note is not None, "Bank customer should have normalization note"

    def test_government_score_capped(self):
        try:
            mod = _import_copilot()
        except Exception as exc:
            pytest.skip(f"copilot not importable: {exc}")

        score_in  = 90.0
        score_out, note = mod._apply_customer_type_normalization(score_in, "government")
        assert score_out < score_in
        assert note is not None

    def test_sme_no_cap(self):
        """SME / private company scores must NOT be reduced."""
        try:
            mod = _import_copilot()
        except Exception as exc:
            pytest.skip(f"copilot not importable: {exc}")

        score_in  = 85.0
        score_out, _ = mod._apply_customer_type_normalization(score_in, "enterprise")
        assert score_out == score_in, (
            f"Enterprise customer score should not be capped: in={score_in} out={score_out}"
        )

    def test_normalization_applied_after_ml_prediction(self):
        """_build_early_warning_facts with ML source must still normalize bank customers."""
        try:
            mod = _import_copilot()
        except Exception as exc:
            pytest.skip(f"copilot not importable: {exc}")

        df = _make_mart_df(n=3)
        df.loc[0, "customer_name"] = "Ngân hàng Test BIDV"
        df.loc[0, "risk_probability"] = 0.92
        df.loc[0, "risk_score_100"]   = 92.0

        # Force ML path with a mock
        mock_results = [{
            "customer_id":              "CUS_0000",
            "customer_name":            "Ngân hàng Test BIDV",
            "probability_30d":          92.0,
            "warning_band":             "high",
            "warning_band_vn":          "Cao",
            "top_contributing_factors": ["Tỷ lệ trễ hạn tháng hiện tại (tăng)"],
            "source":                   "ml_model",
        }]

        with (
            mock.patch.object(mod, "_EW_ML_AVAILABLE", True),
            mock.patch.object(mod, "_ew_model_available", return_value=True),
            mock.patch.object(mod, "_ew_predict", return_value=mock_results),
        ):
            facts = mod._build_early_warning_facts(df)

        assert facts["source"] == "ml_model"
        top = facts["top_warning"]
        # Bank score 92 should be reduced
        assert top["early_warning_score"] < 92.0, (
            f"Bank score {top['early_warning_score']} should be < 92 after normalization"
        )


# ─── 5. Inference on empty / missing columns ─────────────────────────────────

class TestInferenceEdgeCases:

    def test_empty_dataframe_returns_empty_list(self):
        svc = _import_service()
        result = svc.predict_early_warning(pd.DataFrame())
        assert result == []

    def test_no_model_file_returns_empty_list(self, tmp_path):
        svc = _import_service()
        missing_path = tmp_path / "nonexistent.pkl"
        with mock.patch.object(svc, "_MODEL_PATH", missing_path):
            svc._model_cache = None
            svc._model_mtime = None
            result = svc.predict_early_warning(_make_mart_df())
        assert result == []

    def test_missing_columns_handled_gracefully(self, tmp_path):
        """Mart with only customer_name (all feature columns missing) must not crash."""
        svc = _import_service()

        # Build a trivial model
        tc = TestProbabilityRange()
        model_path = tc._make_and_save_dummy_model(tmp_path)

        df = pd.DataFrame([{"customer_name": "Công ty Rỗng", "customer_id": "X1"}])
        with mock.patch.object(svc, "_MODEL_PATH", model_path):
            svc._model_cache = None
            svc._model_mtime = None
            result = svc.predict_early_warning(df)

        assert isinstance(result, list)
        if result:
            assert 0.0 <= result[0]["probability_30d"] <= 100.0

    def test_all_zero_features_no_crash(self, tmp_path):
        """A row of all-zero features must produce a valid probability."""
        svc = _import_service()
        tc  = TestProbabilityRange()
        model_path = tc._make_and_save_dummy_model(tmp_path)

        df = pd.DataFrame([{
            "customer_id":                  "ZERO",
            "customer_name":                "Zero Customer",
            "risk_score_100":               0.0,
            "risk_probability":             0.0,
            "outstanding":                  0.0,
            "aging_days_since_last_payment": 0,
            "avg_delay_days":               0.0,
        }])
        with mock.patch.object(svc, "_MODEL_PATH", model_path):
            svc._model_cache = None
            svc._model_mtime = None
            result = svc.predict_early_warning(df)

        assert len(result) == 1
        assert 0.0 <= result[0]["probability_30d"] <= 100.0


# ─── 6. MLflow logging ────────────────────────────────────────────────────────

class TestMLflowLogging:

    def test_mlflow_log_called_when_available(self, tmp_path):
        """Training pipeline calls _log_mlflow with expected keys."""
        mod = _import_train_module()

        gold_df = _make_gold_df(n_customers=15, n_months=18)
        model_path = tmp_path / "early_warning_30d.pkl"
        meta_path  = tmp_path / "early_warning_30d_meta.json"

        logged_calls = []

        def _fake_log_mlflow(**kwargs):
            logged_calls.append(kwargs)

        with (
            mock.patch.object(mod, "MODEL_PATH", model_path),
            mock.patch.object(mod, "META_PATH",  meta_path),
            mock.patch.object(mod, "MODEL_DIR",  tmp_path),
            mock.patch.object(mod, "load_gold_features", return_value=gold_df),
            mock.patch.object(mod, "_log_mlflow", side_effect=_fake_log_mlflow),
        ):
            mod.main()

        assert len(logged_calls) == 1, "Expected exactly one _log_mlflow call"
        call = logged_calls[0]
        assert "params" in call
        assert "train_metrics" in call
        assert "test_metrics" in call
        assert "feature_names" in call
        assert "model" in call

    def test_mlflow_log_includes_feature_list(self, tmp_path):
        """MLflow params must contain the feature list as JSON."""
        mod = _import_train_module()
        gold_df = _make_gold_df(n_customers=15, n_months=18)
        model_path = tmp_path / "early_warning_30d.pkl"
        meta_path  = tmp_path / "early_warning_30d_meta.json"
        logged = []

        with (
            mock.patch.object(mod, "MODEL_PATH", model_path),
            mock.patch.object(mod, "META_PATH",  meta_path),
            mock.patch.object(mod, "MODEL_DIR",  tmp_path),
            mock.patch.object(mod, "load_gold_features", return_value=gold_df),
            mock.patch.object(mod, "_log_mlflow", side_effect=lambda **kw: logged.append(kw)),
        ):
            mod.main()

        assert logged[0]["feature_names"] == mod.ALL_FEATURES


# ─── 7. Copilot uses ML when available ───────────────────────────────────────

class TestCopilotUsesML:

    def test_copilot_uses_ml_source_when_model_available(self):
        """When ML model is available, facts dict has source='ml_model'."""
        try:
            mod = _import_copilot()
        except Exception as exc:
            pytest.skip(f"copilot not importable: {exc}")

        mock_ml_results = [{
            "customer_id":              "CUS_0001",
            "customer_name":            "Công ty Alpha",
            "probability_30d":          73.5,
            "warning_band":             "medium",
            "warning_band_vn":          "Trung bình",
            "top_contributing_factors": [
                "Tỷ lệ trễ hạn tháng hiện tại (tăng)",
                "Dư nợ quá hạn (3 tháng) (tăng)",
            ],
            "source": "ml_model",
        }]

        df = _make_mart_df(n=5)

        with (
            mock.patch.object(mod, "_EW_ML_AVAILABLE", True),
            mock.patch.object(mod, "_ew_model_available", return_value=True),
            mock.patch.object(mod, "_ew_predict", return_value=mock_ml_results),
        ):
            facts = mod._build_early_warning_facts(df)

        assert facts.get("source") == "ml_model", (
            f"Expected source='ml_model', got '{facts.get('source')}'"
        )
        assert facts.get("is_rule_based") is False

    def test_format_answer_no_uoc_tinh_for_ml(self):
        """When source=ml_model, answer must NOT say 'ước tính nội bộ'."""
        try:
            mod = _import_copilot()
        except Exception as exc:
            pytest.skip(f"copilot not importable: {exc}")

        facts = {
            "source": "ml_model",
            "top_warning": {
                "customer_name":               "Công ty Alpha",
                "current_overdue_status":      0,
                "early_warning_score":         73.5,
                "warning_band":                "Trung bình",
                "days_since_last_payment":     0,
                "current_outstanding":         5e8,
                "current_outstanding_fmt":     "500 triệu",
                "base_risk_score":             74,
                "customer_type":               "enterprise",
                "normalization_note":          None,
                "signals":                     ["Tỷ lệ trễ hạn tháng hiện tại (tăng)"],
                "suggested_preventive_actions": ["Theo dõi lịch thanh toán trong 48h"],
            },
            "warning_list": [],
            "is_rule_based": False,
        }

        result = mod._format_early_warning_answer(facts)
        answer = result["answer"]

        assert "ước tính nội bộ" not in answer, (
            "ML source must NOT say 'ước tính nội bộ' in the answer"
        )
        assert "Khuyến nghị" in answer
        assert "30 ngày tới" in answer
        assert "Tuy nhiên" in answer

    def test_format_answer_ml_mentions_model(self):
        """ML source answer must state it came from a predictive model."""
        try:
            mod = _import_copilot()
        except Exception as exc:
            pytest.skip(f"copilot not importable: {exc}")

        facts = {
            "source": "ml_model",
            "top_warning": {
                "customer_name":               "Công ty Beta",
                "current_overdue_status":      0,
                "early_warning_score":         82.0,
                "warning_band":                "Cao",
                "days_since_last_payment":     0,
                "current_outstanding":         1e9,
                "current_outstanding_fmt":     "1.0 tỷ",
                "base_risk_score":             82,
                "customer_type":               "enterprise",
                "normalization_note":          None,
                "signals":                     [],
                "suggested_preventive_actions": [],
            },
            "warning_list": [],
            "is_rule_based": False,
        }

        result = mod._format_early_warning_answer(facts)
        answer = result["answer"]
        # Must reference the ML model in the note
        assert "mô hình" in answer.lower() or "XGBoost" in answer, (
            "ML source answer should mention 'mô hình' or 'XGBoost'"
        )


# ─── 8. Fallback when model missing ──────────────────────────────────────────

class TestRuleBasedFallback:

    def test_fallback_when_ml_unavailable(self):
        """When _EW_ML_AVAILABLE=False, facts must use rule-based source."""
        try:
            mod = _import_copilot()
        except Exception as exc:
            pytest.skip(f"copilot not importable: {exc}")

        df = _make_mart_df(n=5)

        with mock.patch.object(mod, "_EW_ML_AVAILABLE", False):
            facts = mod._build_early_warning_facts(df)

        assert facts.get("source") == "rule_based"
        assert facts.get("is_rule_based") is True

    def test_fallback_when_model_file_missing(self):
        """When model file not on disk, copilot falls back to rule-based."""
        try:
            mod = _import_copilot()
        except Exception as exc:
            pytest.skip(f"copilot not importable: {exc}")

        df = _make_mart_df(n=5)

        with (
            mock.patch.object(mod, "_EW_ML_AVAILABLE", True),
            mock.patch.object(mod, "_ew_model_available", return_value=False),
        ):
            facts = mod._build_early_warning_facts(df)

        assert facts.get("source") == "rule_based"

    def test_fallback_answer_says_uoc_tinh(self):
        """Rule-based answer must contain 'ước tính'."""
        try:
            mod = _import_copilot()
        except Exception as exc:
            pytest.skip(f"copilot not importable: {exc}")

        facts = {
            "source": "rule_based",
            "top_warning": {
                "customer_name":               "Công ty Gamma",
                "current_overdue_status":      20,
                "early_warning_score":         61.0,
                "warning_band":                "Trung bình",
                "days_since_last_payment":     20,
                "current_outstanding":         8e8,
                "current_outstanding_fmt":     "800 triệu",
                "base_risk_score":             60,
                "customer_type":               "enterprise",
                "normalization_note":          None,
                "signals":                     ["Thời gian chậm thanh toán gần đây: 20 ngày"],
                "suggested_preventive_actions": ["Theo dõi lịch thanh toán trong 48h"],
            },
            "warning_list": [],
            "is_rule_based": True,
        }

        result = mod._format_early_warning_answer(facts)
        answer = result["answer"]
        assert "ước tính" in answer, (
            "Rule-based answer must contain 'ước tính'"
        )


# ─── 9. TRACE logging ─────────────────────────────────────────────────────────

class TestTraceLogging:

    def test_trace_early_warning_30d_emitted(self):
        """[TRACE_EARLY_WARNING_30D] must be printed when formatting the answer."""
        try:
            mod = _import_copilot()
        except Exception as exc:
            pytest.skip(f"copilot not importable: {exc}")

        facts = {
            "source": "rule_based",
            "top_warning": {
                "customer_name":               "Trace Test Co",
                "current_overdue_status":      0,
                "early_warning_score":         55.0,
                "warning_band":                "Trung bình",
                "days_since_last_payment":     0,
                "current_outstanding":         3e8,
                "current_outstanding_fmt":     "300 triệu",
                "base_risk_score":             55,
                "customer_type":               "enterprise",
                "normalization_note":          None,
                "signals":                     [],
                "suggested_preventive_actions": [],
            },
            "warning_list": [],
            "is_rule_based": True,
        }

        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            mod._format_early_warning_answer(facts)

        output = buf.getvalue()
        assert "[TRACE_EARLY_WARNING_30D]" in output, (
            f"[TRACE_EARLY_WARNING_30D] not in stdout: {output!r}"
        )

    def test_trace_inference_emitted(self, tmp_path):
        """[TRACE_EARLY_WARNING_INFERENCE] must be printed when predict_early_warning is called."""
        svc = _import_service()
        tc  = TestProbabilityRange()
        model_path = tc._make_and_save_dummy_model(tmp_path)

        buf = io.StringIO()
        with (
            mock.patch.object(svc, "_MODEL_PATH", model_path),
            mock.patch("sys.stdout", buf),
        ):
            svc._model_cache = None
            svc._model_mtime = None
            svc.predict_early_warning(_make_mart_df(n=3))

        output = buf.getvalue()
        assert "[TRACE_EARLY_WARNING_INFERENCE]" in output, (
            f"[TRACE_EARLY_WARNING_INFERENCE] not found in stdout: {output!r}"
        )

    def test_trace_model_loaded_emitted(self, tmp_path):
        """[TRACE_EARLY_WARNING_MODEL] must be printed when model is loaded."""
        svc = _import_service()
        tc  = TestProbabilityRange()
        model_path = tc._make_and_save_dummy_model(tmp_path)

        buf = io.StringIO()
        with (
            mock.patch.object(svc, "_MODEL_PATH", model_path),
            mock.patch("sys.stdout", buf),
        ):
            svc._model_cache = None
            svc._model_mtime = None
            svc.load_early_warning_model()

        output = buf.getvalue()
        assert "[TRACE_EARLY_WARNING_MODEL]" in output, (
            f"[TRACE_EARLY_WARNING_MODEL] not found in stdout: {output!r}"
        )

    def test_trace_train_emitted(self, tmp_path):
        """[TRACE_EARLY_WARNING_TRAIN] must appear during training."""
        mod = _import_train_module()
        gold_df    = _make_gold_df(n_customers=12, n_months=18)
        model_path = tmp_path / "early_warning_30d.pkl"
        meta_path  = tmp_path / "early_warning_30d_meta.json"

        buf = io.StringIO()
        with (
            mock.patch.object(mod, "MODEL_PATH", model_path),
            mock.patch.object(mod, "META_PATH",  meta_path),
            mock.patch.object(mod, "MODEL_DIR",  tmp_path),
            mock.patch.object(mod, "load_gold_features", return_value=gold_df),
            mock.patch.object(mod, "_log_mlflow", return_value=None),
            mock.patch("sys.stdout", buf),
        ):
            mod.main()

        output = buf.getvalue()
        assert "[TRACE_EARLY_WARNING_TRAIN]" in output, (
            f"[TRACE_EARLY_WARNING_TRAIN] not found in stdout: {output!r}"
        )
