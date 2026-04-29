from src.common.spark_session import create_spark

def main():
    spark = create_spark("test_silver_customer_monthly_base")

    df = spark.read.parquet("data/silver/silver_customer_monthly_base")

    print("=== SCHEMA ===")
    df.printSchema()

    print("=== SAMPLE DATA ===")
    df.show(10, truncate=False)

    print("=== COUNT ===")
    print(df.count())

    print("=== MONTH CHECK ===")
    df.groupBy("month").count().orderBy("month").show(20, truncate=False)

    print("=== SALES/PAYMENT CHECK ===")
    df.select("total_sales", "total_payment", "gap", "payment_ratio", "has_sales", "has_payment").show(10)

if __name__ == "__main__":
    main()