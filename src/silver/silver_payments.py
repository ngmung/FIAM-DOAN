import argparse
import sys
from pathlib import Path

from pyspark.sql import functions as F
from src.common.spark_session import create_spark

LEGACY_IN_PATH = "data/bronze/bronze_thu_tien"
LEGACY_OUT_PATH = "data/silver/silver_payments"


def _resolve_paths(company_id: str | None) -> tuple[str, str]:
    if not company_id:
        return LEGACY_IN_PATH, LEGACY_OUT_PATH
    try:
        _root = Path(__file__).resolve().parents[2]
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from app.company_paths import get_bronze_dir, get_silver_dir
        return (
            str(get_bronze_dir(company_id) / "bronze_thu_tien"),
            str(get_silver_dir(company_id) / "silver_payments"),
        )
    except ImportError:
        _root = Path(__file__).resolve().parents[2]
        base = _root / "data" / "companies" / company_id
        return (
            str(base / "bronze" / "bronze_thu_tien"),
            str(base / "silver" / "silver_payments"),
        )


def main():
    parser = argparse.ArgumentParser(description="Silver layer: payments")
    parser.add_argument("--company-id", default=None, help="Tenant company ID")
    args = parser.parse_args()
    company_id = (args.company_id or "").strip() or None

    in_path, out_path = _resolve_paths(company_id)

    if company_id:
        print(f"[silver_payments] company_id={company_id}")
    else:
        print("[silver_payments] No company_id — using legacy global paths")
    print(f"[silver_payments] in ={in_path}")
    print(f"[silver_payments] out={out_path}")

    if not Path(in_path).exists():
        print(
            f"ERROR: bronze_thu_tien không tồn tại: {in_path}\n"
            f"Hãy chạy bronze_thu_tien.py --company-id {company_id or ''} trước.",
            file=sys.stderr,
        )
        sys.exit(1)

    spark = create_spark("silver_payments")

    df = spark.read.parquet(in_path)

    result = (
        df.groupBy("customer_name_std", "month")
        .agg(
            F.sum("payment_amount").alias("total_payment"),
            F.count("*").alias("payment_count"),
            F.avg("payment_amount").alias("avg_payment_value"),
            F.max("payment_date").alias("last_payment_date")
        )
    )

    result.write.mode("overwrite").parquet(out_path)
    print(f"Saved to {out_path}")


if __name__ == "__main__":
    main()
