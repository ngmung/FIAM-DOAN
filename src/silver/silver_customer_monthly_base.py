import argparse
import sys
from pathlib import Path

from pyspark.sql import functions as F
from src.common.spark_session import create_spark

LEGACY_GRID_PATH = "data/silver/silver_customer_month_grid"
LEGACY_SALES_PATH = "data/silver/silver_sales"
LEGACY_PAYMENTS_PATH = "data/silver/silver_payments"
LEGACY_CUSTOMERS_PATH = "data/silver/silver_customers"
LEGACY_OUT_PATH = "data/silver/silver_customer_monthly_base"


def _resolve_paths(company_id: str | None) -> tuple[str, str, str, str, str]:
    if not company_id:
        return (
            LEGACY_GRID_PATH,
            LEGACY_SALES_PATH,
            LEGACY_PAYMENTS_PATH,
            LEGACY_CUSTOMERS_PATH,
            LEGACY_OUT_PATH,
        )
    try:
        _root = Path(__file__).resolve().parents[2]
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from app.company_paths import get_silver_dir
        silver = get_silver_dir(company_id)
        return (
            str(silver / "silver_customer_month_grid"),
            str(silver / "silver_sales"),
            str(silver / "silver_payments"),
            str(silver / "silver_customers"),
            str(silver / "silver_customer_monthly_base"),
        )
    except ImportError:
        _root = Path(__file__).resolve().parents[2]
        silver = _root / "data" / "companies" / company_id / "silver"
        return (
            str(silver / "silver_customer_month_grid"),
            str(silver / "silver_sales"),
            str(silver / "silver_payments"),
            str(silver / "silver_customers"),
            str(silver / "silver_customer_monthly_base"),
        )


def main():
    parser = argparse.ArgumentParser(description="Silver layer: customer_monthly_base")
    parser.add_argument("--company-id", default=None, help="Tenant company ID")
    args = parser.parse_args()
    company_id = (args.company_id or "").strip() or None

    grid_path, sales_path, payments_path, customers_path, out_path = _resolve_paths(company_id)

    if company_id:
        print(f"[silver_customer_monthly_base] company_id={company_id}")
    else:
        print("[silver_customer_monthly_base] No company_id — using legacy global paths")
    print(f"[silver_customer_monthly_base] grid    ={grid_path}")
    print(f"[silver_customer_monthly_base] sales   ={sales_path}")
    print(f"[silver_customer_monthly_base] payments={payments_path}")
    print(f"[silver_customer_monthly_base] customer={customers_path}")
    print(f"[silver_customer_monthly_base] out     ={out_path}")

    for path, label, prereq in [
        (grid_path,     "silver_customer_month_grid", "silver_customer_month_grid.py"),
        (sales_path,    "silver_sales",               "silver_sales.py"),
        (payments_path, "silver_payments",            "silver_payments.py"),
        (customers_path,"silver_customers",           "silver_customers.py"),
    ]:
        if not Path(path).exists():
            print(
                f"ERROR: {label} không tồn tại: {path}\n"
                f"Hãy chạy {prereq} --company-id {company_id or ''} trước.",
                file=sys.stderr,
            )
            sys.exit(1)

    spark = create_spark("silver_customer_monthly_base")

    # Đọc dữ liệu
    grid = spark.read.parquet(grid_path)
    sales = spark.read.parquet(sales_path)
    payments = spark.read.parquet(payments_path)
    customers = spark.read.parquet(customers_path)

    # Tránh trùng cột từ sales
    if "customer_id" in sales.columns:
        sales = sales.drop("customer_id")
    if "customer_name" in sales.columns:
        sales = sales.drop("customer_name")

    # Join dữ liệu
    df = (
        grid
        .join(sales, on=["customer_name_std", "month"], how="left")
        .join(payments, on=["customer_name_std", "month"], how="left")
        .join(customers, on=["customer_name_std"], how="left")
    )

    # Fill null cho các cột số
    fill_zero_cols = [
        "total_sales",
        "invoice_count",
        "avg_invoice_value",
        "max_invoice_value",
        "total_payment",
        "payment_count",
        "avg_payment_value",
    ]
    fill_map = {c: 0 for c in fill_zero_cols if c in df.columns}
    df = df.fillna(fill_map)

    # Tạo ngày snapshot cuối tháng từ cột month dạng yyyy-MM
    df = df.withColumn(
        "snapshot_date",
        F.last_day(F.to_date(F.concat(F.col("month"), F.lit("-01"))))
    )

    # Feature cơ bản
    df = df.withColumn("gap", F.col("total_sales") - F.col("total_payment"))

    # payment_ratio = total_payment / total_sales trong tháng đó
    # Lưu ý: có thể > 1 nếu KH trả nợ cũ từ tháng trước → bình thường
    # Sẽ được cap về 1.0 ở tầng gold khi dùng làm feature
    df = df.withColumn(
        "payment_ratio",
        F.when(
            F.col("total_sales") > 0,
            F.col("total_payment") / F.col("total_sales")
        ).otherwise(F.lit(0.0))
    )

    df = df.withColumn(
        "has_sales",
        F.when(F.col("total_sales") > 0, F.lit(1)).otherwise(F.lit(0))
    )

    df = df.withColumn(
        "has_payment",
        F.when(F.col("total_payment") > 0, F.lit(1)).otherwise(F.lit(0))
    )

    # Chọn cột cuối cùng
    df = df.select(
        "customer_id",
        "customer_name",
        "customer_name_std",
        "month",
        "snapshot_date",
        "address",
        "tax_code",
        "phone",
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
        "has_payment"
    )

    # ✅ FIX 1: Chỉ giữ tháng có giao dịch thực tế
    # Loại bỏ tháng KH không có bán hàng lẫn thu tiền
    df = df.filter(
        (F.col("total_sales") > 0) | (F.col("total_payment") > 0)
    )

    # ✅ FIX 2: Loại NCC ngay từ tầng silver
    # NCC = nhà cung cấp, không phải khách hàng phải thu
    df = df.filter(~F.col("customer_id").startswith("NCC"))

    # ✅ FIX 3: Chỉ giữ mã khách hàng hợp lệ (bắt đầu bằng KH)
    df = df.filter(F.col("customer_id").startswith("KH"))

    # Log số dòng sau khi filter
    count = df.count()
    print(f"Silver rows sau khi filter: {count}")

    df.write.mode("overwrite").parquet(out_path)
    print(f"Saved to {out_path}")


if __name__ == "__main__":
    main()
