from pyspark.sql import functions as F
from src.common.spark_session import create_spark

RAW_PATH = "data/raw/hoa_don.parquet"
OUT_PATH = "data/bronze/bronze_hoa_don"


def main():
    spark = create_spark("bronze_hoa_don")
    df = spark.read.parquet(RAW_PATH)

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

    df.write.mode("overwrite").parquet(OUT_PATH)
    print(f"Saved to {OUT_PATH}")


if __name__ == "__main__":
    main()