"""Unit tests for ml_model_service — pure functions + mocked data loading."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from services.ml_model_service import (
    FEATURES,
    _native_float,
    _path_mtime,
)


# ── _native_float ──────────────────────────────────────────────────────────────

class TestNativeFloat:
    def test_plain_float(self):
        assert _native_float(1.0) == 1.0

    def test_zero(self):
        assert _native_float(0) == 0.0

    def test_integer(self):
        assert _native_float(42) == 42.0

    def test_numpy_float64(self):
        result = _native_float(np.float64(0.75))
        assert isinstance(result, float)
        assert result == 0.75

    def test_numpy_int32(self):
        result = _native_float(np.int32(7))
        assert isinstance(result, float)
        assert result == 7.0

    def test_float_nan_returns_default(self):
        assert _native_float(float("nan")) == 0.0

    def test_numpy_nan_returns_default(self):
        assert _native_float(np.nan) == 0.0

    def test_none_returns_default(self):
        assert _native_float(None) == 0.0

    def test_custom_default_on_nan(self):
        assert _native_float(float("nan"), default=99.0) == 99.0

    def test_custom_default_on_none(self):
        assert _native_float(None, default=-1.0) == -1.0

    def test_large_value(self):
        assert _native_float(1e9) == 1e9

    def test_negative_value(self):
        assert _native_float(-0.5) == -0.5


# ── _path_mtime ────────────────────────────────────────────────────────────────

class TestPathMtime:
    def test_nonexistent_returns_none(self, tmp_path):
        assert _path_mtime(tmp_path / "no_file.pkl") is None

    def test_existing_file_returns_float(self, tmp_path):
        p = tmp_path / "model.pkl"
        p.write_bytes(b"data")
        result = _path_mtime(p)
        assert isinstance(result, float)
        assert result > 0

    def test_directory_returns_float(self, tmp_path):
        result = _path_mtime(tmp_path)
        assert isinstance(result, float)

    def test_mtime_changes_after_write(self, tmp_path):
        import time
        p = tmp_path / "file.txt"
        p.write_text("v1")
        t1 = _path_mtime(p)
        time.sleep(0.05)
        p.write_text("v2")
        t2 = _path_mtime(p)
        assert t2 >= t1


# ── FEATURES constant ──────────────────────────────────────────────────────────

class TestFeatureList:
    def test_count(self):
        assert len(FEATURES) == 12

    def test_no_duplicates(self):
        assert len(FEATURES) == len(set(FEATURES))

    def test_key_features_present(self):
        for feat in ["late_ratio_3m", "avg_delay_3m", "collection_ratio_3m",
                     "overdue_amt_3m", "trend_late_1m_vs_3m"]:
            assert feat in FEATURES

    def test_no_future_keywords(self):
        forbidden = ["next", "future", "lead", "t+1"]
        for feat in FEATURES:
            for kw in forbidden:
                assert kw not in feat.lower(), f"Feature '{feat}' may cause leakage"


# ── score_customers_with_model (mocked) ───────────────────────────────────────

class TestScoreCustomers:
    def test_returns_empty_when_model_none(self, mocker):
        mocker.patch("services.ml_model_service._load_model", return_value=(None, None))
        from services.ml_model_service import score_customers_with_model
        assert score_customers_with_model().empty

    def test_returns_empty_when_gold_empty(self, mocker):
        mock_model = mocker.MagicMock()
        mocker.patch("services.ml_model_service._load_model", return_value=(mock_model, {}))
        mocker.patch("services.ml_model_service.get_latest_gold_snapshot",
                     return_value=pd.DataFrame())
        from services.ml_model_service import score_customers_with_model
        assert score_customers_with_model().empty

    def test_risk_levels_assigned_correctly(self, mocker):
        mock_model = mocker.MagicMock()
        # C1→prob=0.80 (Cao), C2→prob=0.50 (Trung bình), C3→prob=0.20 (Thấp)
        mock_model.predict_proba.return_value = np.array([
            [0.20, 0.80],
            [0.50, 0.50],
            [0.80, 0.20],
        ])
        gold = pd.DataFrame({
            "customer_id": ["C1", "C2", "C3"],
            "year_month":  ["2024-11"] * 3,
            **{f: [0.0] * 3 for f in FEATURES},
        })
        mocker.patch("services.ml_model_service._load_model", return_value=(mock_model, {}))
        mocker.patch("services.ml_model_service.get_latest_gold_snapshot", return_value=gold)

        from services.ml_model_service import score_customers_with_model
        result = score_customers_with_model()

        assert len(result) == 3
        row = result.set_index("customer_id")
        assert row.loc["C1", "risk_level"] == "Cao"
        assert row.loc["C2", "risk_level"] == "Trung bình"
        assert row.loc["C3", "risk_level"] == "Thấp"

    def test_risk_score_range(self, mocker):
        mock_model = mocker.MagicMock()
        mock_model.predict_proba.return_value = np.array([[0.3, 0.7]])
        gold = pd.DataFrame({
            "customer_id": ["C1"],
            "year_month":  ["2024-11"],
            **{f: [0.0] for f in FEATURES},
        })
        mocker.patch("services.ml_model_service._load_model", return_value=(mock_model, {}))
        mocker.patch("services.ml_model_service.get_latest_gold_snapshot", return_value=gold)

        from services.ml_model_service import score_customers_with_model
        result = score_customers_with_model()
        score = result.iloc[0]["risk_score"]
        assert 0 <= score <= 100

    def test_sorted_descending_by_probability(self, mocker):
        mock_model = mocker.MagicMock()
        mock_model.predict_proba.return_value = np.array([
            [0.6, 0.4], [0.1, 0.9], [0.7, 0.3],
        ])
        gold = pd.DataFrame({
            "customer_id": ["C1", "C2", "C3"],
            "year_month":  ["2024-11"] * 3,
            **{f: [0.0] * 3 for f in FEATURES},
        })
        mocker.patch("services.ml_model_service._load_model", return_value=(mock_model, {}))
        mocker.patch("services.ml_model_service.get_latest_gold_snapshot", return_value=gold)

        from services.ml_model_service import score_customers_with_model
        result = score_customers_with_model()
        probs = result["risk_probability"].tolist()
        assert probs == sorted(probs, reverse=True)


# ── is_model_available + get_model_meta (mocked) ─────────────────────────────

class TestModelMeta:
    def test_is_model_available_false_when_missing(self, tmp_path, mocker):
        mocker.patch("services.ml_model_service.MODEL_PATH", tmp_path / "no_model.pkl")
        mocker.patch("services.ml_model_service.GOLD_PATH",  tmp_path / "no_gold")
        from services.ml_model_service import is_model_available
        assert not is_model_available()

    def test_get_model_meta_returns_dict(self, mocker):
        mocker.patch("services.ml_model_service._load_model", return_value=(None, {"test_auc": 0.92}))
        from services.ml_model_service import get_model_meta
        meta = get_model_meta()
        assert isinstance(meta, dict)
        assert meta.get("test_auc") == 0.92

    def test_get_model_meta_empty_when_none(self, mocker):
        mocker.patch("services.ml_model_service._load_model", return_value=(None, None))
        from services.ml_model_service import get_model_meta
        assert get_model_meta() == {}
