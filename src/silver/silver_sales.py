from pyspark.sql import functions as F
from src.common.spark_session import create_spark

IN_PATH = "data/bronze/bronze_ban_hang"
CUSTOMER_PATH = "data/silver/silver_customers"
OUT_PATH = "data/silver/silver_sales"


def main():
    spark = create_spark("silver_sales")

    # đọc dữ liệu bán hàng đã clean ở bronze
    df = spark.read.parquet(IN_PATH)

    # aggregate sales theo customer_name_std + month
    sales = (
        df.groupBy("customer_name_std", "month")
        .agg(
            F.sum("sale_amount").alias("total_sales"),
            F.count("*").alias("invoice_count"),
            F.avg("sale_amount").alias("avg_invoice_value"),
            F.max("sale_amount").alias("max_invoice_value")
        )
    )

    # đọc dimension khách hàng để gắn customer_id + customer_name
    customers = (
        spark.read.parquet(CUSTOMER_PATH)
        .select("customer_id", "customer_name", "customer_name_std")
        .dropDuplicates(["customer_name_std"])
    )

    sales = sales.join(
        customers,
        on="customer_name_std",
        how="left"
    )

    # thêm cột month_date để xử lý time-series chuyên nghiệp hơn
    sales = sales.withColumn(
        "month_date",
        F.to_date(F.concat(F.col("month"), F.lit("-01")))
    )

    # thêm cờ có phát sinh doanh số hay không
    sales = sales.withColumn(
        "has_sales",
        F.when(F.col("total_sales") > 0, F.lit(1)).otherwise(F.lit(0))
    )

    # sắp lại thứ tự cột cho dễ đọc
    sales = sales.select(
        "customer_id",
        "customer_name",
        "customer_name_std",
        "month",
        "month_date",
        "total_sales",
        "invoice_count",
        "avg_invoice_value",
        "max_invoice_value",
        "has_sales"
    )

    # =========================
    # CHECK DATA QUALITY
    # =========================

    print("=== CHECK DUPLICATE KEY (customer_name_std, month) ===")
    dup_df = (
        sales.groupBy("customer_name_std", "month")
        .count()
        .filter(F.col("count") > 1)
    )
    dup_count = dup_df.count()
    print(f"Duplicate rows: {dup_count}")
    if dup_count > 0:
        dup_df.show(20, truncate=False)

    print("=== CHECK total_sales < max_invoice_value ===")
    invalid_total_max = sales.filter(F.col("total_sales") < F.col("max_invoice_value"))
    invalid_total_max_count = invalid_total_max.count()
    print(f"Invalid total/max rows: {invalid_total_max_count}")
    if invalid_total_max_count > 0:
        invalid_total_max.show(20, truncate=False)

    print("=== CHECK avg_invoice_value > max_invoice_value ===")
    invalid_avg_max = sales.filter(F.col("avg_invoice_value") > F.col("max_invoice_value"))
    invalid_avg_max_count = invalid_avg_max.count()
    print(f"Invalid avg/max rows: {invalid_avg_max_count}")
    if invalid_avg_max_count > 0:
        invalid_avg_max.show(20, truncate=False)

    # ghi output
    sales.write.mode("overwrite").parquet(OUT_PATH)
    print(f"Saved to {OUT_PATH}")


if __name__ == "__main__":
    main()