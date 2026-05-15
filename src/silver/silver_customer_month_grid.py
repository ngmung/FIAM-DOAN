import argparse
import sys
from datetime import date
from pathlib import Path

from src.common.spark_session import create_spark

LEGACY_CUSTOMER_PATH = "data/silver/silver_customers"
LEGACY_OUT_PATH = "data/silver/silver_customer_month_grid"


def _resolve_paths(company_id: str | None) -> tuple[str, str]:
    if not company_id:
        return LEGACY_CUSTOMER_PATH, LEGACY_OUT_PATH
    try:
        _root = Path(__file__).resolve().parents[2]
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from app.company_paths import get_silver_dir
        return (
            str(get_silver_dir(company_id) / "silver_customers"),
            str(get_silver_dir(company_id) / "silver_customer_month_grid"),
        )
    except ImportError:
        _root = Path(__file__).resolve().parents[2]
        base = _root / "data" / "companies" / company_id
        return (
            str(base / "silver" / "silver_customers"),
            str(base / "silver" / "silver_customer_month_grid"),
        )


def main():
    parser = argparse.ArgumentParser(description="Silver layer: customer_month_grid")
    parser.add_argument("--company-id", default=None, help="Tenant company ID")
    args = parser.parse_args()
    company_id = (args.company_id or "").strip() or None

    customer_path, out_path = _resolve_paths(company_id)

    if company_id:
        print(f"[silver_customer_month_grid] company_id={company_id}")
    else:
        print("[silver_customer_month_grid] No company_id — using legacy global paths")
    print(f"[silver_customer_month_grid] in ={customer_path}")
    print(f"[silver_customer_month_grid] out={out_path}")

    if not Path(customer_path).exists():
        print(
            f"ERROR: silver_customers không tồn tại: {customer_path}\n"
            f"Hãy chạy silver_customers.py --company-id {company_id or ''} trước.",
            file=sys.stderr,
        )
        sys.exit(1)

    spark = create_spark("silver_customer_month_grid")

    customers = (
        spark.read.parquet(customer_path)
        .select("customer_name_std")
        .dropDuplicates()
    )

    # Tạo 12 tháng hoàn toàn bằng Spark SQL/JVM, không dùng createDataFrame từ Python list
    current_year = date.today().year
    months = spark.sql(f"""
        SELECT date_format(add_months(to_date('{current_year}-01-01'), id), 'yyyy-MM') AS month
        FROM range(12)
    """)
    print(f"[silver_customer_month_grid] grid year={current_year}")

    grid = customers.crossJoin(months)

    grid.write.mode("overwrite").parquet(out_path)
    print(f"Saved to {out_path}")


if __name__ == "__main__":
    main()
