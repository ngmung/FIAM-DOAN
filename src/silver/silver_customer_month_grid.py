import argparse
import sys
from pathlib import Path

from src.common.spark_session import create_spark

LEGACY_CUSTOMER_PATH = "data/silver/silver_customers"
LEGACY_SALES_PATH = "data/silver/silver_sales"
LEGACY_OUT_PATH = "data/silver/silver_customer_month_grid"


def _resolve_paths(company_id: str | None) -> tuple[str, str, str]:
    if not company_id:
        return LEGACY_CUSTOMER_PATH, LEGACY_SALES_PATH, LEGACY_OUT_PATH
    try:
        _root = Path(__file__).resolve().parents[2]
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from app.company_paths import get_silver_dir
        silver = get_silver_dir(company_id)
        return (
            str(silver / "silver_customers"),
            str(silver / "silver_sales"),
            str(silver / "silver_customer_month_grid"),
        )
    except ImportError:
        _root = Path(__file__).resolve().parents[2]
        base = _root / "data" / "companies" / company_id / "silver"
        return (
            str(base / "silver_customers"),
            str(base / "silver_sales"),
            str(base / "silver_customer_month_grid"),
        )


def main():
    parser = argparse.ArgumentParser(description="Silver layer: customer_month_grid")
    parser.add_argument("--company-id", default=None, help="Tenant company ID")
    args = parser.parse_args()
    company_id = (args.company_id or "").strip() or None

    customer_path, sales_path, out_path = _resolve_paths(company_id)

    if company_id:
        print(f"[silver_customer_month_grid] company_id={company_id}")
    else:
        print("[silver_customer_month_grid] No company_id — using legacy global paths")
    print(f"[silver_customer_month_grid] customers={customer_path}")
    print(f"[silver_customer_month_grid] sales    ={sales_path}")
    print(f"[silver_customer_month_grid] out      ={out_path}")

    for path, label, prereq in [
        (customer_path, "silver_customers", "silver_customers.py"),
        (sales_path,    "silver_sales",     "silver_sales.py"),
    ]:
        if not Path(path).exists():
            print(
                f"ERROR: {label} không tồn tại: {path}\n"
                f"Hãy chạy {prereq} --company-id {company_id or ''} trước.",
                file=sys.stderr,
            )
            sys.exit(1)

    spark = create_spark("silver_customer_month_grid")

    customers = (
        spark.read.parquet(customer_path)
        .select("customer_name_std")
        .dropDuplicates()
    )

    sales = spark.read.parquet(sales_path)
    if "month" not in sales.columns:
        print(
            "ERROR: silver_sales không có cột 'month'. Kiểm tra lại silver_sales.py.",
            file=sys.stderr,
        )
        sys.exit(1)

    months = sales.select("month").dropDuplicates()
    month_count = months.count()
    if month_count == 0:
        print(
            "ERROR: silver_sales.month trống — không thể tạo grid.",
            file=sys.stderr,
        )
        sys.exit(1)

    print(f"[silver_customer_month_grid] months from silver_sales: {month_count}")

    grid = customers.crossJoin(months)

    grid.write.mode("overwrite").parquet(out_path)
    print(f"Saved to {out_path}")


if __name__ == "__main__":
    main()
