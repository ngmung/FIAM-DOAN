from pyspark.sql import functions as F
from pyspark.sql.window import Window
from src.common.spark_session import create_spark

IN_PATH = "data/silver/silver_customer_monthly_base"
OUT_PATH = "data/gold/gold_customer_features_v1"


def main():
    spark = create_spark("gold_features_v1")

    df = spark.read.parquet(IN_PATH)

    window_spec = Window.partitionBy("customer_name_std").orderBy("month")

    # Tạo lag features
    df = df.withColumn("sales_lag_1", F.lag("total_sales", 1).over(window_spec))
    df = df.withColumn("sales_lag_3", F.lag("total_sales", 3).over(window_spec))

    df = df.withColumn("payment_lag_1", F.lag("total_payment", 1).over(window_spec))
    df = df.withColumn("payment_lag_3", F.lag("total_payment", 3).over(window_spec))

    df = df.withColumn("gap_lag_1", F.lag("gap", 1).over(window_spec))

    # Chỉ giữ các cột cần thiết cho gold_v1
    df = df.select(
        "customer_id",
        "customer_name",
        "customer_name_std",
        "month",
        "snapshot_date",
        "total_sales",
        "invoice_count",
        "avg_invoice_value",
        "max_invoice_value",
        "total_payment",
        "payment_count",
        "avg_payment_value",
        "last_payment_date",
        "gap",
        "payment_ratio",
        "has_sales",
        "has_payment",
        "sales_lag_1",
        "sales_lag_3",
        "payment_lag_1",
        "payment_lag_3",
        "gap_lag_1",
    )

    df.write.mode("overwrite").parquet(OUT_PATH)

    print(f"Saved to {OUT_PATH}")


if __name__ == "__main__":
    main()