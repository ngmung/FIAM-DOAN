import argparse
import sys
from pathlib import Path

from pyspark.sql import functions as F
from pyspark.sql.window import Window
from src.common.spark_session import create_spark

LEGACY_IN_PATH = "data/gold/gold_customer_features_v1"
LEGACY_OUT_PATH = "data/gold/gold_customer_features_v2"


def _resolve_paths(company_id: str | None) -> tuple[str, str]:
    if not company_id:
        return LEGACY_IN_PATH, LEGACY_OUT_PATH
    try:
        _root = Path(__file__).resolve().parents[2]
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from app.company_paths import get_gold_dir
        gold = get_gold_dir(company_id)
        return (
            str(gold / "gold_customer_features_v1"),
            str(gold / "gold_customer_features_v2"),
        )
    except ImportError:
        _root = Path(__file__).resolve().parents[2]
        gold = _root / "data" / "companies" / company_id / "gold"
        return (
            str(gold / "gold_customer_features_v1"),
            str(gold / "gold_customer_features_v2"),
        )


def main():
    parser = argparse.ArgumentParser(description="Gold layer: customer features v2")
    parser.add_argument("--company-id", default=None, help="Tenant company ID")
    args = parser.parse_args()
    company_id = (args.company_id or "").strip() or None

    in_path, out_path = _resolve_paths(company_id)

    if company_id:
        print(f"[gold_features_v2] company_id={company_id}")
    else:
        print("[gold_features_v2] No company_id — using legacy global paths")
    print(f"[gold_features_v2] in ={in_path}")
    print(f"[gold_features_v2] out={out_path}")

    if not Path(in_path).exists():
        print(
            f"ERROR: gold_customer_features_v1 không tồn tại: {in_path}\n"
            f"Hãy chạy gold_customer_features_v1.py --company-id {company_id or ''} trước.",
            file=sys.stderr,
        )
        sys.exit(1)

    spark = create_spark("gold_features_v2")

    df = spark.read.parquet(in_path)

    w3 = (
        Window.partitionBy("customer_name_std")
        .orderBy("month")
        .rowsBetween(-2, 0)
    )

    df = df.withColumn("sales_3m_sum", F.sum("total_sales").over(w3))
    df = df.withColumn("payment_3m_sum", F.sum("total_payment").over(w3))
    df = df.withColumn("gap_3m_avg", F.avg("gap").over(w3))
    df = df.withColumn("payment_ratio_3m_avg", F.avg("payment_ratio").over(w3))

    df = df.withColumn(
        "months_no_payment_3m",
        F.sum(F.when(F.col("has_payment") == 0, 1).otherwise(0)).over(w3)
    )

    df.write.mode("overwrite").parquet(out_path)
    print(f"Saved to {out_path}")


if __name__ == "__main__":
    main()
