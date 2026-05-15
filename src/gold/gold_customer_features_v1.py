import argparse
import sys
from pathlib import Path

from pyspark.sql import functions as F
from pyspark.sql.window import Window
from src.common.spark_session import create_spark

LEGACY_IN_PATH = "data/silver/silver_customer_monthly_base"
LEGACY_OUT_PATH = "data/gold/gold_customer_features_v1"


def _resolve_paths(company_id: str | None) -> tuple[str, str]:
    if not company_id:
        return LEGACY_IN_PATH, LEGACY_OUT_PATH
    try:
        _root = Path(__file__).resolve().parents[2]
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from app.company_paths import get_gold_dir, get_silver_dir
        return (
            str(get_silver_dir(company_id) / "silver_customer_monthly_base"),
            str(get_gold_dir(company_id) / "gold_customer_features_v1"),
        )
    except ImportError:
        _root = Path(__file__).resolve().parents[2]
        base = _root / "data" / "companies" / company_id
        return (
            str(base / "silver" / "silver_customer_monthly_base"),
            str(base / "gold" / "gold_customer_features_v1"),
        )


def main():
    parser = argparse.ArgumentParser(description="Gold layer: customer features v1")
    parser.add_argument("--company-id", default=None, help="Tenant company ID")
    args = parser.parse_args()
    company_id = (args.company_id or "").strip() or None

    in_path, out_path = _resolve_paths(company_id)

    if company_id:
        print(f"[gold_features_v1] company_id={company_id}")
    else:
        print("[gold_features_v1] No company_id — using legacy global paths")
    print(f"[gold_features_v1] in ={in_path}")
    print(f"[gold_features_v1] out={out_path}")

    if not Path(in_path).exists():
        print(
            f"ERROR: silver_customer_monthly_base không tồn tại: {in_path}\n"
            f"Hãy chạy silver_customer_monthly_base.py --company-id {company_id or ''} trước.",
            file=sys.stderr,
        )
        sys.exit(1)

    spark = create_spark("gold_features_v1")

    df = spark.read.parquet(in_path)

    window_spec = Window.partitionBy("customer_name_std").orderBy("month")

    # Tạo lag features
    df = df.withColumn("sales_lag_1", F.lag("total_sales", 1).over(window_spec))
    df = df.withColumn("sales_lag_3", F.lag("total_sales", 3).over(window_spec))

    df = df.withColumn("payment_lag_1", F.lag("total_payment", 1).over(window_spec))
    df = df.withColumn("payment_lag_3", F.lag("total_payment", 3).over(window_spec))

    df = df.withColumn("gap_lag_1", F.lag("gap", 1).over(window_spec))

    # Chỉ giữ các cột cần thiết cho gold_v1
    df = df.select(
        "customer_id",
        "customer_name",
        "customer_name_std",
        "month",
        "snapshot_date",
        "total_sales",
        "invoice_count",
        "avg_invoice_value",
        "max_invoice_value",
        "total_payment",
        "payment_count",
        "avg_payment_value",
        "last_payment_date",
        "gap",
        "payment_ratio",
        "has_sales",
        "has_payment",
        "sales_lag_1",
        "sales_lag_3",
        "payment_lag_1",
        "payment_lag_3",
        "gap_lag_1",
    )

    df.write.mode("overwrite").parquet(out_path)
    print(f"Saved to {out_path}")


if __name__ == "__main__":
    main()
