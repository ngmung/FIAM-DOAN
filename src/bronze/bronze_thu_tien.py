from pyspark.sql import functions as F
from src.common.spark_session import create_spark

RAW_GUI_PATH = "data/raw/thu_tien_gui.parquet"
RAW_MAT_PATH = "data/raw/thu_tien_mat.parquet"
OUT_PATH = "data/bronze/bronze_thu_tien"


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
    spark = create_spark("bronze_thu_tien")

    df_gui = spark.read.parquet(RAW_GUI_PATH)
    df_mat = spark.read.parquet(RAW_MAT_PATH)

    bank_df = transform_gui(df_gui)
    cash_df = transform_cash(df_mat)

    df = bank_df.unionByName(cash_df)

    df.write.mode("overwrite").parquet(OUT_PATH)
    print(f"Saved to {OUT_PATH}")


if __name__ == "__main__":
    main()