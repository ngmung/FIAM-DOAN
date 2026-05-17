"""Test Spark ETL pipeline"""
import sys
sys.stdout.reconfigure(encoding="utf-8")
import pandas as pd
import pytest
from pathlib import Path

pytestmark = pytest.mark.skipif(
    not Path("data/bronze/invoices").exists(),
    reason="ETL data not available — run pipeline first",
)


def test_bronze_exists():
    path = Path("data/bronze/invoices")
    assert path.exists(), "Bronze layer không tồn tại"
    files = list(path.rglob("*.parquet"))
    assert len(files) > 0, "Bronze không có file parquet"
    print(f"✅ Bronze: {len(files)} parquet files")


def test_silver_row_count():
    df = pd.read_parquet("data/silver/silver_invoices_monthly")
    assert len(df) >= 10_000, f"Silver quá ít dòng: {len(df)}"
    assert "customer_id" in df.columns
    assert "year_month" in df.columns
    assert "late_ratio" in df.columns
    print(f"✅ Silver: {len(df):,} rows, schema OK")


def test_gold_features():
    df = pd.read_parquet("data/gold/gold_features_invoices")
    required = [
        "late_ratio_1m", "late_ratio_3m", "late_ratio_6m",
        "avg_delay_3m", "collection_ratio_3m", "trend_late_1m_vs_3m"
    ]
    for col in required:
        assert col in df.columns, f"Missing feature: {col}"
    assert len(df) >= 10_000, f"Gold quá ít dòng: {len(df)}"
    print(f"✅ Gold: {len(df):,} rows, {len(df.columns)} features")


def test_no_null_keys():
    silver = pd.read_parquet("data/silver/silver_invoices_monthly")
    null_cid = silver["customer_id"].isna().sum()
    assert null_cid == 0, f"Silver có {null_cid} null customer_id"
    print(f"✅ No null keys in Silver")


def test_partition_by_year_month():
    bronze = Path("data/bronze/invoices")
    subdirs = [d.name for d in bronze.iterdir() if d.is_dir()]
    year_month_dirs = [d for d in subdirs if d.startswith("year_month=")]
    assert len(year_month_dirs) >= 12, \
        f"Bronze partition không đủ: {len(year_month_dirs)} dirs"
    print(f"✅ Bronze partitioned: {len(year_month_dirs)} year_month partitions")


def test_gold_label_balance():
    df = pd.read_parquet("data/gold/gold_features_invoices")
    if "label_high_risk" in df.columns:
        pos_ratio = df["label_high_risk"].mean()
        assert 0.01 < pos_ratio < 0.5, \
            f"Label imbalance quá nghiêm trọng: {pos_ratio:.1%}"
        print(f"✅ Label balance: {pos_ratio:.1%} positive")


if __name__ == "__main__":
    print("=" * 50)
    print("ETL PIPELINE TEST SUITE")
    print("=" * 50)
    tests = [
        test_bronze_exists,
        test_silver_row_count,
        test_gold_features,
        test_no_null_keys,
        test_partition_by_year_month,
        test_gold_label_balance,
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
        print("✅ ETL PIPELINE SẠCH")
    print("=" * 50)