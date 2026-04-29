from src.common.spark_session import create_spark

def main():
    spark = create_spark("test_bronze_khach_hang")

    df = spark.read.parquet("data/bronze/bronze_khach_hang")

    print("=== SCHEMA ===")
    df.printSchema()

    print("=== SAMPLE DATA ===")
    df.show(5, truncate=False)

    print("=== COUNT ===")
    print(df.count())

if __name__ == "__main__":
    main()