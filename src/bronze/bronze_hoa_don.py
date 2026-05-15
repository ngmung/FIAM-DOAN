import argparse
import sys
from pathlib import Path

from pyspark.sql import functions as F
from src.common.spark_session import create_spark

LEGACY_RAW_PATH = "data/raw/hoa_don.parquet"
LEGACY_OUT_PATH = "data/bronze/bronze_hoa_don"

_REQUIRED_COLS = {"Ngày hóa đơn", "Số hóa đơn", "Khách hàng", "Giá trị hóa đơn"}


def _resolve_paths(company_id: str | None) -> tuple[str, str]:
    if not company_id:
        return LEGACY_RAW_PATH, LEGACY_OUT_PATH
    try:
        _root = Path(__file__).resolve().parents[2]
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from app.company_paths import get_bronze_dir, get_raw_dir
        return (
            str(get_raw_dir(company_id) / "hoa_don.parquet"),
            str(get_bronze_dir(company_id) / "bronze_hoa_don"),
        )
    except ImportError:
        _root = Path(__file__).resolve().parents[2]
        base = _root / "data" / "companies" / company_id
        return str(base / "raw" / "hoa_don.parquet"), str(base / "bronze" / "bronze_hoa_don")


def _validate_schema(df) -> None:
    missing = _REQUIRED_COLS - set(df.columns)
    if missing:
        raise ValueError(
            f"bronze_hoa_don: thiếu cột bắt buộc.\n"
            f"  Cần có: {sorted(_REQUIRED_COLS)}\n"
            f"  Thiếu : {sorted(missing)}\n"
            f"  Columns thực tế ({len(df.columns)}): {sorted(df.columns)}"
        )


def main():
    parser = argparse.ArgumentParser(description="Bronze layer: hoa_don")
    parser.add_argument("--company-id", default=None, help="Tenant company ID")
    args = parser.parse_args()
    company_id = (args.company_id or "").strip() or None

    raw_path, out_path = _resolve_paths(company_id)

    if company_id:
        print(f"[bronze_hoa_don] company_id={company_id}")
    else:
        print("[bronze_hoa_don] No company_id — using legacy global paths")
    print(f"[bronze_hoa_don] raw={raw_path}")
    print(f"[bronze_hoa_don] out={out_path}")

    if not Path(raw_path).exists():
        print(
            f"ERROR: hoa_don.parquet không tồn tại: {raw_path}\n"
            f"Hãy upload file Hoa_don.xlsx và chạy excel_to_raw.py --company-id {company_id or ''} trước.",
            file=sys.stderr,
        )
        sys.exit(1)

    spark = create_spark("bronze_hoa_don")
    df = spark.read.parquet(raw_path)
    _validate_schema(df)

    # 1) Chỉ lấy các cột cần dùng
    df = df.select(
        F.col("STT").alias("stt_raw"),
        F.col("Ngày hóa đơn").alias("invoice_date_raw"),
        F.col("Số hóa đơn").alias("invoice_id_raw"),
        F.col("Khách hàng").alias("customer_name"),
        F.col("Giá trị hóa đơn").alias("invoice_amount_raw"),
        F.col("TT lập chứng từ").alias("status_create_doc"),
        F.col("TT phát hành hóa đơn").alias("status_publish"),
        F.col("Mã của CQT").alias("cqt_code"),
        F.col("TT gửi hóa đơn").alias("status_send"),
        F.col("KH đã nhận hóa đơn").alias("status_received"),
        F.col("Trạng thái hóa đơn").alias("invoice_status"),
    )

    # 2) Chuẩn hóa tên khách hàng
    df = df.withColumn(
        "customer_name_std",
        F.upper(F.trim(F.regexp_replace(F.col("customer_name"), r"\s+", " ")))
    )

    # 3) Parse ngày AN TOÀN
    df = df.withColumn(
        "invoice_date_clean",
        F.trim(F.col("invoice_date_raw"))
    )
    df = df.withColumn(
        "invoice_date",
        F.when(
            F.col("invoice_date_clean").rlike(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$"),
            F.to_timestamp(F.col("invoice_date_clean"), "yyyy-MM-dd HH:mm:ss")
        ).otherwise(F.lit(None).cast("timestamp"))
    )

    # 4) Loại bỏ dòng rác
    df = df.filter(F.col("invoice_date").isNotNull())
    df = df.filter(F.col("customer_name_std").isNotNull() & (F.col("customer_name_std") != ""))

    # 5) Tạo month
    df = df.withColumn("month", F.date_format(F.col("invoice_date"), "yyyy-MM"))

    # 6) Chuẩn hóa số tiền
    df = df.withColumn(
        "invoice_amount",
        F.regexp_replace(F.col("invoice_amount_raw").cast("string"), ",", "").cast("double")
    )

    # 7) Chuẩn hóa invoice_id: bỏ .0 ở cuối
    df = df.withColumn(
        "invoice_id",
        F.regexp_replace(F.col("invoice_id_raw").cast("string"), r"\.0$", "")
    )

    # 8) Chọn cột output cuối
    df = df.select(
        "customer_name",
        "customer_name_std",
        "invoice_id",
        "invoice_date",
        "month",
        "invoice_amount",
        "invoice_status",
        "status_send",
        "status_received",
    )

    df.write.mode("overwrite").parquet(out_path)
    print(f"Saved to {out_path}")


if __name__ == "__main__":
    main()