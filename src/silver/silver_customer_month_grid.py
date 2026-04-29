from src.common.spark_session import create_spark

CUSTOMER_PATH = "data/silver/silver_customers"
OUT_PATH = "data/silver/silver_customer_month_grid"


def main():
    spark = create_spark("silver_customer_month_grid")

    customers = (
        spark.read.parquet(CUSTOMER_PATH)
        .select("customer_name_std")
        .dropDuplicates()
    )

    # Tạo 12 tháng hoàn toàn bằng Spark SQL/JVM, không dùng createDataFrame từ Python list
    months = spark.sql("""
        SELECT date_format(add_months(to_date('2025-01-01'), id), 'yyyy-MM') AS month
        FROM range(12)
    """)

    grid = customers.crossJoin(months)

    grid.write.mode("overwrite").parquet(OUT_PATH)
    print(f"Saved to {OUT_PATH}")


if __name__ == "__main__":
    main()