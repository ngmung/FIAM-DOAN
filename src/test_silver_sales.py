from src.common.spark_session import create_spark

def main():
    spark = create_spark("test_silver_sales")

    df = spark.read.parquet("data/silver/silver_sales")

    print("=== SCHEMA ===")
    df.printSchema()

    print("=== SAMPLE DATA ===")
    df.show(20, truncate=False)

    print("=== COUNT ===")
    print(df.count())

    print("=== MONTH CHECK ===")
    df.groupBy("month").count().orderBy("month").show(20, truncate=False)

    print("=== CUSTOMER_ID NULL CHECK ===")
    df.filter("customer_id is null").show(20, truncate=False)

if __name__ == "__main__":
    main()