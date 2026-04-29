from pyspark.sql import functions as F
from src.common.spark_session import create_spark

RAW_PATH = "data/raw/ban_hang.parquet"
OUT_PATH = "data/bronze/bronze_ban_hang"


def main():
    spark = create_spark("bronze_ban_hang")

    df = spark.read.parquet(RAW_PATH)

    # 1) Chỉ lấy các cột cần dùng
    df = df.select(
        F.col("Khách hàng").alias("customer_name"),
        F.col("Số hóa đơn").alias("invoice_id_raw"),
        F.col("Số chứng từ").alias("document_id"),
        F.col("Ngày hạch toán").alias("sale_date_raw"),
        F.col("Tổng tiền thanh toán").alias("sale_amount_raw")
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

    df.write.mode("overwrite").parquet(OUT_PATH)
    print(f"Saved to {OUT_PATH}")


if __name__ == "__main__":
    main()