from pyspark.sql import functions as F
from src.common.spark_session import create_spark

RAW_PATH = "data/raw/khach_hang.parquet"
OUT_PATH = "data/bronze/bronze_khach_hang"


def main():
    spark = create_spark("bronze_khach_hang")

    df = spark.read.parquet(RAW_PATH)

    df = df.select(
        F.col("Mã khách hàng").alias("customer_id"),
        F.col("Tên khách hàng").alias("customer_name"),
        F.col("Địa chỉ").alias("address"),
        F.col("Công nợ").alias("balance_raw"),
        F.col("Mã số thuế").alias("tax_code"),
        F.col("Điện thoại").alias("phone")
    )

    # chuẩn hóa tên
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

    # deduplicate
    df = df.dropDuplicates(["customer_name_std"])

    df.write.mode("overwrite").parquet(OUT_PATH)
    print(f"Saved to {OUT_PATH}")


if __name__ == "__main__":
    main()