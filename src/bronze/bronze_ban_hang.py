import argparse
import sys
from pathlib import Path

from pyspark.sql import functions as F
from src.common.spark_session import create_spark

LEGACY_RAW_PATH = "data/raw/ban_hang.parquet"
LEGACY_OUT_PATH = "data/bronze/bronze_ban_hang"

# Schema A: Sổ bán hàng (Sales Journal) — MISA nhật ký bán hàng
_SCHEMA_A_KEYS = {"Ngày hạch toán", "Số chứng từ", "Tổng tiền thanh toán"}
# Schema B: Danh sách hóa đơn (Invoice List) — MISA báo cáo hóa đơn điện tử
_SCHEMA_B_KEYS = {"Ngày hóa đơn", "Giá trị hóa đơn"}


def _resolve_paths(company_id: str | None) -> tuple[str, str]:
    """Return (raw_path, out_path) as strings.

    With company_id  → tenant-scoped absolute paths via app.company_paths
    Without          → legacy relative paths (backward compat)
    """
    if not company_id:
        return LEGACY_RAW_PATH, LEGACY_OUT_PATH

    try:
        _root = Path(__file__).resolve().parents[2]
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from app.company_paths import get_bronze_dir, get_raw_dir
        return (
            str(get_raw_dir(company_id) / "ban_hang.parquet"),
            str(get_bronze_dir(company_id) / "bronze_ban_hang"),
        )
    except ImportError:
        _root = Path(__file__).resolve().parents[2]
        base = _root / "data" / "companies" / company_id
        return str(base / "raw" / "ban_hang.parquet"), str(base / "bronze" / "bronze_ban_hang")


def _detect_schema(columns) -> str:
    """Detect Schema A or B from parquet column list.

    Returns 'A' (Sales Journal) or 'B' (Invoice List).
    Raises ValueError with actionable message if neither matches.
    """
    col_set = set(columns)
    if _SCHEMA_A_KEYS.issubset(col_set):
        return "A"
    if _SCHEMA_B_KEYS.issubset(col_set):
        return "B"
    raise ValueError(
        "bronze_ban_hang: không nhận ra schema dữ liệu.\n"
        f"  Schema A cần có: {sorted(_SCHEMA_A_KEYS)}\n"
        f"  Schema B cần có: {sorted(_SCHEMA_B_KEYS)}\n"
        f"  Columns thực tế ({len(columns)}): {sorted(columns)}"
    )


def main():
    parser = argparse.ArgumentParser(description="Bronze layer: ban_hang")
    parser.add_argument("--company-id", default=None, help="Tenant company ID")
    args = parser.parse_args()
    company_id = (args.company_id or "").strip() or None

    raw_path, out_path = _resolve_paths(company_id)

    if company_id:
        print(f"[bronze_ban_hang] company_id={company_id}")
    else:
        print("[bronze_ban_hang] No company_id — using legacy global paths")
    print(f"[bronze_ban_hang] raw={raw_path}")
    print(f"[bronze_ban_hang] out={out_path}")

    spark = create_spark("bronze_ban_hang")

    df = spark.read.parquet(raw_path)

    # 1) Detect schema rồi select về canonical columns
    schema = _detect_schema(df.columns)
    print(f"[bronze_ban_hang] schema={schema}")

    if schema == "A":
        # Schema A — Sổ bán hàng: Ngày hạch toán / Số chứng từ / Tổng tiền thanh toán
        df = df.select(
            F.col("Khách hàng").alias("customer_name"),
            F.col("Số hóa đơn").alias("invoice_id_raw"),
            F.col("Số chứng từ").alias("document_id"),
            F.col("Ngày hạch toán").alias("sale_date_raw"),
            F.col("Tổng tiền thanh toán").alias("sale_amount_raw"),
        )
    else:
        # Schema B — Danh sách hóa đơn: Ngày hóa đơn / Số hóa đơn / Giá trị hóa đơn
        df = df.select(
            F.col("Khách hàng").alias("customer_name"),
            F.col("Số hóa đơn").alias("invoice_id_raw"),
            F.col("Số hóa đơn").alias("document_id"),
            F.col("Ngày hóa đơn").alias("sale_date_raw"),
            F.col("Giá trị hóa đơn").alias("sale_amount_raw"),
        )

    # 2) Chuẩn hóa text trước
    df = df.withColumn(
        "customer_name_std",
        F.upper(F.trim(F.regexp_replace(F.col("customer_name"), r"\s+", " ")))
    )

    # 3) Parse ngày theo cách AN TOÀN:
    #    - chỉ parse khi chuỗi nhìn giống datetime YYYY-MM-DD HH:mm:ss
    #    - nếu không khớp thì để NULL, không cho Spark nổ
    df = df.withColumn(
        "sale_date_raw_clean",
        F.trim(F.col("sale_date_raw"))
    )

    df = df.withColumn(
        "sale_date",
        F.when(
            F.col("sale_date_raw_clean").rlike(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$"),
            F.to_timestamp(F.col("sale_date_raw_clean"), "yyyy-MM-dd HH:mm:ss")
        ).otherwise(F.lit(None).cast("timestamp"))
    )

    # 4) Loại bỏ dòng rác:
    #    - ngày không parse được
    #    - tên khách hàng rỗng
    df = df.filter(F.col("sale_date").isNotNull())
    df = df.filter(F.col("customer_name_std").isNotNull() & (F.col("customer_name_std") != ""))

    # 5) Tạo month
    df = df.withColumn("month", F.date_format(F.col("sale_date"), "yyyy-MM"))

    # 6) Chuẩn hóa số tiền
    df = df.withColumn(
        "sale_amount",
        F.regexp_replace(F.col("sale_amount_raw"), ",", "").cast("double")
    )

    # 7) Chuẩn hóa invoice_id: bỏ .0 ở cuối nếu có
    df = df.withColumn(
        "invoice_id",
        F.regexp_replace(F.col("invoice_id_raw"), r"\.0$", "")
    )

    # 8) Chọn cột output cuối
    df = df.select(
        "customer_name",
        "customer_name_std",
        "invoice_id",
        "document_id",
        "sale_date",
        "month",
        "sale_amount"
    )

    df.write.mode("overwrite").parquet(out_path)
    print(f"Saved to {out_path}")


if __name__ == "__main__":
    main()
