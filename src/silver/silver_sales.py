import argparse
import sys
from pathlib import Path

from pyspark.sql import functions as F
from src.common.spark_session import create_spark

LEGACY_IN_PATH = "data/bronze/bronze_ban_hang"
LEGACY_CUSTOMER_PATH = "data/silver/silver_customers"
LEGACY_OUT_PATH = "data/silver/silver_sales"


def _resolve_paths(company_id: str | None) -> tuple[str, str, str]:
    if not company_id:
        return LEGACY_IN_PATH, LEGACY_CUSTOMER_PATH, LEGACY_OUT_PATH
    try:
        _root = Path(__file__).resolve().parents[2]
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from app.company_paths import get_bronze_dir, get_silver_dir
        return (
            str(get_bronze_dir(company_id) / "bronze_ban_hang"),
            str(get_silver_dir(company_id) / "silver_customers"),
            str(get_silver_dir(company_id) / "silver_sales"),
        )
    except ImportError:
        _root = Path(__file__).resolve().parents[2]
        base = _root / "data" / "companies" / company_id
        return (
            str(base / "bronze" / "bronze_ban_hang"),
            str(base / "silver" / "silver_customers"),
            str(base / "silver" / "silver_sales"),
        )


def main():
    parser = argparse.ArgumentParser(description="Silver layer: sales")
    parser.add_argument("--company-id", default=None, help="Tenant company ID")
    args = parser.parse_args()
    company_id = (args.company_id or "").strip() or None

    in_path, customer_path, out_path = _resolve_paths(company_id)

    if company_id:
        print(f"[silver_sales] company_id={company_id}")
    else:
        print("[silver_sales] No company_id — using legacy global paths")
    print(f"[silver_sales] in       ={in_path}")
    print(f"[silver_sales] customers={customer_path}")
    print(f"[silver_sales] out      ={out_path}")

    for path, label, prereq in [
        (in_path, "bronze_ban_hang", "bronze_ban_hang.py"),
        (customer_path, "silver_customers", "silver_customers.py"),
    ]:
        if not Path(path).exists():
            print(
                f"ERROR: {label} không tồn tại: {path}\n"
                f"Hãy chạy {prereq} --company-id {company_id or ''} trước.",
                file=sys.stderr,
            )
            sys.exit(1)

    spark = create_spark("silver_sales")

    # đọc dữ liệu bán hàng đã clean ở bronze
    df = spark.read.parquet(in_path)

    # aggregate sales theo customer_name_std + month
    sales = (
        df.groupBy("customer_name_std", "month")
        .agg(
            F.sum("sale_amount").alias("total_sales"),
            F.count("*").alias("invoice_count"),
            F.avg("sale_amount").alias("avg_invoice_value"),
            F.max("sale_amount").alias("max_invoice_value")
        )
    )

    # đọc dimension khách hàng để gắn customer_id + customer_name
    customers = (
        spark.read.parquet(customer_path)
        .select("customer_id", "customer_name", "customer_name_std")
        .dropDuplicates(["customer_name_std"])
    )

    sales = sales.join(
        customers,
        on="customer_name_std",
        how="left"
    )

    # thêm cột month_date để xử lý time-series chuyên nghiệp hơn
    sales = sales.withColumn(
        "month_date",
        F.to_date(F.concat(F.col("month"), F.lit("-01")))
    )

    # thêm cờ có phát sinh doanh số hay không
    sales = sales.withColumn(
        "has_sales",
        F.when(F.col("total_sales") > 0, F.lit(1)).otherwise(F.lit(0))
    )

    # sắp lại thứ tự cột cho dễ đọc
    sales = sales.select(
        "customer_id",
        "customer_name",
        "customer_name_std",
        "month",
        "month_date",
        "total_sales",
        "invoice_count",
        "avg_invoice_value",
        "max_invoice_value",
        "has_sales"
    )

    # =========================
    # CHECK DATA QUALITY
    # =========================

    print("=== CHECK DUPLICATE KEY (customer_name_std, month) ===")
    dup_df = (
        sales.groupBy("customer_name_std", "month")
        .count()
        .filter(F.col("count") > 1)
    )
    dup_count = dup_df.count()
    print(f"Duplicate rows: {dup_count}")
    if dup_count > 0:
        dup_df.show(20, truncate=False)

    print("=== CHECK total_sales < max_invoice_value ===")
    invalid_total_max = sales.filter(F.col("total_sales") < F.col("max_invoice_value"))
    invalid_total_max_count = invalid_total_max.count()
    print(f"Invalid total/max rows: {invalid_total_max_count}")
    if invalid_total_max_count > 0:
        invalid_total_max.show(20, truncate=False)

    print("=== CHECK avg_invoice_value > max_invoice_value ===")
    invalid_avg_max = sales.filter(F.col("avg_invoice_value") > F.col("max_invoice_value"))
    invalid_avg_max_count = invalid_avg_max.count()
    print(f"Invalid avg/max rows: {invalid_avg_max_count}")
    if invalid_avg_max_count > 0:
        invalid_avg_max.show(20, truncate=False)

    # ghi output
    sales.write.mode("overwrite").parquet(out_path)
    print(f"Saved to {out_path}")


if __name__ == "__main__":
    main()
