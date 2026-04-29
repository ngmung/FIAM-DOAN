from src.common.spark_session import create_spark

def main():
    spark = create_spark("test_silver_customers")

    df = spark.read.parquet("data/silver/silver_customers")

    print("=== SCHEMA ===")
    df.printSchema()

    print("=== SAMPLE DATA ===")
    df.show(10, truncate=False)

    print("=== COUNT ===")
    print(df.count())

if __name__ == "__main__":
    main()