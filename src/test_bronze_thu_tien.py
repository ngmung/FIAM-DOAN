from src.common.spark_session import create_spark

def main():
    spark = create_spark("test_bronze_thu_tien")

    df = spark.read.parquet("data/bronze/bronze_thu_tien")

    print("=== SCHEMA ===")
    df.printSchema()

    print("=== SAMPLE DATA ===")
    df.show(10, truncate=False)

    print("=== COUNT ===")
    print(df.count())

    print("=== MONTH CHECK ===")
    df.groupBy("month").count().orderBy("month").show(20, truncate=False)

    print("=== SOURCE CHECK ===")
    df.groupBy("payment_source").count().show()

if __name__ == "__main__":
    main()