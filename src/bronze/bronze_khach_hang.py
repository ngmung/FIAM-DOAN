import argparse
import sys
from pathlib import Path

from pyspark.sql import functions as F
from src.common.spark_session import create_spark

LEGACY_RAW_PATH = "data/raw/khach_hang.parquet"
LEGACY_OUT_PATH = "data/bronze/bronze_khach_hang"

_REQUIRED_COLS = {"Mã khách hàng", "Tên khách hàng"}


def _resolve_paths(company_id: str | None) -> tuple[str, str]:
    if not company_id:
        return LEGACY_RAW_PATH, LEGACY_OUT_PATH
    try:
        _root = Path(__file__).resolve().parents[2]
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from app.company_paths import get_bronze_dir, get_raw_dir
        return (
            str(get_raw_dir(company_id) / "khach_hang.parquet"),
            str(get_bronze_dir(company_id) / "bronze_khach_hang"),
        )
    except ImportError:
        _root = Path(__file__).resolve().parents[2]
        base = _root / "data" / "companies" / company_id
        return str(base / "raw" / "khach_hang.parquet"), str(base / "bronze" / "bronze_khach_hang")


def _validate_schema(df) -> None:
    missing = _REQUIRED_COLS - set(df.columns)
    if missing:
        raise ValueError(
            f"bronze_khach_hang: thiếu cột bắt buộc.\n"
            f"  Cần có: {sorted(_REQUIRED_COLS)}\n"
            f"  Thiếu : {sorted(missing)}\n"
            f"  Columns thực tế ({len(df.columns)}): {sorted(df.columns)}"
        )


def main():
    parser = argparse.ArgumentParser(description="Bronze layer: khach_hang")
    parser.add_argument("--company-id", default=None, help="Tenant company ID")
    args = parser.parse_args()
    company_id = (args.company_id or "").strip() or None

    raw_path, out_path = _resolve_paths(company_id)

    if company_id:
        print(f"[bronze_khach_hang] company_id={company_id}")
    else:
        print("[bronze_khach_hang] No company_id — using legacy global paths")
    print(f"[bronze_khach_hang] raw={raw_path}")
    print(f"[bronze_khach_hang] out={out_path}")

    spark = create_spark("bronze_khach_hang")

    df = spark.read.parquet(raw_path)
    _validate_schema(df)

    phone_expr = (
        F.col("Điện thoại")
        if "Điện thoại" in df.columns
        else F.lit(None).cast("string")
    )

    df = df.select(
        F.col("Mã khách hàng").alias("customer_id"),
        F.col("Tên khách hàng").alias("customer_name"),
        F.col("Địa chỉ").alias("address"),
        F.col("Công nợ").alias("balance_raw"),
        F.col("Mã số thuế").alias("tax_code"),
        phone_expr.alias("phone"),
    )


    # chuẩn hóa mã và tên
    df = df.withColumn(
        "customer_id",
        F.upper(F.trim(F.col("customer_id")))
    )
    df = df.withColumn(
        "customer_name_std",
        F.upper(F.trim(F.regexp_replace(F.col("customer_name"), r"\s+", " ")))
    )

    # ép số
    df = df.withColumn(
        "balance_raw",
        F.regexp_replace(F.col("balance_raw"), ",", "").cast("double")
    )

    # loại null customer
    df = df.filter(F.col("customer_name_std").isNotNull())
    df = df.filter(F.col("customer_id").isNotNull())

    # Cảnh báo nếu cùng customer_name_std nhưng khác customer_id (dữ liệu gốc mâu thuẫn)
    from pyspark.sql import functions as _F
    dup_count = (
        df.groupBy("customer_name_std")
          .agg(_F.countDistinct("customer_id").alias("n_ids"))
          .filter(_F.col("n_ids") > 1)
          .count()
    )
    if dup_count > 0:
        print(
            f"[bronze_khach_hang] WARN: {dup_count} customer_name_std có nhiều hơn 1 customer_id "
            "(dữ liệu nguồn có thể mâu thuẫn). Giữ customer_id nhỏ nhất (alphabetical first).",
            flush=True,
        )

    # Sắp xếp trước để chọn deterministic (customer_id nhỏ nhất trong nhóm cùng tên)
    df = df.orderBy("customer_name_std", "customer_id")

    # deduplicate — giữ 1 row mỗi tên chuẩn hóa
    df = df.dropDuplicates(["customer_name_std"])

    df.write.mode("overwrite").parquet(out_path)
    print(f"Saved to {out_path}")


if __name__ == "__main__":
    main()