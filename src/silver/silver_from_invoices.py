"""
Silver layer: tổng hợp từ invoices.parquet (379k dòng) → monthly summary per customer
"""
import sys, os
sys.stdout.reconfigure(encoding="utf-8")
os.environ["PYTHONIOENCODING"] = "utf-8"

from src.common.spark_session import get_spark_session
from pyspark.sql import functions as F
from pyspark.sql.window import Window

OUT_PATH = "data/silver/silver_invoices_monthly"

def main():
    spark = get_spark_session("Silver_Invoices")

    inv = spark.read.parquet("data/raw/invoices.parquet")
    print(f"Input rows: {inv.count():,}")

    # Cast kiểu dữ liệu
    inv = inv.withColumn("invoice_date",  F.to_date("invoice_date")) \
             .withColumn("due_date",       F.to_date("due_date")) \
             .withColumn("paid_date",      F.to_date("paid_date")) \
             .withColumn("invoice_amount", F.col("invoice_amount").cast("double")) \
             .withColumn("paid_amount",    F.col("paid_amount").cast("double")) \
             .withColumn("overdue_days",   F.col("overdue_days").cast("double"))

    # Tổng hợp theo customer × month
    monthly = inv.groupBy("customer_id", "year_month").agg(
        F.count("invoice_id")                          .alias("invoice_count"),
        F.sum("invoice_amount")                        .alias("total_invoiced"),
        F.sum("paid_amount")                           .alias("total_paid"),
        F.sum(F.when(F.col("payment_status") == "overdue", F.col("invoice_amount"))
              .otherwise(0))                           .alias("overdue_amount"),
        F.sum(F.when(F.col("overdue_days") > 30, 1)
              .otherwise(0))                           .alias("late_count"),
        F.avg(F.when(F.col("overdue_days") > 0, F.col("overdue_days")))
                                                       .alias("avg_delay_days"),
        F.max("overdue_days")                          .alias("max_delay_days"),
        F.sum(F.when(F.col("payment_status") == "paid", 1)
              .otherwise(0))                           .alias("paid_count"),
    )

    # Tỷ lệ trễ và thu hồi
    monthly = monthly \
        .withColumn("late_ratio",
                    F.col("late_count") / F.col("invoice_count")) \
        .withColumn("collection_ratio",
                    F.when(F.col("total_invoiced") > 0,
                           F.col("total_paid") / F.col("total_invoiced"))
                     .otherwise(0))

    monthly.write.parquet(OUT_PATH, mode="overwrite")
    print(f"Silver rows: {monthly.count():,}")
    print(f"Saved to {OUT_PATH}")
    spark.stop()

if __name__ == "__main__":
    main()