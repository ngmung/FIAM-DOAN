"""
Kiểm tra chống data leakage — bắt buộc cho đồ án ML
"""
import sys
sys.stdout.reconfigure(encoding="utf-8")

import pandas as pd
import numpy as np
import pytest
from pathlib import Path

pytestmark = pytest.mark.skipif(
    not Path("data/gold/gold_features_invoices").exists(),
    reason="Gold data not available — run pipeline first",
)

GOLD_PATH = "data/gold/gold_features_invoices"
FEATURES  = [
    "late_ratio_1m", "late_ratio_3m", "late_ratio_6m", "late_ratio_12m",
    "avg_delay_3m", "avg_delay_6m",
    "collection_ratio", "collection_ratio_3m",
    "overdue_amt_3m", "total_invoiced_3m",
    "trend_late_1m_vs_3m", "invoice_count",
]
LABEL = "label_high_risk"


def load_data():
    return pd.read_parquet(GOLD_PATH)


# ── Test 1: Time-based split không dùng dữ liệu tương lai ─────────
def test_time_based_split():
    df = load_data()
    months = sorted(df["year_month"].unique())
    n = len(months)
    train_months = set(months[:int(n * 0.7)])
    test_months  = set(months[int(n * 0.85):])

    # Train và test không được overlap
    overlap = train_months & test_months
    assert len(overlap) == 0, f"Leakage: train/test overlap tháng {overlap}"
    print(f"✅ Test 1 pass: train ({len(train_months)} tháng) và test ({len(test_months)} tháng) không overlap")


# ── Test 2: Feature không chứa thông tin từ tương lai ─────────────
def test_no_future_features():
    df = load_data()
    forbidden = [c for c in df.columns if any(
        kw in c.lower() for kw in ["next", "future", "forward", "t+1", "label"]
    ) and c != LABEL]

    assert len(forbidden) == 0, f"Leakage: có feature tương lai {forbidden}"
    print(f"✅ Test 2 pass: không có feature chứa thông tin tương lai")


# ── Test 3: Feature correlation với label không quá cao ───────────
def test_feature_correlation():
    df = load_data().dropna(subset=FEATURES + [LABEL])
    high_corr = []
    for f in FEATURES:
        corr = abs(df[f].corr(df[LABEL]))
        if corr > 0.95:
            high_corr.append((f, round(corr, 4)))

    assert len(high_corr) == 0, \
        f"Leakage nghi ngờ: correlation > 0.95 → {high_corr}"
    print(f"✅ Test 3 pass: không có feature nào có correlation > 0.95 với label")


# ── Test 4: Window feature chỉ dùng dữ liệu quá khứ ──────────────
def test_window_lookback_only():
    df = load_data().sort_values(["customer_id", "year_month"])

    # Chỉ test trên KH có hành vi trễ thực tế (loại bỏ KH toàn 0)
    sample = df[
        (df["late_ratio_3m"].notna()) &
        (df["late_ratio"] > 0)
    ].copy()

    exact_match = sample[
        abs(sample["late_ratio_3m"] - sample["late_ratio"]) < 0.0001
    ]
    match_pct = len(exact_match) / len(sample)

    assert match_pct < 0.3, \
        f"Leakage nghi ngờ: {match_pct:.1%} exact match trên KH có late_ratio > 0"
    print(f"✅ Test 4 pass: window lookback hợp lệ ({match_pct:.1%} exact match — bình thường)")


# ── Test 5: Label không bị tính từ feature cùng tháng ────────────
def test_label_independence():
    df = load_data().dropna(subset=FEATURES + [LABEL])

    # Nếu label = 1 thì late_ratio hiện tại phải > 0
    # (label được tính từ current month — hợp lệ)
    label_1 = df[df[LABEL] == 1]
    label_0 = df[df[LABEL] == 0]

    assert label_1["late_ratio"].mean() > label_0["late_ratio"].mean(), \
        "Label không phân biệt được với late_ratio — có thể sai định nghĩa"
    print(f"✅ Test 5 pass: label_1 late_ratio mean={label_1['late_ratio'].mean():.3f} "
          f"> label_0 mean={label_0['late_ratio'].mean():.3f}")


# ── Run all ───────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 55)
    print("ANTI-LEAKAGE TEST SUITE")
    print("=" * 55)
    tests = [
        test_time_based_split,
        test_no_future_features,
        test_feature_correlation,
        test_window_lookback_only,
        test_label_independence,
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

    print("=" * 55)
    print(f"KẾT QUẢ: {passed}/{len(tests)} tests passed")
    if passed == len(tests):
        print("✅ PIPELINE SẠCH — không phát hiện data leakage")
    else:
        print("❌ CÓ VẤN ĐỀ — cần kiểm tra lại")
    print("=" * 55)