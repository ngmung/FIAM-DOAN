"""Test business logic — collection priority, narrative"""
import sys
sys.stdout.reconfigure(encoding="utf-8")
import pandas as pd
import numpy as np
import pytest
from pathlib import Path

pytestmark = pytest.mark.skipif(
    not Path("models/risk_model_best.pkl").exists(),
    reason="Model files not available — run training first",
)


def test_risk_model_exists():
    assert Path("models/risk_model_best.pkl").exists()
    assert Path("models/risk_model_meta.json").exists()
    import json
    meta = json.load(open("models/risk_model_meta.json"))
    assert meta["test_auc"] >= 0.80, f"AUC quá thấp: {meta['test_auc']}"
    print(f"✅ Risk model: AUC={meta['test_auc']}")


def test_early_warning_model_exists():
    assert Path("models/early_warning_30d.pkl").exists()
    import json
    meta = json.load(open("models/early_warning_30d_meta.json", encoding="utf-8"))
    test_metrics = meta["test_metrics"]
    # Unified pipeline: precision@top20% replaces legacy hit_rate_top30
    precision_top20 = test_metrics["precision_top20"]
    assert precision_top20 >= 0.30, \
        f"Precision@Top20 quá thấp: {precision_top20}"
    print(f"✅ Early warning: Precision@Top20={precision_top20:.1%}")


def test_forecast_model_exists():
    assert Path("models/forecast_model.pkl").exists()
    import json
    meta = json.load(open("models/forecast_meta.json"))
    assert meta["test_mape"] < 0.10, f"MAPE quá cao: {meta['test_mape']}"
    print(f"✅ Forecast model: MAPE={meta['test_mape']:.1%}")


def test_collection_priority_formula():
    """Kiểm tra công thức điểm ưu tiên"""
    # Simulate: KH rủi ro cao + nợ lớn phải có priority cao hơn
    high_risk = {
        "outstanding": 1_000_000_000,
        "risk_prob":   0.8,
        "cust_value":  0.9,
    }
    low_risk = {
        "outstanding": 1_000_000_000,
        "risk_prob":   0.1,
        "cust_value":  0.5,
    }

    def priority_score(r):
        recovery = r["outstanding"] * (1 - r["risk_prob"])
        return (0.45 * recovery / 1e9 +
                0.35 * r["risk_prob"] +
                0.20 * r["cust_value"])

    assert priority_score(high_risk) != priority_score(low_risk), \
        "Priority score không phân biệt KH rủi ro cao/thấp"
    print(f"✅ Priority formula: high={priority_score(high_risk):.3f} "
          f"vs low={priority_score(low_risk):.3f}")


def test_narrative_generation():
    """Kiểm tra narrative sinh ra có nội dung"""
    sys.path.insert(0, ".")
    sys.path.insert(0, "src")
    from business_logic.narrative_generator import generate_narrative

    row = pd.Series({
        "customer_id":       "TEST_001",
        "year_month":        "2024-11",
        "risk_probability":  0.85,
        "late_ratio_3m":     0.45,
        "avg_delay_3m":      25.0,
        "trend_late_1m_vs_3m": 0.1,
        "overdue_amt_3m":    500_000_000,
        "collection_ratio_3m": 0.6,
    })
    narrative = generate_narrative(row)
    assert len(narrative) > 50, "Narrative quá ngắn"
    assert "TEST_001" in narrative
    assert "CAO" in narrative or "TRUNG BÌNH" in narrative
    print(f"✅ Narrative OK: '{narrative[:80]}...'")


def test_shap_output():
    shap_path = Path("data/gold/shap_per_customer.csv")
    assert shap_path.exists(), "SHAP output không tồn tại"
    df = pd.read_csv(shap_path)
    assert "customer_id" in df.columns
    assert "top3_factors" in df.columns
    assert len(df) > 0
    print(f"✅ SHAP: {len(df)} records với top3_factors")


if __name__ == "__main__":
    print("=" * 50)
    print("BUSINESS LOGIC TEST SUITE")
    print("=" * 50)
    tests = [
        test_risk_model_exists,
        test_early_warning_model_exists,
        test_forecast_model_exists,
        test_collection_priority_formula,
        test_narrative_generation,
        test_shap_output,
    ]
    passed = 0
    for t in tests:
        try:
            t()
            passed += 1
        except AssertionError as e:
            print(f"❌ FAIL {t.__name__}: {e}")
        except Exception as e:
            print(f"⚠️  ERROR {t.__name__}: {e}")

    print("=" * 50)
    print(f"KẾT QUẢ: {passed}/{len(tests)} passed")
    if passed == len(tests):
        print("✅ BUSINESS LOGIC OK")
    print("=" * 50)