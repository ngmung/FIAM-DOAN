import argparse
import sys
from pathlib import Path

from pyspark.sql import functions as F
from src.common.spark_session import create_spark

LEGACY_RAW_GUI_PATH = "data/raw/thu_tien_gui.parquet"
LEGACY_RAW_MAT_PATH = "data/raw/thu_tien_mat.parquet"
LEGACY_OUT_PATH = "data/bronze/bronze_thu_tien"

_REQUIRED_PAYMENT_COLS = {"Đối tượng", "Ngày hạch toán", "Số chứng từ", "Số tiền"}


def _resolve_paths(company_id: str | None) -> tuple[str, str, str]:
    if not company_id:
        return LEGACY_RAW_GUI_PATH, LEGACY_RAW_MAT_PATH, LEGACY_OUT_PATH
    try:
        _root = Path(__file__).resolve().parents[2]
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from app.company_paths import get_bronze_dir, get_raw_dir
        raw = get_raw_dir(company_id)
        return (
            str(raw / "thu_tien_gui.parquet"),
            str(raw / "thu_tien_mat.parquet"),
            str(get_bronze_dir(company_id) / "bronze_thu_tien"),
        )
    except ImportError:
        _root = Path(__file__).resolve().parents[2]
        base = _root / "data" / "companies" / company_id
        return (
            str(base / "raw" / "thu_tien_gui.parquet"),
            str(base / "raw" / "thu_tien_mat.parquet"),
            str(base / "bronze" / "bronze_thu_tien"),
        )


def _validate_payment_schema(df, label: str) -> None:
    missing = _REQUIRED_PAYMENT_COLS - set(df.columns)
    if missing:
        raise ValueError(
            f"bronze_thu_tien: {label} thiếu cột bắt buộc.\n"
            f"  Cần có: {sorted(_REQUIRED_PAYMENT_COLS)}\n"
            f"  Thiếu : {sorted(missing)}\n"
            f"  Columns thực tế ({len(df.columns)}): {sorted(df.columns)}"
        )


def normalize_name(col_name):
    return F.upper(F.trim(F.regexp_replace(F.col(col_name), r"\s+", " ")))


def transform_gui(df):
    df = df.select(
        F.col("Đối tượng").alias("customer_name"),
        F.col("Ngày hạch toán").alias("payment_date_raw"),
        F.col("Số chứng từ").alias("document_id"),
        F.col("Số tiền").alias("payment_amount_raw"),
        F.col("Diễn giải").alias("description"),
        F.col("Loại chứng từ").alias("voucher_type")
    )

    df = df.withColumn("customer_name_std", normalize_name("customer_name"))

    df = df.withColumn(
        "payment_date_raw_clean",
        F.trim(F.col("payment_date_raw"))
    )

    df = df.withColumn(
        "payment_date",
        F.when(
            F.col("payment_date_raw_clean").rlike(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$"),
            F.to_timestamp(F.col("payment_date_raw_clean"), "yyyy-MM-dd HH:mm:ss")
        ).otherwise(F.lit(None).cast("timestamp"))
    )

    df = df.filter(F.col("payment_date").isNotNull())

    df = df.withColumn("month", F.date_format(F.col("payment_date"), "yyyy-MM"))

    df = df.withColumn(
        "payment_amount",
        F.regexp_replace(F.col("payment_amount_raw"), ",", "").cast("double")
    )

    df = df.withColumn("payment_source", F.lit("bank"))

    return df.select(
        "customer_name",
        "customer_name_std",
        "document_id",
        "payment_date",
        "month",
        "payment_amount",
        "description",
        "voucher_type",
        "payment_source"
    )


def transform_cash(df):
    df = df.select(
        F.col("Đối tượng").alias("customer_name"),
        F.col("Ngày hạch toán").alias("payment_date_raw"),
        F.col("Số chứng từ").alias("document_id"),
        F.col("Số tiền").alias("payment_amount_raw"),
        F.col("Diễn giải").alias("description"),
        F.col("Loại chứng từ").alias("voucher_type")
    )

    df = df.withColumn("customer_name_std", normalize_name("customer_name"))

    df = df.withColumn(
        "payment_date_raw_clean",
        F.trim(F.col("payment_date_raw"))
    )

    df = df.withColumn(
        "payment_date",
        F.when(
            F.col("payment_date_raw_clean").rlike(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$"),
            F.to_timestamp(F.col("payment_date_raw_clean"), "yyyy-MM-dd HH:mm:ss")
        ).otherwise(F.lit(None).cast("timestamp"))
    )

    df = df.filter(F.col("payment_date").isNotNull())

    df = df.withColumn("month", F.date_format(F.col("payment_date"), "yyyy-MM"))

    df = df.withColumn(
        "payment_amount",
        F.regexp_replace(F.col("payment_amount_raw"), ",", "").cast("double")
    )

    df = df.withColumn("payment_source", F.lit("cash"))

    return df.select(
        "customer_name",
        "customer_name_std",
        "document_id",
        "payment_date",
        "month",
        "payment_amount",
        "description",
        "voucher_type",
        "payment_source"
    )


def main():
    parser = argparse.ArgumentParser(description="Bronze layer: thu_tien")
    parser.add_argument("--company-id", default=None, help="Tenant company ID")
    args = parser.parse_args()
    company_id = (args.company_id or "").strip() or None

    raw_gui_path, raw_mat_path, out_path = _resolve_paths(company_id)

    if company_id:
        print(f"[bronze_thu_tien] company_id={company_id}")
    else:
        print("[bronze_thu_tien] No company_id — using legacy global paths")
    print(f"[bronze_thu_tien] raw_gui={raw_gui_path}")
    print(f"[bronze_thu_tien] raw_mat={raw_mat_path}")
    print(f"[bronze_thu_tien] out    ={out_path}")

    spark = create_spark("bronze_thu_tien")

    df_gui = spark.read.parquet(raw_gui_path)
    _validate_payment_schema(df_gui, "thu_tien_gui.parquet")

    df_mat = spark.read.parquet(raw_mat_path)
    _validate_payment_schema(df_mat, "thu_tien_mat.parquet")

    bank_df = transform_gui(df_gui)
    cash_df = transform_cash(df_mat)

    df = bank_df.unionByName(cash_df)

    df.write.mode("overwrite").parquet(out_path)
    print(f"Saved to {out_path}")


if __name__ == "__main__":
    main()